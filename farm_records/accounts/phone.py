import re


def normalize_phone(raw):
    """Ugandan numbers to 2567XXXXXXXX. Returns None if it does not look like a phone number."""
    digits = re.sub(r'[\s\-()+]', '', raw or '')
    if not digits.isdigit():
        return None
    if digits.startswith('256') and len(digits) == 12:
        return digits
    if digits.startswith('0') and len(digits) == 10:
        return '256' + digits[1:]
    if len(digits) == 9 and digits[0] == '7':
        return '256' + digits
    return None
