import hmac
import hashlib
import json
import base64
import time
import secrets
from werkzeug.security import generate_password_hash, check_password_hash
from config import Config

TOKEN_EXPIRATION_SECONDS = 86400 * 7  # 7 days

def hash_password(password: str) -> str:
    """Generate secure hash for user password."""
    return generate_password_hash(password, method='scrypt')

def verify_password(password: str, password_hash: str) -> bool:
    """Verify raw password against stored hash."""
    return check_password_hash(password_hash, password)

def _b64_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode('utf-8').rstrip('=')

def _b64_decode(data: str) -> bytes:
    padding = '=' * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)

def generate_token(user_id: int, role: str, email: str) -> str:
    """
    Generate a tamper-proof cryptographically signed token containing user payload and expiration.
    """
    payload = {
        "uid": user_id,
        "role": role,
        "email": email,
        "iat": int(time.time()),
        "exp": int(time.time()) + TOKEN_EXPIRATION_SECONDS
    }
    payload_json = json.dumps(payload, separators=(',', ':')).encode('utf-8')
    payload_b64 = _b64_encode(payload_json)

    signature = hmac.new(
        Config.SECRET_KEY.encode('utf-8'),
        payload_b64.encode('utf-8'),
        hashlib.sha256
    ).digest()
    sig_b64 = _b64_encode(signature)

    return f"{payload_b64}.{sig_b64}"

def verify_token(token: str):
    """
    Verify signature and expiration of a token.
    Returns the decoded payload dict if valid, or None if invalid/expired.
    """
    try:
        if not token or '.' not in token:
            return None
        parts = token.split('.')
        if len(parts) != 2:
            return None
        payload_b64, sig_b64 = parts

        expected_sig = hmac.new(
            Config.SECRET_KEY.encode('utf-8'),
            payload_b64.encode('utf-8'),
            hashlib.sha256
        ).digest()

        actual_sig = _b64_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None

        payload_bytes = _b64_decode(payload_b64)
        payload = json.loads(payload_bytes.decode('utf-8'))

        # Check expiration
        if payload.get('exp', 0) < int(time.time()):
            return None

        return payload
    except Exception:
        return None

def generate_qr_token() -> str:
    """Generate a unique secure random hex token for QR verification."""
    return secrets.token_hex(24)

def generate_unique_code(prefix: str) -> str:
    """Generate human-friendly unique code with timestamp and random digits."""
    ts = time.strftime('%Y%m%d')
    rand = secrets.randbelow(9000) + 1000
    return f"{prefix}-{ts}-{rand}"
