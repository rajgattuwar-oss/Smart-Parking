import re
from datetime import datetime

EMAIL_REGEX = re.compile(r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$')
PHONE_REGEX = re.compile(r'^\+?[0-9\s\-]{7,15}$')
LICENSE_PLATE_REGEX = re.compile(r'^[A-Z0-9\s\-]{4,15}$', re.IGNORECASE)

def is_valid_email(email: str) -> bool:
    if not email or not isinstance(email, str):
        return False
    return bool(EMAIL_REGEX.match(email.strip()))

def is_valid_phone(phone: str) -> bool:
    if not phone:
        return True  # phone may be optional
    return bool(PHONE_REGEX.match(phone.strip()))

def is_valid_license_plate(plate: str) -> bool:
    if not plate or not isinstance(plate, str):
        return False
    return bool(LICENSE_PLATE_REGEX.match(plate.strip()))

def parse_iso_datetime(dt_str: str):
    """Parse ISO datetime string or formatted string."""
    if not dt_str:
        return None
    for fmt in ('%Y-%m-%dT%H:%M:%S', '%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'):
        try:
            return datetime.strptime(dt_str, fmt)
        except ValueError:
            continue
    return None
