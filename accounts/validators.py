import os

from django.core.exceptions import ValidationError

MAX_PHOTO_SIZE = 2 * 1024 * 1024  # 2 MB

# Used when ALLOWED_EMAIL_DOMAINS is missing from the environment,
# so a loading problem can never silently allow every email.
DEFAULT_EMAIL_DOMAINS = ['cit.edu']


def validate_photo_size(photo):
    """Check the size of a NEW upload only (files already stored are skipped)."""
    if getattr(photo, '_committed', True):
        return
    if photo.size > MAX_PHOTO_SIZE:
        raise ValidationError('Profile photo must be 2 MB or smaller.')


def get_allowed_email_domains():
    """Read ALLOWED_EMAIL_DOMAINS from .env, e.g. 'cit.edu' or 'cit.edu,student.cit.edu'.
    Falls back to DEFAULT_EMAIL_DOMAINS if the variable is not set."""
    raw = os.getenv('ALLOWED_EMAIL_DOMAINS', '')
    domains = [d.strip().lower().lstrip('@') for d in raw.split(',') if d.strip()]
    return domains or DEFAULT_EMAIL_DOMAINS


def validate_school_email(email):
    """Only accept emails from the allowed school domains."""
    domains = get_allowed_email_domains()
    domain = email.rsplit('@', 1)[-1].lower()
    if not any(domain == d or domain.endswith('.' + d) for d in domains):
        allowed = ', '.join('@' + d for d in domains)
        raise ValidationError(f'Please use your CIT-U email address ({allowed}).')