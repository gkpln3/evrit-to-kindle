#!/usr/bin/env python3
"""Orchestrates decrypting Evrit books:
  1. Captures the AES key at runtime via a frida NATIVE hook (no Java bridge needed).
  2. Pulls the encrypted EPUBs from the device.
  3. Decrypts them offline and (optionally) converts to AZW3 with calibre.

Usage:
  python3 loader.py                # capture key, pull, decrypt
  python3 loader.py --azw3        # also produce .azw3 (needs calibre)
  python3 loader.py --key <hex> --epub book.epub   # skip capture, decrypt one file
"""
import os
import sys
import glob
import time
import shutil
import argparse
import subprocess
import tempfile
import frida

PKG = "com.yit.evritViewer"
IV = bytes([0x72, 0x20, 0x40, 0x12, 0x1a, 0x03, 0xe9, 0x22,
            0xd9, 0xc1, 0x1b, 0x22, 0x00, 0x8d, 0x15, 0x04])


def capture_key():
    device = frida.get_usb_device()
    try:
        session = device.attach(PKG)
        print("[*] Attached to running Evrit")
    except Exception:
        pid = device.spawn([PKG])
        device.resume(pid)
        time.sleep(1)
        session = device.attach(pid)
        print("[*] Spawned Evrit")

    with open("hook.js") as f:
        script = session.create_script(f.read())

    holder = {}

    def on_message(msg, data):
        if msg.get("type") == "send":
            p = msg.get("payload", {})
            if p.get("type") == "key":
                holder["key"] = bytes.fromhex(p["key"])
                print("[*] Captured AES key:", p["key"])
        elif msg.get("type") == "error":
            print("[!] frida error:", msg.get("description"))

    script.on("message", on_message)
    script.load()

    print("[*] Open a book in Evrit and render a page. Waiting for key (120s)...")
    deadline = time.time() + 120
    while "key" not in holder and time.time() < deadline:
        time.sleep(1)
    if "key" not in holder:
        raise SystemExit("Timed out. Is frida-server running? Did you open a book?")
    return holder["key"]


def pull_epubs(dest):
    os.makedirs(dest, exist_ok=True)
    src = "/data/data/%s/files/Books/" % PKG
    if subprocess.run(["adb", "pull", src, dest]).returncode != 0:
        subprocess.run(["adb", "shell", "su", "-c",
                        "mkdir -p /data/local/tmp/evritDecryptor"], check=False)
        subprocess.run(["adb", "shell", "su", "-c",
                        "cp -r %s /data/local/tmp/evritDecryptor" % src], check=False)
        subprocess.run(["adb", "pull", "/data/local/tmp/evritDecryptor", dest], check=False)
    return glob.glob(os.path.join(dest, "Books", "*.epub"))


def to_azw3(epub_path):
    ec = shutil.which("ebook-convert")
    if not ec:
        print("    ebook-convert not found; convert to AZW3 manually (mobi does not support Hebrew well).")
        return
    azw = os.path.splitext(epub_path)[0] + ".azw3"
    subprocess.run([ec, epub_path, azw], check=False)
    print("    AZW3 ->", azw)


def main():
    from decrypt import decrypt_epub, _parse_key

    ap = argparse.ArgumentParser()
    ap.add_argument("--key", help="AES-256 key: 32-char ASCII key or 64-char hex (skip runtime capture)")
    ap.add_argument("--epub", help="Decrypt a single already-pulled .epub")
    ap.add_argument("--azw3", action="store_true", help="Also convert to AZW3 (needs calibre)")
    a = ap.parse_args()

    if a.key:
        key = _parse_key(a.key)
    else:
        key = capture_key()

    if a.epub:
        epubs = [a.epub]
    else:
        tmp = tempfile.mkdtemp()
        epubs = pull_epubs(tmp)
        if not epubs:
            raise SystemExit("No epubs found in %s. Make sure the book is downloaded in Evrit." % PKG)

    for ep in epubs:
        try:
            out = decrypt_epub(ep, key, iv=IV)
            print("[+] Decrypted", os.path.basename(ep), "->", out)
            if a.azw3:
                to_azw3(out)
        except Exception as e:
            print("[!] Failed", ep, e)


if __name__ == "__main__":
    main()
