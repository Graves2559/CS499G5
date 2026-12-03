'''
Policies.py

Domain rules for accounts: what a valid username, email and password look like. Pure functions, no I/O.
'''
import re

from CommonErrors.Errors import ValidationError

_USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]{3,32}$")
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_MAX_EMAIL_LENGTH = 200
# E.164-ish: an optional leading +, then 7-15 digits (spaces/dashes stripped by the caller first).
_PHONE_PATTERN = re.compile(r"^\+?\d{7,15}$")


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


# RQ6: a phone number is only ever used as a verification-code destination, not displayed/validated beyond
# "looks like a phone number" -- the real check is whether the code sent to it comes back correct.
def requireValidPhoneNumber(phoneNumber: str):
    digitsAndPlus = re.sub(r"[\s().-]", "", phoneNumber or "")
    if not _PHONE_PATTERN.match(digitsAndPlus):
        raise ValidationError("Enter a valid phone number, including the country code.")
