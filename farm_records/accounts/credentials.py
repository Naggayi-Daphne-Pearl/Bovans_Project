"""What people log in with. Workers use a 4-digit PIN (quick to type on a phone); supervisors, owners and
admins see and change far more, so they need a password."""
import re

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from flocks.permissions import is_worker

PIN = re.compile(r'^\d{4}$')
PASSWORD_MIN = 8  # matches Django's MinimumLengthValidator default


def needs_password(user):
    return not is_worker(user)


def secret_error(secret, *, password, user=None):
    """Why this PIN or password is not allowed, or None if it is fine."""
    if not password:
        return None if PIN.match(secret) else 'The PIN must be exactly 4 numbers.'
    try:
        validate_password(secret, user)
    except ValidationError as e:
        return ' '.join(e.messages)
    return None
