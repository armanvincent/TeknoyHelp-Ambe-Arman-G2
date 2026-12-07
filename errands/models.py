from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.signals import user_logged_in
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone

from .storage import chat_photo_storage

# Chats are deleted this many days after an errand is finished (reward confirmed) or cancelled
CHAT_RETENTION_DAYS = 7


class Category(models.Model):
    name = models.CharField(max_length=50, unique=True)

    class Meta:
        verbose_name_plural = 'categories'
        ordering = ['name']

    def __str__(self):
        return self.name


class ErrandRequest(models.Model):
    class Status(models.TextChoices):
        OPEN = 'open', 'Open'
        ACCEPTED = 'accepted', 'In progress'
        COMPLETED = 'completed', 'Awaiting confirmation'
        CONFIRMED = 'confirmed', 'Reward confirmed'
        CANCELLED = 'cancelled', 'Cancelled'

    # PROTECT: errand records (and their rewards) must not disappear silently if a user is deleted
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='posted_errands'
    )
    taker = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, related_name='accepted_errands'
    )
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='errands')
    title = models.CharField(max_length=120)
    description = models.TextField()
    location = models.CharField(max_length=150)
    deadline = models.DateTimeField()
    reward = models.DecimalField(
        max_digits=8, decimal_places=2,
        validators=[MinValueValidator(Decimal('1.00')), MaxValueValidator(Decimal('10000.00'))],
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(reward__gt=0),
                name='errand_reward_positive',
            ),
            models.CheckConstraint(
                condition=models.Q(taker__isnull=True) | ~models.Q(taker=models.F('owner')),
                name='errand_taker_not_owner',
            ),
        ]
        indexes = [
            models.Index(fields=['status', 'deadline'], name='errand_status_deadline_idx'),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse('errand_detail', args=[self.pk])

    @property
    def is_overdue(self):
        """An accepted errand whose deadline has passed and is not completed yet."""
        return self.status == self.Status.ACCEPTED and self.deadline < timezone.now()

    def get_status_display(self):
        if self.is_overdue:
            return 'Overdue'
        return self._get_FIELD_display(self._meta.get_field('status'))

    @property
    def badge_class(self):
        if self.is_overdue:
            return 'danger'
        return {
            'open': 'success',
            'accepted': 'primary',
            'completed': 'info',
            'confirmed': 'dark',
            'cancelled': 'secondary',
        }[self.status]

    # ---------- In-app chat rules ----------
    @property
    def chat_is_open(self):
        """Messages can be sent only while the errand is in progress or waiting for confirmation."""
        return self.taker_id is not None and self.status in (self.Status.ACCEPTED, self.Status.COMPLETED)

    @property
    def chat_closed_at(self):
        """When the chat stopped accepting messages (errand finished or cancelled)."""
        if self.status == self.Status.CONFIRMED:
            return self.confirmed_at
        if self.status == self.Status.CANCELLED:
            return self.cancelled_at
        return None

    @property
    def chat_expires_at(self):
        closed = self.chat_closed_at
        return closed + timedelta(days=CHAT_RETENTION_DAYS) if closed else None

    @property
    def chat_expired(self):
        expires = self.chat_expires_at
        return expires is not None and expires <= timezone.now()


class ChatMessage(models.Model):
    errand = models.ForeignKey(ErrandRequest, on_delete=models.CASCADE, related_name='chat_messages')
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='chat_messages'
    )
    body = models.TextField(blank=True)
    image = models.ImageField(
        upload_to='chat/%Y/%m/', storage=chat_photo_storage, blank=True, null=True
    )
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sent_at', 'id']
        indexes = [
            models.Index(fields=['errand', 'id'], name='chat_errand_id_idx'),
        ]

    def __str__(self):
        return f'{self.sender} on errand {self.errand_id}'


class Notification(models.Model):
    """One line in a user's notification box (bell icon in the header)."""

    class Kind(models.TextChoices):
        ACCEPTED = 'accepted', 'Errand accepted'
        WITHDRAWN = 'withdrawn', 'Taker withdrew'
        COMPLETED = 'completed', 'Marked as completed'
        CONFIRMED = 'confirmed', 'Reward confirmed'
        CANCELLED = 'cancelled', 'Errand cancelled'
        OVERDUE = 'overdue', 'Errand overdue'
        CHAT = 'chat', 'New chat message'

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications'
    )
    errand = models.ForeignKey(ErrandRequest, on_delete=models.CASCADE, related_name='notifications')
    kind = models.CharField(max_length=10, choices=Kind.choices)
    message = models.TextField()
    # For chat: how many new messages are grouped in this one notification
    count = models.PositiveIntegerField(default=1)
    # default=timezone.now (not auto_now_add) so a grouped chat notification can move to the top
    created_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['recipient', 'read_at'], name='notif_recipient_read_idx'),
        ]

    def __str__(self):
        return f'{self.kind} for {self.recipient}'

    @property
    def is_unread(self):
        return self.read_at is None

    @property
    def icon(self):
        """Name of the icon in templates/partials/_icons.html."""
        return {
            'accepted': 'check', 'withdrawn': 'undo', 'completed': 'check',
            'confirmed': 'check', 'cancelled': 'x', 'overdue': 'alert', 'chat': 'chat',
        }[self.kind]

    @property
    def tone(self):
        """Colour group used by the CSS."""
        if self.kind in ('cancelled', 'overdue'):
            return 'danger'
        if self.kind in ('withdrawn',):
            return 'warn'
        return 'ok'

    def get_url(self):
        # Chat notifications open the chat; everything else opens the errand page
        if self.kind == self.Kind.CHAT:
            return reverse('errand_chat', args=[self.errand_id])
        return reverse('errand_detail', args=[self.errand_id])


@receiver(post_delete, sender=ChatMessage)
def delete_chat_photo_file(sender, instance, **kwargs):
    """Remove the photo from storage when its message is deleted (also for bulk deletes)."""
    if instance.image:
        storage, name = instance.image.storage, instance.image.name
        transaction.on_commit(lambda: storage.delete(name))


@receiver(user_logged_in)
def purge_chats_when_someone_logs_in(sender, request, user, **kwargs):
    """Cheap, throttled clean-up of expired chats (see errands/chat.py)."""
    from .chat import purge_if_due

    purge_if_due()