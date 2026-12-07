import logging

from django.contrib import messages
from django.db import transaction
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.models import User
from .chat import MAX_PHOTOS_PER_CHAT, ChatMessageForm, purge_if_due
from .models import ChatMessage, ErrandRequest
from .notifications import mark_chat_read, notify_chat

logger = logging.getLogger(__name__)
MEMBER = User.Role.MEMBER


def _chat_errand(request, pk):
    """Only the owner and the taker can use a chat (BR-18). Everyone else gets a 404,
    so they cannot even tell that the chat exists."""
    errand = get_object_or_404(
        ErrandRequest.objects.select_related('owner', 'taker', 'category'), pk=pk
    )
    if request.user.id not in (errand.owner_id, errand.taker_id):
        raise Http404
    return errand


@role_required(MEMBER)
def chat_thread(request, pk):
    errand = _chat_errand(request, pk)
    purge_if_due()
    mark_chat_read(request.user, errand)

    if not errand.taker_id:
        messages.error(request, 'The chat opens when someone accepts this errand.')
        return redirect('errand_detail', pk=pk)

    expired = errand.chat_expired
    chat_messages = [] if expired else list(errand.chat_messages.select_related('sender'))
    other = errand.taker if request.user.id == errand.owner_id else errand.owner
    return render(request, 'errands/chat.html', {
        'errand': errand,
        'other': other,
        'chat_messages': chat_messages,
        'last_id': chat_messages[-1].id if chat_messages else 0,
        'can_send': errand.chat_is_open,
        'expired': expired,
        'expires_at': errand.chat_expires_at,
    })


@require_POST
@role_required(MEMBER)
def chat_send(request, pk):
    errand = _chat_errand(request, pk)
    form = ChatMessageForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, ' '.join(error for errors in form.errors.values() for error in errors))
        return redirect('errand_chat', pk=pk)

    image = form.cleaned_data.get('image')
    try:
        with transaction.atomic():
            # Lock the errand so nobody can send a message right after it was finished or cancelled
            locked = ErrandRequest.objects.select_for_update().get(pk=errand.pk)
            if not locked.chat_is_open:
                messages.error(request, 'This chat is closed, so new messages cannot be sent.')
                return redirect('errand_chat', pk=pk)
            if image and locked.chat_messages.exclude(image='').exclude(image__isnull=True).count() >= MAX_PHOTOS_PER_CHAT:
                messages.error(request, f'This chat already has {MAX_PHOTOS_PER_CHAT} photos. Please send text instead.')
                return redirect('errand_chat', pk=pk)
            ChatMessage.objects.create(
                errand=locked,
                sender=request.user,
                body=form.cleaned_data['body'],
                image=image,
            )
            notify_chat(locked, request.user)
    except Exception:
        logger.exception('Could not save a chat message')
        messages.error(request, 'Your message could not be sent. Please try again.')
    return redirect('errand_chat', pk=pk)  # redirect after POST


@role_required(MEMBER)
def chat_poll(request, pk):
    """The chat page asks this every few seconds for messages newer than the last one it has."""
    errand = _chat_errand(request, pk)
    mark_chat_read(request.user, errand)  # they are looking at the chat right now
    try:
        after = max(int(request.GET.get('after', 0)), 0)
    except ValueError:
        after = 0

    new_messages = []
    if errand.taker_id and not errand.chat_expired:
        new_messages = list(errand.chat_messages.filter(id__gt=after).select_related('sender'))
    html = render_to_string(
        'errands/_chat_messages.html',
        {'chat_messages': new_messages, 'errand': errand},
        request=request,
    )
    return JsonResponse({
        'html': html,
        'last_id': new_messages[-1].id if new_messages else after,
        'open': errand.chat_is_open,
    })


@role_required(MEMBER)
def chat_photo(request, pk, message_id):
    """Photos are only handed out to the owner and the taker of the errand."""
    errand = _chat_errand(request, pk)
    message = get_object_or_404(ChatMessage, pk=message_id, errand=errand)
    if not message.image or errand.chat_expired:
        raise Http404
    try:
        photo = message.image.open('rb')
    except Exception:
        raise Http404
    response = FileResponse(photo, content_type='image/jpeg')
    response['Cache-Control'] = 'private, max-age=3600'
    response['X-Content-Type-Options'] = 'nosniff'
    return response