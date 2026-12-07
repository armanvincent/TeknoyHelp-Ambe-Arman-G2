from django.core.management.base import BaseCommand

from errands.chat import purge_expired_chats


class Command(BaseCommand):
    help = (
        'Delete the chat messages and photos of errands that were finished or cancelled '
        'more than 7 days ago. The errands themselves are kept.'
    )

    def handle(self, *args, **options):
        deleted = purge_expired_chats()
        self.stdout.write(self.style.SUCCESS(f'Deleted {deleted} chat message(s).'))