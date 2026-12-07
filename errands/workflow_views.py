from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.models import User
from . import notifications
from .models import ChatMessage, ErrandRequest
from .views import paginate

MEMBER = User.Role.MEMBER
ADMIN = User.Role.ADMIN
Status = ErrandRequest.Status


def _change_status(request, pk, required_status, role_field, new_values, success_msg, error_msg,
                   notify=None):
    """Change the status only if the errand is in the right state and belongs to this user.
    `notify` is a function from errands/notifications.py that is called when the change worked."""
    filters = {'pk': pk, 'status': required_status, role_field: request.user}
    with transaction.atomic():
        updated = ErrandRequest.objects.filter(**filters).update(**new_values)
        if updated and notify:
            notify(ErrandRequest.objects.select_related('owner', 'taker').get(pk=pk))
    if updated:
        messages.success(request, success_msg)
    else:
        messages.error(request, error_msg)
    return redirect('errand_detail', pk=pk)


@require_POST
@role_required(MEMBER)
def errand_accept(request, pk):
    errand = get_object_or_404(ErrandRequest, pk=pk)
    if errand.owner_id == request.user.id:
        messages.error(request, 'You cannot accept your own errand.')
    elif errand.deadline <= timezone.now():
        messages.error(request, 'This errand has already passed its deadline.')
    else:
        # The filter on status=OPEN stops two people from accepting the same errand
        with transaction.atomic():
            updated = ErrandRequest.objects.filter(pk=pk, status=Status.OPEN).update(
                status=Status.ACCEPTED, taker=request.user, accepted_at=timezone.now()
            )
            if updated:
                notifications.notify_accepted(
                    ErrandRequest.objects.select_related('owner', 'taker').get(pk=pk)
                )
        if updated:
            messages.success(request, 'You accepted this errand. Open the chat to talk with the owner!')
        else:
            messages.error(request, 'Sorry, someone else already accepted this errand.')
    return redirect('errand_detail', pk=pk)


@require_POST
@role_required(MEMBER)
def errand_withdraw(request, pk):
    with transaction.atomic():
        updated = ErrandRequest.objects.filter(
            pk=pk, status=Status.ACCEPTED, taker=request.user
        ).update(status=Status.OPEN, taker=None, accepted_at=None)
        if updated:
            # The next taker must not see the chat of the previous one (BR-18)
            ChatMessage.objects.filter(errand_id=pk).delete()
            notifications.notify_withdrawn(
                ErrandRequest.objects.select_related('owner').get(pk=pk), request.user
            )
    if updated:
        messages.success(request, 'You withdrew from this errand. It is open again.')
    else:
        messages.error(request, 'You cannot withdraw from this errand.')
    return redirect('errand_detail', pk=pk)


@require_POST
@role_required(MEMBER)
def errand_complete(request, pk):
    return _change_status(
        request, pk, Status.ACCEPTED, 'taker',
        {'status': Status.COMPLETED, 'completed_at': timezone.now()},
        'Marked as completed. Waiting for the owner to confirm your reward.',
        'You cannot complete this errand.',
        notify=notifications.notify_completed,
    )


@require_POST
@role_required(MEMBER)
def errand_confirm(request, pk):
    return _change_status(
        request, pk, Status.COMPLETED, 'owner',
        {'status': Status.CONFIRMED, 'confirmed_at': timezone.now()},
        'Reward confirmed. This errand is now closed.',
        'You cannot confirm this errand.',
        notify=notifications.notify_confirmed,
    )


@role_required(MEMBER)
def errand_cancel(request, pk):
    # 404 for anyone who is not the owner
    errand = get_object_or_404(ErrandRequest, pk=pk, owner=request.user)
    if errand.status != Status.ACCEPTED:
        messages.error(request, 'Only an errand that is in progress can be cancelled.')
        return redirect('errand_detail', pk=pk)

    if request.method == 'POST':
        return _change_status(
            request, pk, Status.ACCEPTED, 'owner',
            {'status': Status.CANCELLED, 'cancelled_at': timezone.now()},
            'Errand cancelled. The task taker has been released from it.',
            'This errand can no longer be cancelled.',
            notify=notifications.notify_cancelled,
        )
    return render(request, 'errands/errand_confirm_cancel.html', {'errand': errand})


@role_required(MEMBER)
def my_tasks(request):
    errands = (
        ErrandRequest.objects.filter(taker=request.user).select_related('category', 'owner')
    )
    current_status = request.GET.get('status', '')
    if current_status in Status.values:
        errands = errands.filter(status=current_status)
    page_obj, querystring = paginate(request, errands, 10)
    return render(request, 'errands/my_tasks.html', {
        'page_obj': page_obj,
        'querystring': querystring,
        'statuses': [s for s in Status.choices if s[0] != Status.OPEN],
        'current_status': current_status,
        'mode': 'tasks',
    })


@role_required(ADMIN)
def manage_errands(request):
    errands = ErrandRequest.objects.select_related('category', 'owner', 'taker')
    current_status = request.GET.get('status', '')
    q = request.GET.get('q', '').strip()
    if current_status in Status.values:
        errands = errands.filter(status=current_status)
    if q:
        errands = errands.filter(
            Q(title__icontains=q) | Q(owner__username__icontains=q) | Q(taker__username__icontains=q)
        )
    page_obj, querystring = paginate(request, errands, 15)
    return render(request, 'errands/manage_errands.html', {
        'page_obj': page_obj,
        'querystring': querystring,
        'statuses': Status.choices,
        'current_status': current_status,
        'q': q,
    })


@role_required(ADMIN)
def admin_errand_delete(request, pk):
    errand = get_object_or_404(ErrandRequest, pk=pk)
    if request.method == 'POST':
        errand.delete()
        messages.success(request, 'Errand deleted by admin.')
        return redirect('manage_errands')
    return render(request, 'errands/errand_confirm_delete.html', {'errand': errand})