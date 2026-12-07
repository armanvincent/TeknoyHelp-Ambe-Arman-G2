"""Everything about notifications in one place: creating them and reading them."""
from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import ErrandRequest, Notification

Status = ErrandRequest.Status
Kind = Notification.Kind

# Old notifications are deleted after this many days so the table does not grow forever
NOTIFICATION_RETENTION_DAYS = 30
# The overdue check and the clean-up run at most once every 30 seconds per user
REFRESH_EVERY_SECONDS = 30
# How many notifications the small box (desktop) / header panel (phone) shows
PANEL_SIZE = 15


def _name(user):
    return user.get_full_name() or user.username


def notify(recipient, errand, kind, message):
    """Save one notification for one person."""
    if recipient is None:
        return None
    return Notification.objects.create(
        recipient=recipient, errand=errand, kind=kind, message=message
    )


# ---------- One small function for every event in the errand workflow ----------
def notify_accepted(errand):
    notify(errand.owner, errand, Kind.ACCEPTED,
           f'{_name(errand.taker)} accepted your errand "{errand.title}".')


def notify_withdrawn(errand, taker):
    """Call this AFTER the errand was reopened, so pass the taker who left."""
    notify(errand.owner, errand, Kind.WITHDRAWN,
           f'{_name(taker)} withdrew from your errand "{errand.title}". It is open again.')
    # The chat was deleted, so its old "new message" notifications would lead nowhere
    Notification.objects.filter(errand=errand, kind=Kind.CHAT).delete()


def notify_completed(errand):
    notify(errand.owner, errand, Kind.COMPLETED,
           f'{_name(errand.taker)} marked "{errand.title}" as completed. Please confirm the reward.')


def notify_confirmed(errand):
    notify(errand.taker, errand, Kind.CONFIRMED,
           f'{_name(errand.owner)} confirmed your reward for "{errand.title}".')


def notify_cancelled(errand):
    notify(errand.taker, errand, Kind.CANCELLED,
           f'{_name(errand.owner)} cancelled the errand "{errand.title}".')


def notify_chat(errand, sender):
    """Tell the other person about a new chat message.
    While they have not read it yet, new messages are grouped into ONE notification
    ("3 new messages") so a long chat does not flood the box."""
    recipient = errand.taker if sender.id == errand.owner_id else errand.owner
    if recipient is None:
        return None
    with transaction.atomic():
        existing = (
            Notification.objects.select_for_update()
            .filter(recipient=recipient, errand=errand, kind=Kind.CHAT, read_at__isnull=True)
            .first()
        )
        if existing:
            existing.count += 1
            existing.message = (
                f'{_name(sender)} sent you {existing.count} new messages about "{errand.title}".'
            )
            existing.created_at = timezone.now()
            existing.save(update_fields=['count', 'message', 'created_at'])
            return existing
        return notify(recipient, errand, Kind.CHAT,
                      f'{_name(sender)} sent you a message about "{errand.title}".')


# ---------- Overdue (nothing "happens" at the deadline, so we check when someone looks) ----------
def create_overdue_notifications(user):
    """Notify this user about accepted errands (as owner or taker) whose deadline has passed.
    Only one notification per errand and per accepting: if the errand is withdrawn and
    accepted again, it may become overdue (and notify) again."""
    now = timezone.now()
    created = 0
    errands = ErrandRequest.objects.filter(
        Q(owner=user) | Q(taker=user), status=Status.ACCEPTED, deadline__lt=now
    ).select_related('owner', 'taker')

    for errand in errands:
        already = Notification.objects.filter(recipient=user, errand=errand, kind=Kind.OVERDUE)
        if errand.accepted_at:
            already = already.filter(created_at__gte=errand.accepted_at)
        if already.exists():
            continue
        if errand.owner_id == user.id:
            text = f'Your errand "{errand.title}" is overdue. {_name(errand.taker)} has not completed it yet.'
        else:
            text = f'The errand "{errand.title}" is overdue. Please complete it as soon as you can.'
        notify(user, errand, Kind.OVERDUE, text)
        created += 1
    return created


def delete_old_notifications(user):
    cutoff = timezone.now() - timedelta(days=NOTIFICATION_RETENTION_DAYS)
    deleted, _ = Notification.objects.filter(recipient=user, created_at__lt=cutoff).delete()
    return deleted


def refresh_for(user):
    """Cheap, throttled upkeep for one user (overdue check + old notification clean-up)."""
    if cache.add(f'th_notif_refresh_{user.id}', True, REFRESH_EVERY_SECONDS):
        create_overdue_notifications(user)
        delete_old_notifications(user)


# ---------- Reading ----------
def unread_count(user):
    return Notification.objects.filter(recipient=user, read_at__isnull=True).count()


def mark_chat_read(user, errand):
    """Opening (or live-watching) a chat means its "new message" notification is read."""
    return Notification.objects.filter(
        recipient=user, errand=errand, kind=Kind.CHAT, read_at__isnull=True
    ).update(read_at=timezone.now())


def mark_all_read(user):
    return Notification.objects.filter(recipient=user, read_at__isnull=True).update(
        read_at=timezone.now()
    )