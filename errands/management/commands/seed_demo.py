from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from errands import notifications
from errands.models import Category, ChatMessage, ErrandRequest

Status = ErrandRequest.Status
TEST_PASSWORD = 'Teknoy@2026'  # test password only (it is also written in the README)


def get_user(username, first_name, last_name, role):
    user, _ = User.objects.get_or_create(
        username=username,
        defaults={
            'first_name': first_name,
            'last_name': last_name,
            'email': f'{username}@cit.edu',
            'role': role,
        },
    )
    user.role = role
    if role == User.Role.ADMIN:
        user.is_staff = True
        user.is_superuser = True
    user.set_password(TEST_PASSWORD)  # always reset, so the README password is correct
    user.save()
    return user


class Command(BaseCommand):
    help = 'Create the test accounts and sample errands used to demonstrate TeknoyHelp.'

    @transaction.atomic
    def handle(self, *args, **options):
        get_user('testadmin', 'Test', 'Admin', User.Role.ADMIN)
        ana = get_user('testmember', 'Ana', 'Santos', User.Role.MEMBER)
        ben = get_user('testmember2', 'Ben', 'Reyes', User.Role.MEMBER)

        categories = list(Category.objects.all()) or [Category.objects.create(name='General')]
        now = timezone.now()
        hour = timedelta(hours=1)
        day = timedelta(days=1)

        # title, description, location, reward, owner, taker, status, deadline, extra dates
        demo = [
            ('Claim my Form 138 at the Registrar',
             'Please claim my Form 138 at the Registrar\'s Office and bring it to the library.',
             "Registrar's Office", '50.00', ana, None, Status.OPEN, now + 3 * day, {}),
            ('Buy a blue notebook and a pen',
             'Please buy one blue notebook and one black pen at the school bookstore.',
             'CIT-U bookstore', '40.00', ben, None, Status.OPEN, now + 2 * day, {}),
            ('Submit my clearance form to the Dean',
             'Please submit my signed clearance form to the Dean\'s office before noon.',
             "Dean's Office", '30.00', ana, None, Status.OPEN, now + 1 * day, {}),
            ('Pick up my umbrella at the library',
             'I left my umbrella at the library lost and found. Please pick it up for me.',
             'Library', '25.00', ben, None, Status.OPEN, now + 4 * day, {}),
            ('Print and bind my thesis draft',
             'Print 2 copies of my thesis draft (60 pages) and bind them.',
             'Photocopy center', '80.00', ana, ben, Status.ACCEPTED, now + 1 * day,
             {'accepted_at': now - 3 * hour}),
            ('Return my borrowed book to the library',
             'Please return the book I borrowed. It is already past the due date.',
             'Library', '35.00', ben, ana, Status.ACCEPTED, now - 2 * hour,
             {'accepted_at': now - 1 * day}),
            ('Buy lunch from the canteen',
             'Please buy one chicken meal and a bottle of water for me.',
             'Canteen', '60.00', ana, ben, Status.COMPLETED, now + 1 * day,
             {'accepted_at': now - 5 * hour, 'completed_at': now - 1 * hour}),
            ('Claim my school ID at Student Affairs',
             'Please claim my new school ID at the Student Affairs Office.',
             'Student Affairs Office', '45.00', ben, ana, Status.CONFIRMED, now - 1 * day,
             {'accepted_at': now - 2 * day, 'completed_at': now - 30 * hour,
              'confirmed_at': now - 1 * day}),
            ('Photocopy my class notes',
             'Please photocopy 20 pages of my class notes.',
             'Photocopy center', '20.00', ana, ben, Status.CANCELLED, now + 1 * day,
             {'accepted_at': now - 3 * day, 'cancelled_at': now - 2 * day}),
        ]

        created_count = 0
        for index, (title, description, location, reward, owner, taker, status, deadline, extra) in enumerate(demo):
            if ErrandRequest.objects.filter(owner=owner, title=title).exists():
                continue
            errand = ErrandRequest.objects.create(
                owner=owner,
                taker=taker,
                category=categories[index % len(categories)],
                title=title,
                description=description,
                location=location,
                deadline=deadline,
                reward=Decimal(reward),
                status=status,
                **extra,
            )
            created_count += 1

            if taker:
                ChatMessage.objects.create(
                    errand=errand, sender=owner, body='Hi! Thanks for accepting my errand.'
                )
                ChatMessage.objects.create(
                    errand=errand, sender=taker, body='No problem, I will take care of it.'
                )

            if status == Status.ACCEPTED:
                notifications.notify_accepted(errand)
            elif status == Status.COMPLETED:
                notifications.notify_completed(errand)
            elif status == Status.CONFIRMED:
                notifications.notify_confirmed(errand)
            elif status == Status.CANCELLED:
                notifications.notify_cancelled(errand)

        self.stdout.write(self.style.SUCCESS(
            f'Done. {created_count} new errand(s). Test accounts: testadmin, testmember, '
            f'testmember2 (password: {TEST_PASSWORD}).'
        ))