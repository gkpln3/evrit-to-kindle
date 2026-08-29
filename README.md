# Evrit Book Decryptor
Decrypts purchased books from Evrit so you can read them on a Kindle (or any
other reader).

**Don't use this to pirate books — only decrypt titles you actually bought.**

---

## Status
This project now works again on **current Evrit + modern Android (incl. Android 16)**.

The old approach hooked the app's Java decryption method with frida. That broke
for two reasons:

1. **frida's Java bridge is dead on Android 16+** — `typeof Java === "undefined"`
   even on `com.android.settings`, so any `Java.perform`/Java hook silently
   fails.
2. Evrit moved the actual EPUB decryption into **FolioReader**
   (`com.folioreader.util.CryptoHelper`), and the key depends on the account's
   `user_token`, which lives in hardware-backed `EncryptedSharedPreferences`
   and can't be read statically.

### The fix
Instead of hooking Java, we capture the **AES key at runtime with a frida
*native* hook** on BoringSSL's `EVP_CipherInit_ex` inside `libjavacrypto.so`,
filtering by the cipher's known constant IV. No Java bridge required. Once we
have the 32-byte AES-256 key we decrypt the whole book **offline** (the key and
IV are constant for the entire book), rebuild a clean EPUB, and optionally
convert it to AZW3 with calibre.

---

## Requirements
- A **rooted** Android phone with [`frida-server`](https://github.com/frida/frida/releases)
  running (KernelSU / Magisk both work). Root is needed to read
  `/data/data/com.yit.evritViewer/...` and to run frida-server.
- `adb` on your computer, with the phone connected over USB (or Wi-Fi).
- Python 3 with `frida` and `pycryptodome`:
  ```sh
  pip install frida pycryptodome
  ```
- (Optional, for AZW3) [`calibre`](https://calibre-ebook.com/) (provides
  `ebook-convert`). Install it normally; the script will auto-detect it.

---

## How to use
1. Make sure the book(s) you want are **downloaded** in Evrit (no cloud icon).
2. Start `frida-server` on the phone.
3. Run the loader:
   ```sh
   python3 loader.py
   ```
   It attaches frida and waits up to 120s for the key.
4. **On the phone, open the book in Evrit and let a chapter render.** The app decrypts XHTML *as it renders*, so make sure a page actually paints — if the key isn't captured within a few seconds, flip/scroll to the next page. The native hook identifies the AES key by its 32 ASCII-hex signature (the first 32 chars of a SHA-256), so it captures reliably even if Conscrypt passes a zero IV at `EVP_CipherInit_ex` time.
   The hook sends the key to loader, which prints it.
5. loader pulls the encrypted EPUB, decrypts it, and writes
   `<book>_decrypted.epub`.
6. To also produce a Kindle file in one step, use:
   ```sh
   python3 loader.py --azw3
   ```
   It runs `ebook-convert` and writes `<book>_decrypted.azw3`.

Copy the resulting `.azw3` to your Kindle (USB, or Send-to-Kindle). **Use AZW3,
not MOBI** — MOBI renders Hebrew poorly.

### Advanced
- If you already pulled the encrypted `.epub` and have the key (e.g. from a
  previous run), decrypt just that file without the device:
  ```sh
  python3 loader.py --key 6796f5adb65f0369cd7926f82b47d89d --epub book.epub
  ```
- Or call the decryptor directly (key may be the 32-char ASCII key or its
  64-char hex):
  ```sh
  python3 decrypt.py book.epub 6796f5adb65f0369cd7926f82b47d89d -o out.epub
  ```

---

## How it works (technical)
- Evrit stores each book as an EPUB under
  `/data/data/com.yit.evritViewer/files/Books/com_yit_evritP<id>.epub`.
- Inside the EPUB (a zip), every `OEBPS/Text/*.xhtml` chapter body is encrypted
  with **AES-256-CBC**, PKCS#7 padding, using a **fixed IV**:
  ```
  72 20 40 12 1a 03 e9 22 d9 c1 1b 22 00 8d 15 04
  ```
  and a 32-byte key = the first 32 chars of
  `SHA-256(bookToken + deviceId + userToken)` used as ASCII bytes.
- `hook.js` hooks the native cipher init and, whenever it sees the fixed IV
  during a decrypt, grabs the key and sends it back to `loader.py`.
- `decrypt.py` then AES-decrypts each XHTML entry, strips padding, and rebuilds a
  valid EPUB (mimetype first, stored uncompressed, per the EPUB spec).

---

## If it breaks
- **frida can't attach / no key:** make sure `frida-server` matches your frida
  version, the phone is the only USB device, and you actually opened a book.
- **Wrong/garbage decryption:** the captured key is wrong only if the app
  computed it with a different `deviceId`. Opening the book normally in Evrit
  (not via a crafted intent) avoids this.
- **Cipher/IV changed:** Evrit may update the constant IV in
  `CryptoHelper.<clinit>`. Update `KNOWN_IV` in `hook.js` (and `DEFAULT_IV` in
  `decrypt.py`) to match. Find it by searching the APK for the
  `"AES/CBC/PKCS7Padding"` string and reading the class initializer.

Pull requests with fixes are very welcome.
