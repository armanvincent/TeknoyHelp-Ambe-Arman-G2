import logging
import uuid
from datetime import timedelta
from io import BytesIO

from django import forms
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db.models import Q
from django.utils import timezone
from PIL import Image, ImageOps

from .models import CHAT_RETENTION_DAYS, ChatMessage, ErrandRequest

logger = logging.getLogger(__name__)
Status = ErrandRequest.Status

MAX_UPLOAD_BYTES = 5 * 1024 * 1024   # biggest photo we accept (before it is shrunk)
MAX_PHOTO_SIDE = 1280                # photos are shrunk to this many pixels on the longest side
MAX_BODY_LENGTH = 1000
MAX_PHOTOS_PER_CHAT = 20
ALLOWED_FORMATS = {'JPEG', 'PNG', 'WEBP', 'GIF'}
PURGE_LOCK_KEY = 'th_chat_purge'
PURGE_EVERY_SECONDS = 30 * 60


def process_chat_image(upload):
    """Check that the upload is really a picture, then shrink it and save it as a JPEG.
    This keeps the database storage small and removes hidden data such as GPS tags."""
    try:
        upload.seek(0)
        image = Image.open(upload)
        image_format = image.format
        image.load()
    except Exception:
        raise ValidationError('That file is not a valid image. Please send a JPG, PNG, WEBP or GIF photo.')
    if image_format not in ALLOWED_FORMATS:
        raise ValidationError('Please send a JPG, PNG, WEBP or GIF photo.')

    image = ImageOps.exif_transpose(image)
    if image.mode in ('RGBA', 'LA', 'P'):
        image = image.convert('RGBA')
        background = Image.new('RGB', image.size, (255, 255, 255))
        background.paste(image, mask=image.split()[-1])
        image = background
    else:
        image = image.convert('RGB')
    image.thumbnail((MAX_PHOTO_SIDE, MAX_PHOTO_SIDE))

    buffer = BytesIO()
    image.save(buffer, 'JPEG', quality=82, optimize=True)
    return ContentFile(buffer.getvalue(), name=f'{uuid.uuid4().hex}.jpg')


class ChatMessageForm(forms.Form):
    body = forms.CharField(required=False, max_length=MAX_BODY_LENGTH)
    image = forms.FileField(required=False)

    def clean_body(self):
        return (self.cleaned_data.get('body') or '').strip()

    def clean_image(self):
        upload = self.cleaned_data.get('image')
        if not upload:
            return None
        if upload.size > MAX_UPLOAD_BYTES:
            raise ValidationError('That photo is too big. Please use a photo under 5 MB.')
        return process_chat_image(upload)

    def clean(self):
        cleaned = super().clean()
        if not self.errors and not cleaned.get('body') and not cleaned.get('image'):
            raise ValidationError('Write a message or attach a photo.')
        return cleaned


def purge_expired_chats(now=None):
    """Delete the chat messages (and their photos) of errands that were finished or cancelled
    more than CHAT_RETENTION_DAYS ago. The errands themselves are kept for the history.
    Returns the number of deleted messages."""
    now = now or timezone.now()
    cutoff = now - timedelta(days=CHAT_RETENTION_DAYS)
    expired = ChatMessage.objects.filter(
        Q(errand__status=Status.CONFIRMED, errand__confirmed_at__lte=cutoff)
        | Q(errand__status=Status.CANCELLED, errand__cancelled_at__lte=cutoff)
    )
    deleted, _ = expired.delete()
    return deleted


def purge_if_due():
    """Run the clean-up at most once every 30 minutes (used at login and when a chat is opened)."""
    if cache.add(PURGE_LOCK_KEY, True, PURGE_EVERY_SECONDS):
        try:
            return purge_expired_chats()
        except Exception:
            logger.exception('Could not purge expired chats')
    return 0