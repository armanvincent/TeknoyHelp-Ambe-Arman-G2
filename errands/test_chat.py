import tempfile
from datetime import timedelta
from io import BytesIO

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .chat import MAX_PHOTOS_PER_CHAT, purge_expired_chats, purge_if_due
from .models import ChatMessage, ErrandRequest
from .tests import ErrandTestBase

Status = ErrandRequest.Status


def image_bytes(size=(60, 40), color='red', image_format='PNG'):
    buffer = BytesIO()
    Image.new('RGB', size, color).save(buffer, image_format)
    return buffer.getvalue()


def png_upload(size=(60, 40), name='photo.png'):
    return SimpleUploadedFile(name, image_bytes(size), content_type='image/png')


class ChatTestBase(ErrandTestBase):
    def setUp(self):
        super().setUp()
        # Keep the lazy clean-up quiet unless a test calls it on purpose
        cache.set('th_chat_purge', True, 3600)
        # Never touch Supabase from the tests: keep chat photos in a temporary folder
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        field = ChatMessage._meta.get_field('image')
        original = field.storage
        field.storage = FileSystemStorage(location=self.tmp.name)
        self.addCleanup(setattr, field, 'storage', original)

    def accepted_errand(self, **kwargs):
        return self.make_errand(status=Status.ACCEPTED, taker=self.taker, **kwargs)

    def finished_errand(self, days_ago, status=Status.CONFIRMED):
        when = timezone.now() - timedelta(days=days_ago)
        extra = {'confirmed_at': when} if status == Status.CONFIRMED else {'cancelled_at': when}
        return self.make_errand(status=status, taker=self.taker, **extra)

    def say(self, errand, user, body='Hello there'):
        return ChatMessage.objects.create(errand=errand, sender=user, body=body)

    def send(self, errand, **data):
        return self.client.post(reverse('errand_chat_send', args=[errand.pk]), data)


class ChatAccessTests(ChatTestBase):
    def test_owner_and_taker_can_open_the_chat(self):
        errand = self.accepted_errand()
        for user in (self.owner, self.taker):
            with self.subTest(user=user.username):
                self.client.logout()
                self.login(user)
                response = self.client.get(reverse('errand_chat', args=[errand.pk]))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'Write a message')

    def test_outsider_gets_404_everywhere(self):
        errand = self.accepted_errand()
        message = self.say(errand, self.owner)
        self.login(self.other)
        urls = [
            reverse('errand_chat', args=[errand.pk]),
            reverse('errand_chat_poll', args=[errand.pk]),
            reverse('errand_chat_photo', args=[errand.pk, message.pk]),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.send(errand, body='sneaky').status_code, 404)
        self.assertEqual(ChatMessage.objects.count(), 1)

    def test_login_required(self):
        errand = self.accepted_errand()
        url = reverse('errand_chat', args=[errand.pk])
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_admin_cannot_read_chats(self):
        errand = self.accepted_errand()
        self.login(self.admin)
        response = self.client.get(reverse('errand_chat', args=[errand.pk]))
        self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)

    def test_chat_is_not_available_before_someone_accepts(self):
        errand = self.make_errand()
        self.login(self.owner)
        response = self.client.get(reverse('errand_chat', args=[errand.pk]))
        self.assertRedirects(response, reverse('errand_detail', args=[errand.pk]))

    def test_sending_requires_post(self):
        errand = self.accepted_errand()
        self.login(self.owner)
        response = self.client.get(reverse('errand_chat_send', args=[errand.pk]))
        self.assertEqual(response.status_code, 405)


class ChatSendTests(ChatTestBase):
    def test_participant_can_send_text(self):
        errand = self.accepted_errand()
        self.login(self.taker)
        response = self.send(errand, body='  On my way!  ')
        self.assertRedirects(response, reverse('errand_chat', args=[errand.pk]))
        message = ChatMessage.objects.get()
        self.assertEqual(message.sender, self.taker)
        self.assertEqual(message.body, 'On my way!')

    def test_empty_message_is_rejected(self):
        errand = self.accepted_errand()
        self.login(self.owner)
        self.send(errand, body='   ')
        self.assertFalse(ChatMessage.objects.exists())

    def test_too_long_message_is_rejected(self):
        errand = self.accepted_errand()
        self.login(self.owner)
        self.send(errand, body='x' * 1001)
        self.assertFalse(ChatMessage.objects.exists())

    def test_cannot_send_when_the_errand_is_finished_or_cancelled(self):
        for status in (Status.CONFIRMED, Status.CANCELLED):
            with self.subTest(status=status):
                errand = self.finished_errand(days_ago=1, status=status)
                self.client.logout()
                self.login(self.owner)
                self.send(errand, body='too late')
        self.assertFalse(ChatMessage.objects.exists())

    def test_can_send_while_waiting_for_confirmation(self):
        errand = self.make_errand(status=Status.COMPLETED, taker=self.taker)
        self.login(self.owner)
        self.send(errand, body='Thanks, checking now')
        self.assertEqual(ChatMessage.objects.count(), 1)

    def test_big_photo_is_shrunk_and_saved_as_jpeg(self):
        errand = self.accepted_errand()
        self.login(self.taker)
        self.send(errand, image=png_upload(size=(2400, 1800)))
        message = ChatMessage.objects.get()
        self.assertTrue(message.image.name.endswith('.jpg'))
        with message.image.open('rb') as stored:
            photo = Image.open(stored)
            photo.load()
        self.assertEqual(photo.format, 'JPEG')
        self.assertLessEqual(max(photo.size), 1280)

    def test_text_and_photo_can_be_sent_together(self):
        errand = self.accepted_errand()
        self.login(self.taker)
        self.send(errand, body='Here is the receipt', image=png_upload())
        message = ChatMessage.objects.get()
        self.assertEqual(message.body, 'Here is the receipt')
        self.assertTrue(message.image)

    def test_a_file_that_is_not_an_image_is_rejected(self):
        errand = self.accepted_errand()
        self.login(self.taker)
        fake = SimpleUploadedFile('virus.png', b'this is not a picture', content_type='image/png')
        self.send(errand, image=fake)
        self.assertFalse(ChatMessage.objects.exists())

    def test_oversized_upload_is_rejected(self):
        errand = self.accepted_errand()
        self.login(self.taker)
        huge = SimpleUploadedFile('huge.jpg', b'0' * (5 * 1024 * 1024 + 1), content_type='image/jpeg')
        self.send(errand, image=huge)
        self.assertFalse(ChatMessage.objects.exists())

    def test_photo_limit_per_chat(self):
        errand = self.accepted_errand()
        for i in range(MAX_PHOTOS_PER_CHAT):
            ChatMessage.objects.create(errand=errand, sender=self.owner, image=f'chat/fake{i}.jpg')
        self.login(self.taker)
        self.send(errand, image=png_upload())
        self.assertEqual(ChatMessage.objects.count(), MAX_PHOTOS_PER_CHAT)


class ChatReadTests(ChatTestBase):
    def test_poll_returns_only_newer_messages(self):
        errand = self.accepted_errand()
        first = self.say(errand, self.owner, 'first one')
        second = self.say(errand, self.taker, 'second one')
        self.login(self.owner)
        data = self.client.get(reverse('errand_chat_poll', args=[errand.pk]), {'after': first.pk}).json()
        self.assertIn('second one', data['html'])
        self.assertNotIn('first one', data['html'])
        self.assertEqual(data['last_id'], second.pk)
        self.assertTrue(data['open'])

    def test_message_text_is_escaped(self):
        errand = self.accepted_errand()
        self.say(errand, self.owner, '<b>hi</b>')
        self.login(self.taker)
        response = self.client.get(reverse('errand_chat', args=[errand.pk]))
        self.assertNotContains(response, '<b>hi</b>')
        self.assertContains(response, '&lt;b&gt;hi&lt;/b&gt;')

    def test_photo_is_only_served_to_the_owner_and_taker(self):
        errand = self.accepted_errand()
        message = ChatMessage.objects.create(errand=errand, sender=self.owner)
        message.image.save('x.jpg', ContentFile(image_bytes(image_format='JPEG')), save=True)
        url = reverse('errand_chat_photo', args=[errand.pk, message.pk])

        self.login(self.taker)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/jpeg')
        self.assertTrue(b''.join(response.streaming_content).startswith(b'\xff\xd8'))

        self.client.logout()
        self.login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_finished_chat_is_read_only_but_still_visible(self):
        errand = self.finished_errand(days_ago=2)
        self.say(errand, self.owner, 'see you at the library')
        self.login(self.owner)
        response = self.client.get(reverse('errand_chat', args=[errand.pk]))
        self.assertContains(response, 'see you at the library')
        self.assertContains(response, 'read-only')
        self.assertNotContains(response, 'name="body"')


class ChatRetentionTests(ChatTestBase):
    def test_chat_is_deleted_after_7_days_but_the_errand_stays(self):
        errand = self.finished_errand(days_ago=8)
        self.say(errand, self.owner)
        self.say(errand, self.taker)
        self.assertEqual(purge_expired_chats(), 2)
        self.assertFalse(ChatMessage.objects.exists())
        self.assertTrue(ErrandRequest.objects.filter(pk=errand.pk).exists())

    def test_cancelled_errand_chat_is_deleted_after_7_days(self):
        errand = self.finished_errand(days_ago=8, status=Status.CANCELLED)
        self.say(errand, self.owner)
        purge_expired_chats()
        self.assertFalse(ChatMessage.objects.exists())

    def test_recent_and_active_chats_are_kept(self):
        recent = self.finished_errand(days_ago=6)
        active = self.accepted_errand()
        self.say(recent, self.owner)
        self.say(active, self.owner)
        self.assertEqual(purge_expired_chats(), 0)
        self.assertEqual(ChatMessage.objects.count(), 2)

    def test_photo_file_is_removed_from_storage(self):
        errand = self.finished_errand(days_ago=8)
        message = ChatMessage.objects.create(errand=errand, sender=self.owner)
        message.image.save('x.jpg', ContentFile(image_bytes(image_format='JPEG')), save=True)
        storage, name = message.image.storage, message.image.name
        self.assertTrue(storage.exists(name))
        with self.captureOnCommitCallbacks(execute=True):
            purge_expired_chats()
        self.assertFalse(storage.exists(name))

    def test_expired_chat_is_hidden_even_before_the_clean_up_runs(self):
        errand = self.finished_errand(days_ago=8)
        self.say(errand, self.owner, 'secret old message')
        self.login(self.owner)
        response = self.client.get(reverse('errand_chat', args=[errand.pk]))
        self.assertContains(response, 'chat was deleted')
        self.assertNotContains(response, 'secret old message')

    def test_withdrawing_deletes_the_chat(self):
        errand = self.accepted_errand()
        self.say(errand, self.owner)
        self.login(self.taker)
        self.client.post(reverse('errand_withdraw', args=[errand.pk]))
        errand.refresh_from_db()
        self.assertEqual(errand.status, Status.OPEN)
        self.assertFalse(ChatMessage.objects.exists())

    def test_management_command_deletes_expired_chats(self):
        errand = self.finished_errand(days_ago=9)
        self.say(errand, self.owner)
        call_command('purge_old_chats', verbosity=0)
        self.assertFalse(ChatMessage.objects.exists())

    def test_lazy_clean_up_runs_when_due(self):
        errand = self.finished_errand(days_ago=9)
        self.say(errand, self.owner)
        cache.delete('th_chat_purge')
        self.assertEqual(purge_if_due(), 1)
        self.assertEqual(purge_if_due(), 0)  # not due again for 30 minutes