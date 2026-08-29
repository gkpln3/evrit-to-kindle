#!/usr/bin/env python3
"""Offline decryptor for Evrit (FolioReader) EPUB files.

Evrit stores each chapter as an XHTML file inside the book's EPUB (a zip).
The XHTML bodies are encrypted with AES-256-CBC using a fixed IV and a key
derived at runtime. Once you have captured that key (see hook.js / loader.py),
this module turns an encrypted Evrit EPUB into a normal, readable EPUB.
"""
import os
import zipfile
import argparse
from Crypto.Cipher import AES

# Fixed IV used by com.folioreader.util.CryptoHelper (AES/CBC/PKCS7Padding).
DEFAULT_IV = bytes([0x72, 0x20, 0x40, 0x12, 0x1a, 0x03, 0xe9, 0x22,
                    0xd9, 0xc1, 0x1b, 0x22, 0x00, 0x8d, 0x15, 0x04])


def decrypt_data(data: bytes, key: bytes, iv: bytes = DEFAULT_IV) -> bytes:
    if len(data) == 0 or len(data) % 16 != 0:
        return data
    pt = AES.new(key, AES.MODE_CBC, iv).decrypt(data)
    pad = pt[-1]
    if 1 <= pad <= 16:
        pt = pt[:-pad]
    return pt


def decrypt_epub(src: str, key: bytes, out: str = None, iv: bytes = DEFAULT_IV) -> str:
    if out is None:
        base, _ = os.path.splitext(src)
        out = base + "_decrypted.epub"
    with zipfile.ZipFile(src) as z:
        names = z.namelist()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
            # EPUB requires mimetype to be the first entry, stored uncompressed.
            zo.writestr(zipfile.ZipInfo("mimetype"),
                        z.read("mimetype"), compress_type=zipfile.ZIP_STORED)
            for n in names:
                if n == "mimetype":
                    continue
                data = z.read(n)
                if n.lower().endswith(".xhtml"):
                    dec = decrypt_data(data, key, iv)
                    if dec[:5] == b"<?xml":
                        data = dec
                zo.writestr(zipfile.ZipInfo(n), data,
                            compress_type=zipfile.ZIP_DEFLATED)
    return out


def _parse_key(s: str) -> bytes:
    # The AES key is 32 ASCII characters (a hex string). It may be supplied
    # either as that 32-char ASCII string, or as the 64-char hex encoding of
    # those 32 bytes (as emitted by hook.js via send({type:"key", key: hex})).
    s = s.strip()
    if len(s) == 64 and all(c in "0123456789abcdefABCDEF" for c in s):
        return bytes.fromhex(s)
    if len(s) == 32:
        return s.encode("ascii")
    return bytes.fromhex(s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("epub")
    ap.add_argument("key", help="AES-256 key: 32-char ASCII key or 64-char hex")
    ap.add_argument("-o", "--out")
    ap.add_argument("--iv", default=DEFAULT_IV.hex(),
                    help="IV as hex (default: Evrit fixed IV)")
    a = ap.parse_args()
    key = _parse_key(a.key)
    iv = bytes.fromhex(a.iv)
    out = decrypt_epub(a.epub, key, a.out, iv)
    print("Wrote", out)


if __name__ == "__main__":
    main()
