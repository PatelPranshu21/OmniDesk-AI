import base64
import hashlib
import hmac
import secrets

from app.core.config import get_settings


def _derive_key(salt: bytes) -> bytes:
    secret = get_settings().jwt_secret_key.encode("utf-8")
    return hashlib.pbkdf2_hmac("sha256", secret, salt, 100_000, dklen=32)


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hmac.new(key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def encrypt_secret(plaintext: str) -> str:
    """Encrypts a secret at rest using PBKDF2-derived key + HMAC-SHA256 authenticated stream."""
    if not plaintext:
        return ""
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    key = _derive_key(salt)
    data = plaintext.encode("utf-8")
    stream = _keystream(key, nonce, len(data))
    ciphertext = bytes(a ^ b for a, b in zip(data, stream))
    tag = hmac.new(key, nonce + ciphertext, hashlib.sha256).digest()
    blob = salt + nonce + tag + ciphertext
    return base64.urlsafe_b64encode(blob).decode("ascii")


def decrypt_secret(token: str) -> str:
    if not token:
        return ""
    blob = base64.urlsafe_b64decode(token.encode("ascii"))
    salt, nonce, tag, ciphertext = blob[:16], blob[16:32], blob[32:64], blob[64:]
    key = _derive_key(salt)
    expected_tag = hmac.new(key, nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("Invalid secret ciphertext or authentication tag")
    stream = _keystream(key, nonce, len(ciphertext))
    plaintext = bytes(a ^ b for a, b in zip(ciphertext, stream))
    return plaintext.decode("utf-8")
