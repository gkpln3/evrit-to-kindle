// Native key-capture hook for Evrit EPUB decryption.
//
// Modern Evrit decrypts book XHTML through FolioReader's
//   com.folioreader.util.CryptoHelper
// using AES/CBC/PKCS7Padding with a FIXED IV and a 32-byte key that is the
// first 32 hex chars of SHA-256(encryptionKey + deviceId + suffix), used as
// ASCII bytes (AES-256). The `suffix` comes from the app's EncryptedSharedPreferences
// (user_token) and cannot be extracted statically.
//
// frida's Java bridge is broken on Android 16+ (typeof Java === "undefined"),
// so instead of hooking the Java decryptor we hook the native BoringSSL cipher
// init inside libjavacrypto.so and grab the key by matching the known constant
// IV. This needs no Java bridge at all.
//
// Open a book in Evrit (let it render a page). The hook captures the key once
// and sends it back to loader.py via send({type:"key", key:<hex>}).

const KNOWN_IV = [0x72, 0x20, 0x40, 0x12, 0x1a, 0x03, 0xe9, 0x22,
                  0xd9, 0xc1, 0x1b, 0x22, 0x00, 0x8d, 0x15, 0x04];
const KEY_LEN = 32; // AES-256

// Evrit's key is the first 32 chars of SHA-256(...), i.e. 32 ASCII hex chars.
// Capturing any AES-256 *decrypt* whose key bytes are all hex-ASCII reliably
// identifies that key (TLS/random keys are essentially never all hex-ASCII),
// and does not depend on Conscrypt passing the IV at EVP_CipherInit_ex time
// (some builds zero it and set it later).
function isHexAscii(kb) {
  for (var i = 0; i < kb.length; i++) {
    var c = kb[i];
    if (!((c >= 0x30 && c <= 0x39) || (c >= 0x61 && c <= 0x66))) return false;
  }
  return true;
}

function hex(arr) {
  return Array.from(arr).map(function (x) { return x.toString(16).padStart(2, '0'); }).join('');
}

function matchesIV(ivPtr) {
  if (ivPtr.isNull()) return false;
  var ivb = new Uint8Array(ivPtr.readByteArray(16));
  for (var i = 0; i < 16; i++) {
    if (ivb[i] !== KNOWN_IV[i]) return false;
  }
  return true;
}

var captured = false;

function onEnter(args) {
  if (captured) return;
  try {
    var enc = args[5].toInt32();         // 0 = decrypt
    var iv = args[4];
    var key = args[3];
    if (enc === 0 && !key.isNull()) {
      var kb = new Uint8Array(key.readByteArray(KEY_LEN));
      var hit = (kb.length === KEY_LEN) && (matchesIV(iv) || isHexAscii(kb));
      if (hit) {
        captured = true;
        var h = hex(kb);
        console.log("[evrit] captured AES key: " + h);
        send({ type: "key", key: h });
      }
    }
  } catch (e) { /* ignore */ }
}

function attach(modName) {
  var mod = Process.findModuleByName(modName);
  if (!mod) return false;
  console.log("[evrit] hooking " + modName);
  var syms = ["EVP_CipherInit_ex", "EVP_DecryptInit_ex", "EVP_EncryptInit_ex",
              "EVP_CipherInit", "EVP_DecryptInit"];
  syms.forEach(function (s) {
    var addr = mod.findExportByName(s);
    if (!addr) return;
    console.log("[evrit]   + " + s);
    Interceptor.attach(addr, { onEnter: function (a) { onEnter(a); } });
  });
  return true;
}

if (!attach("libjavacrypto.so")) {
  // Wait for the crypto library to be loaded, then hook any *crypto* module.
  var t = setInterval(function () {
    var mods = Process.enumerateModules();
    for (var i = 0; i < mods.length; i++) {
      if (/crypto/i.test(mods[i].name) && attach(mods[i].name)) {
        clearInterval(t);
        break;
      }
    }
  }, 300);
}

console.log("[evrit] native key-capture hook loaded; open a book in Evrit to capture the key");
