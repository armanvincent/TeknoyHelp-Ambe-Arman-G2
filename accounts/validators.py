MAX_PHOTO_SIZE = 2 * 1024 * 1024  # 2 MB


def validate_photo_size(photo):
    """Check the size of a NEW upload only (files already stored are skipped)."""
    if getattr(photo, '_committed', True):
        return
    if photo.size > MAX_PHOTO_SIZE:
        from django.core.exceptions import ValidationError
        raise ValidationError('Profile photo must be 2 MB or smaller.')