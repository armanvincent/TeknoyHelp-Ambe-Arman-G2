from datetime import timedelta

from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from .models import Notification
from .notifications import (
    create_overdue_notifications, delete_old_notifications, notify_chat,
)
from .test_chat import ChatTestBase

Kind = Notification.Kind


class NotificationTestBase(ChatTestBase):
    def setUp(self):
        super().setUp()
        cache.clear()
        cache.set('th_chat_purge', True, 3600)  # keep the chat clean-up quiet

    def notes(self, user, kind=None):
        found = Notification.objects.filter(recipient=user)
        return found.filter(kind=kind) if kind else found


class WorkflowNotificationTests(NotificationTestBase):
    def test_accepting_notifies_the_owner_only(self):
        errand = self.make_errand()
        self.login(self.taker)
        self.client.post(reverse('errand_accept', args=[errand.pk]))
        self.assertEqual(self.notes(self.owner, Kind.ACCEPTED).count(), 1)
        self.assertIn('taker', self.notes(self.owner).get().message)
        self.assertFalse(self.notes(self.taker).exists())

    def test_withdrawing_notifies_the_owner_and_removes_old_chat_notifications(self):
        errand = self.accepted_errand()
        self.login(self.owner)
        self.client.post(reverse('errand_chat_send', args=[errand.pk]), {'body': 'Hi!'})
        self.assertEqual(self.notes(self.taker, Kind.CHAT).count(), 1)
        self.client.logout()
        self.login(self.taker)
        self.client.post(reverse('errand_withdraw', args=[errand.pk]))
        self.assertEqual(self.notes(self.owner, Kind.WITHDRAWN).count(), 1)
        self.assertFalse(self.notes(self.taker, Kind.CHAT).exists())

    def test_completing_notifies_the_owner(self):
        errand = self.accepted_errand()
        self.login(self.taker)
        self.client.post(reverse('errand_complete', args=[errand.pk]))
        self.assertEqual(self.notes(self.owner, Kind.COMPLETED).count(), 1)

    def test_confirming_notifies_the_taker(self):
        errand = self.make_errand(status='completed', taker=self.taker)
        self.login(self.owner)
        self.client.post(reverse('errand_confirm', args=[errand.pk]))
        self.assertEqual(self.notes(self.taker, Kind.CONFIRMED).count(), 1)
        self.assertFalse(self.notes(self.owner).exists())

    def test_cancelling_notifies_the_taker(self):
        errand = self.accepted_errand()
        self.login(self.owner)
        self.client.post(reverse('errand_cancel', args=[errand.pk]))
        self.assertEqual(self.notes(self.taker, Kind.CANCELLED).count(), 1)

    def test_a_failed_action_creates_no_notification(self):
        errand = self.make_errand()  # still open, so it cannot be completed
        self.login(self.taker)
        self.client.post(reverse('errand_complete', args=[errand.pk]))
        self.assertFalse(Notification.objects.exists())


class ChatNotificationTests(NotificationTestBase):
    def send(self, user, errand, text):
        self.client.logout()
        self.login(user)
        self.client.post(reverse('errand_chat_send', args=[errand.pk]), {'body': text})

    def test_messages_are_grouped_while_unread(self):
        errand = self.accepted_errand()
        self.send(self.owner, errand, 'one')
        self.send(self.owner, errand, 'two')
        self.send(self.owner, errand, 'three')
        note = self.notes(self.taker, Kind.CHAT).get()
        self.assertEqual(note.count, 3)
        self.assertIn('3 new messages', note.message)
        self.assertFalse(self.notes(self.owner).exists())  # the sender gets nothing

    def test_a_new_notification_starts_after_the_old_one_was_read(self):
        errand = self.accepted_errand()
        self.send(self.owner, errand, 'one')
        self.notes(self.taker).update(read_at=timezone.now())
        self.send(self.owner, errand, 'two')
        self.assertEqual(self.notes(self.taker, Kind.CHAT).count(), 2)

    def test_the_taker_reply_notifies_the_owner(self):
        errand = self.accepted_errand()
        self.send(self.taker, errand, 'on my way')
        self.assertEqual(self.notes(self.owner, Kind.CHAT).count(), 1)

    def test_opening_the_chat_marks_it_read(self):
        errand = self.accepted_errand()
        self.send(self.owner, errand, 'hello')
        self.client.logout()
        self.login(self.taker)
        self.client.get(reverse('errand_chat', args=[errand.pk]))
        self.assertFalse(self.notes(self.taker).filter(read_at__isnull=True).exists())

    def test_notify_chat_function_ignores_missing_recipient(self):
        errand = self.make_errand()  # nobody accepted it, so the owner is the only person
        self.assertIsNone(notify_chat(errand, self.owner))


class OverdueNotificationTests(NotificationTestBase):
    def overdue_errand(self):
        return self.make_errand(
            status='accepted', taker=self.taker,
            deadline=timezone.now() - timedelta(hours=1),
            accepted_at=timezone.now() - timedelta(days=1),
        )

    def test_owner_and_taker_are_both_told_once(self):
        self.overdue_errand()
        self.assertEqual(create_overdue_notifications(self.owner), 1)
        self.assertEqual(create_overdue_notifications(self.taker), 1)
        self.assertEqual(create_overdue_notifications(self.owner), 0)  # no duplicates
        self.assertEqual(Notification.objects.filter(kind=Kind.OVERDUE).count(), 2)

    def test_errands_that_are_not_overdue_are_ignored(self):
        self.make_errand(status='accepted', taker=self.taker)  # deadline is in 2 days
        self.make_errand(
            status='completed', taker=self.taker, deadline=timezone.now() - timedelta(hours=1)
        )
        self.assertEqual(create_overdue_notifications(self.owner), 0)
        self.assertEqual(create_overdue_notifications(self.taker), 0)

    def test_someone_who_is_not_part_of_the_errand_gets_nothing(self):
        self.overdue_errand()
        self.assertEqual(create_overdue_notifications(self.other), 0)

    def test_it_runs_by_itself_when_the_notification_box_is_loaded(self):
        self.overdue_errand()
        self.login(self.owner)
        response = self.client.get(reverse('notification_panel'))
        self.assertEqual(response.json()['count'], 1)

    def test_old_notifications_are_deleted(self):
        errand = self.make_errand()
        old = Notification.objects.create(
            recipient=self.owner, errand=errand, kind=Kind.ACCEPTED, message='old'
        )
        Notification.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=31))
        Notification.objects.create(
            recipient=self.owner, errand=errand, kind=Kind.ACCEPTED, message='new'
        )
        self.assertEqual(delete_old_notifications(self.owner), 1)
        self.assertEqual(self.notes(self.owner).get().message, 'new')


class NotificationViewTests(NotificationTestBase):
    def make_note(self, user, kind=Kind.ACCEPTED, message='Something happened'):
        errand = self.make_errand()
        return Notification.objects.create(recipient=user, errand=errand, kind=kind, message=message)

    def test_panel_returns_count_and_only_my_notifications(self):
        self.make_note(self.owner, message='For the owner')
        self.make_note(self.other, message='For somebody else')
        self.login(self.owner)
        data = self.client.get(reverse('notification_panel')).json()
        self.assertEqual(data['count'], 1)
        self.assertIn('For the owner', data['html'])
        self.assertNotIn('For somebody else', data['html'])

    def test_open_marks_read_and_goes_to_the_errand(self):
        note = self.make_note(self.owner)
        self.login(self.owner)
        response = self.client.get(reverse('notification_open', args=[note.pk]))
        self.assertRedirects(
            response, reverse('errand_detail', args=[note.errand_id]), fetch_redirect_response=False
        )
        note.refresh_from_db()
        self.assertIsNotNone(note.read_at)

    def test_chat_notification_opens_the_chat(self):
        note = self.make_note(self.owner, kind=Kind.CHAT)
        self.login(self.owner)
        response = self.client.get(reverse('notification_open', args=[note.pk]))
        self.assertRedirects(
            response, reverse('errand_chat', args=[note.errand_id]), fetch_redirect_response=False
        )

    def test_nobody_can_open_someone_elses_notification(self):
        note = self.make_note(self.owner)
        self.login(self.other)
        response = self.client.get(reverse('notification_open', args=[note.pk]))
        self.assertEqual(response.status_code, 404)
        note.refresh_from_db()
        self.assertIsNone(note.read_at)

    def test_mark_all_read_only_touches_my_notifications(self):
        mine = self.make_note(self.owner)
        theirs = self.make_note(self.other)
        self.login(self.owner)
        self.client.post(reverse('notifications_read_all'))
        mine.refresh_from_db()
        theirs.refresh_from_db()
        self.assertIsNotNone(mine.read_at)
        self.assertIsNone(theirs.read_at)

    def test_mark_all_read_needs_post(self):
        self.login(self.owner)
        self.assertEqual(self.client.get(reverse('notifications_read_all')).status_code, 405)

    def test_mark_all_read_ignores_an_outside_redirect_address(self):
        self.login(self.owner)
        response = self.client.post(reverse('notifications_read_all'), {'next': 'https://evil.example/'})
        self.assertRedirects(response, reverse('notification_list'), fetch_redirect_response=False)

    def test_list_page_shows_my_notifications(self):
        self.make_note(self.owner, message='Page message')
        self.login(self.owner)
        response = self.client.get(reverse('notification_list'))
        self.assertContains(response, 'Page message')

    def test_admin_has_no_notifications(self):
        self.login(self.admin)
        self.assertEqual(self.client.get(reverse('notification_list')).status_code, 302)
        self.assertEqual(self.client.get(reverse('notification_panel')).status_code, 302)

    def test_visitors_must_log_in(self):
        self.assertEqual(self.client.get(reverse('notification_panel')).status_code, 302)

    def test_bell_with_unread_number_shows_in_the_member_header_only(self):
        self.make_note(self.owner)
        self.login(self.owner)
        response = self.client.get(reverse('errand_list'))
        self.assertContains(response, 'id="thNotifBtn"')
        self.assertContains(response, 'id="thNotifBadge" >1<')
        self.client.logout()
        self.login(self.admin)
        # follow=True: the admin is sent to their own dashboard page first
        admin_page = self.client.get(reverse('dashboard'), follow=True)
        self.assertNotContains(admin_page, 'id="thNotifBtn"')