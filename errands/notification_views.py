from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.models import User
from .models import Notification
from .notifications import PANEL_SIZE, mark_all_read, refresh_for, unread_count
from .views import paginate

MEMBER = User.Role.MEMBER


@role_required(MEMBER)
def notification_list(request):
    """The full page ("See all") with every notification, newest first."""
    refresh_for(request.user)
    page_obj, querystring = paginate(
        request, Notification.objects.filter(recipient=request.user), 20
    )
    return render(request, 'errands/notification_list.html', {
        'page_obj': page_obj,
        'querystring': querystring,
        'notifications': page_obj.object_list,
        'unread': unread_count(request.user),
    })


@role_required(MEMBER)
def notification_panel(request):
    """The header box asks this every ~30 seconds: the unread number + the latest notifications."""
    refresh_for(request.user)
    latest = list(Notification.objects.filter(recipient=request.user)[:PANEL_SIZE])
    html = render_to_string(
        'errands/_notification_items.html', {'notifications': latest}, request=request
    )
    return JsonResponse({'count': unread_count(request.user), 'html': html})


@role_required(MEMBER)
def notification_open(request, pk):
    """Mark one notification as read, then go to the errand or chat it is about.
    Another user's notification gives a 404."""
    notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=['read_at'])
    return redirect(notification.get_url())


@require_POST
@role_required(MEMBER)
def notifications_read_all(request):
    mark_all_read(request.user)
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'count': 0})
    target = request.POST.get('next', '')
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        target = reverse('notification_list')
    return redirect(target)