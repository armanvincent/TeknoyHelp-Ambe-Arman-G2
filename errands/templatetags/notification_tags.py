from django import template

from errands.notifications import refresh_for, unread_count

register = template.Library()


@register.simple_tag(takes_context=True)
def unread_notifications(context):
    """{% unread_notifications as n %} gives the number shown on the bell in the header."""
    request = context.get('request')
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated or user.role != 'member':
        return 0
    refresh_for(user)
    return unread_count(user)