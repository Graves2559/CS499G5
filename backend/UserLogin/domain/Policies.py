'''
Policies.py

Domain rules for accounts: what a valid username, email, password and phone number look like. Pure
functions, no I/O.
'''
import re

from CommonErrors.Errors import ValidationError

_USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]{3,32}$")
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_MAX_EMAIL_LENGTH = 200
# E.164: an optional leading "+", then 8-15 digits -- permissive about formatting (spaces/dashes are
# stripped before this is checked), but still catches obvious typos.
_PHONE_PATTERN = re.compile(r"^\+?[0-9]{8,15}$")
PHONE_REPLACEMENT_PROBATION_WEEKS = (2, 4)


def checkPasswordStrength(password: str) -> bool:
    # At least 8 characters, with an uppercase letter, a lowercase letter, a digit, and a special character
    has_upper = any(c.isupper() for c in password)
    has_lower = any(c.islower() for c in password)
    has_digit = any(c.isdigit() for c in password)
    has_special = any(not c.isalnum() for c in password)
    return len(password) >= 8 and has_upper and has_lower and has_digit and has_special


def requireStrongPassword(password: str):
    if not checkPasswordStrength(password):
        raise ValidationError("Password does not meet strength requirements.")


def requireValidUsername(username: str):
    if not _USERNAME_PATTERN.match(username):
        raise ValidationError("Username must be 3-32 characters: letters, numbers, dot, dash or underscore.")


def requireValidEmail(email: str):
    if not _EMAIL_PATTERN.match(email) or len(email) > _MAX_EMAIL_LENGTH:
        raise ValidationError("Enter a valid email address.")


# Normalizes common formatting (spaces, dashes, parentheses) before validating.
def normalizePhone(phone: str) -> str:
    return re.sub(r"[\s().-]", "", phone or "")


def requireValidPhone(phone: str):
    if not _PHONE_PATTERN.match(normalizePhone(phone)):
        raise ValidationError("Enter a valid phone number (8-15 digits, optionally starting with +).")


# RQ10 Case A: a replaced phone number sits in a 2- or 4-week probation period (chosen via a dropdown)
# before it takes effect, and cannot be cancelled once scheduled.
def requireValidProbationWeeks(weeks: int):
    if weeks not in PHONE_REPLACEMENT_PROBATION_WEEKS:
        raise ValidationError(f"Choose a probation period of {' or '.join(map(str, PHONE_REPLACEMENT_PROBATION_WEEKS))} weeks.")
