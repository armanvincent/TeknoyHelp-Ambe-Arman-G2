from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from .models import Category, ErrandRequest

Status = ErrandRequest.Status
PASSWORD = 'Str0ng!Passw0rd#2026'


def make_user(username, role=User.Role.MEMBER):
    return User.objects.create_user(
        username=username, email=f'{username}@cit.edu', password=PASSWORD, role=role
    )


class ErrandTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user('owner')
        cls.taker = make_user('taker')
        cls.other = make_user('other')
        cls.admin = make_user('admin_user', role=User.Role.ADMIN)
        cls.category = Category.objects.first() or Category.objects.create(name='Test')

    def login(self, user):
        self.client.login(username=user.username, password=PASSWORD)

    def make_errand(self, **kwargs):
        data = {
            'owner': self.owner,
            'category': self.category,
            'title': 'Claim my diploma',
            'description': 'Please claim it at the registrar office.',
            'location': 'Registrar Office',
            'deadline': timezone.now() + timedelta(days=2),
            'reward': '50.00',
        }
        data.update(kwargs)
        return ErrandRequest.objects.create(**data)

    def form_data(self, **overrides):
        deadline = timezone.localtime(timezone.now() + timedelta(days=2))
        data = {
            'category': self.category.pk,
            'title': 'Buy a blue notebook',
            'description': 'Please buy a blue notebook at the bookstore.',
            'location': 'CIT-U bookstore',
            'deadline': deadline.strftime('%Y-%m-%dT%H:%M'),
            'reward': '40.00',
        }
        data.update(overrides)
        return data


class CreateErrandTests(ErrandTestBase):
    def test_valid_input_creates_errand_for_logged_in_user(self):
        self.login(self.owner)
        response = self.client.post(reverse('errand_create'), self.form_data())
        errand = ErrandRequest.objects.get()
        self.assertRedirects(response, reverse('errand_detail', args=[errand.pk]))
        self.assertEqual(errand.owner, self.owner)
        self.assertEqual(errand.status, Status.OPEN)

    def test_past_deadline_is_rejected(self):
        self.login(self.owner)
        past = timezone.localtime(timezone.now() - timedelta(days=1)).strftime('%Y-%m-%dT%H:%M')
        response = self.client.post(reverse('errand_create'), self.form_data(deadline=past))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'The deadline must be in the future.')
        self.assertFalse(ErrandRequest.objects.exists())

    def test_short_title_is_rejected(self):
        self.login(self.owner)
        response = self.client.post(reverse('errand_create'), self.form_data(title='abc'))
        self.assertContains(response, 'Title must be at least 5 characters.')
        self.assertFalse(ErrandRequest.objects.exists())

    def test_zero_reward_is_rejected(self):
        self.login(self.owner)
        response = self.client.post(reverse('errand_create'), self.form_data(reward='0'))
        self.assertIn('reward', response.context['form'].errors)
        self.assertFalse(ErrandRequest.objects.exists())

    def test_duplicate_open_title_is_rejected(self):
        self.make_errand(title='Buy a blue notebook')
        self.login(self.owner)
        response = self.client.post(reverse('errand_create'), self.form_data())
        self.assertIn('title', response.context['form'].errors)
        self.assertEqual(ErrandRequest.objects.count(), 1)


class AccessControlTests(ErrandTestBase):
    def test_login_required_for_every_core_page(self):
        errand = self.make_errand()
        urls = [
            reverse('errand_list'),
            reverse('errand_create'),
            reverse('my_requests'),
            reverse('my_tasks'),
            reverse('errand_detail', args=[errand.pk]),
            reverse('errand_edit', args=[errand.pk]),
            reverse('errand_delete', args=[errand.pk]),
        ]
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_other_user_cannot_edit_someone_elses_errand(self):
        errand = self.make_errand()
        self.login(self.other)
        url = reverse('errand_edit', args=[errand.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, self.form_data(title='Hacked title')).status_code, 404)
        errand.refresh_from_db()
        self.assertEqual(errand.title, 'Claim my diploma')

    def test_other_user_cannot_delete_someone_elses_errand(self):
        errand = self.make_errand()
        self.login(self.other)
        response = self.client.post(reverse('errand_delete', args=[errand.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(ErrandRequest.objects.filter(pk=errand.pk).exists())

    def test_delete_page_does_not_delete_on_get(self):
        errand = self.make_errand()
        self.login(self.owner)
        response = self.client.get(reverse('errand_delete', args=[errand.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(ErrandRequest.objects.filter(pk=errand.pk).exists())

    def test_owner_can_delete_open_errand_with_post(self):
        errand = self.make_errand()
        self.login(self.owner)
        response = self.client.post(reverse('errand_delete', args=[errand.pk]))
        self.assertRedirects(response, reverse('my_requests'))
        self.assertFalse(ErrandRequest.objects.filter(pk=errand.pk).exists())

    def test_status_actions_refuse_get_requests(self):
        errand = self.make_errand()
        self.login(self.taker)
        response = self.client.get(reverse('errand_accept', args=[errand.pk]))
        self.assertEqual(response.status_code, 405)

    def test_admin_cannot_post_errands(self):
        self.login(self.admin)
        url = reverse('errand_create')
        response = self.client.post(url, self.form_data())
        self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)
        self.assertFalse(ErrandRequest.objects.exists())

    def test_member_cannot_open_admin_manage_page(self):
        self.login(self.owner)
        response = self.client.get(reverse('manage_errands'))
        self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)

    def test_outsider_cannot_view_accepted_errand(self):
        errand = self.make_errand(status=Status.ACCEPTED, taker=self.taker)
        self.login(self.other)
        response = self.client.get(reverse('errand_detail', args=[errand.pk]))
        self.assertRedirects(response, reverse('errand_list'), fetch_redirect_response=False)

    def test_admin_can_view_and_delete_any_errand(self):
        errand = self.make_errand(status=Status.ACCEPTED, taker=self.taker)
        self.login(self.admin)
        self.assertEqual(self.client.get(reverse('errand_detail', args=[errand.pk])).status_code, 200)
        self.client.post(reverse('admin_errand_delete', args=[errand.pk]))
        self.assertFalse(ErrandRequest.objects.filter(pk=errand.pk).exists())


class WorkflowTests(ErrandTestBase):
    def test_taker_can_accept_open_errand(self):
        errand = self.make_errand()
        self.login(self.taker)
        self.client.post(reverse('errand_accept', args=[errand.pk]))
        errand.refresh_from_db()
        self.assertEqual(errand.status, Status.ACCEPTED)
        self.assertEqual(errand.taker, self.taker)

    def test_owner_cannot_accept_own_errand(self):
        errand = self.make_errand()
        self.login(self.owner)
        self.client.post(reverse('errand_accept', args=[errand.pk]))
        errand.refresh_from_db()
        self.assertEqual(errand.status, Status.OPEN)

    def test_second_user_cannot_accept_an_already_accepted_errand(self):
        errand = self.make_errand(status=Status.ACCEPTED, taker=self.taker)
        self.login(self.other)
        self.client.post(reverse('errand_accept', args=[errand.pk]))
        errand.refresh_from_db()
        self.assertEqual(errand.taker, self.taker)

    def test_expired_errand_cannot_be_accepted(self):
        errand = self.make_errand(deadline=timezone.now() - timedelta(hours=1))
        self.login(self.taker)
        self.client.post(reverse('errand_accept', args=[errand.pk]))
        errand.refresh_from_db()
        self.assertEqual(errand.status, Status.OPEN)

    def test_full_flow_accept_complete_confirm(self):
        errand = self.make_errand()
        self.login(self.taker)
        self.client.post(reverse('errand_accept', args=[errand.pk]))
        self.client.post(reverse('errand_complete', args=[errand.pk]))
        errand.refresh_from_db()
        self.assertEqual(errand.status, Status.COMPLETED)

        self.client.logout()
        self.login(self.owner)
        self.client.post(reverse('errand_confirm', args=[errand.pk]))
        errand.refresh_from_db()
        self.assertEqual(errand.status, Status.CONFIRMED)
        self.assertIsNotNone(errand.confirmed_at)

    def test_taker_cannot_confirm_their_own_reward(self):
        errand = self.make_errand(status=Status.COMPLETED, taker=self.taker)
        self.login(self.taker)
        self.client.post(reverse('errand_confirm', args=[errand.pk]))
        errand.refresh_from_db()
        self.assertEqual(errand.status, Status.COMPLETED)

    def test_taker_can_withdraw_and_errand_reopens(self):
        errand = self.make_errand(status=Status.ACCEPTED, taker=self.taker)
        self.login(self.taker)
        self.client.post(reverse('errand_withdraw', args=[errand.pk]))
        errand.refresh_from_db()
        self.assertEqual(errand.status, Status.OPEN)
        self.assertIsNone(errand.taker)

    def test_owner_can_cancel_accepted_errand(self):
        errand = self.make_errand(status=Status.ACCEPTED, taker=self.taker)
        self.login(self.owner)
        url = reverse('errand_cancel', args=[errand.pk])
        self.assertEqual(self.client.get(url).status_code, 200)  # confirmation page
        errand.refresh_from_db()
        self.assertEqual(errand.status, Status.ACCEPTED)  # GET changes nothing
        self.client.post(url)
        errand.refresh_from_db()
        self.assertEqual(errand.status, Status.CANCELLED)
        self.assertIsNotNone(errand.cancelled_at)

    def test_open_errand_cannot_be_cancelled(self):
        errand = self.make_errand()
        self.login(self.owner)
        self.client.post(reverse('errand_cancel', args=[errand.pk]))
        errand.refresh_from_db()
        self.assertEqual(errand.status, Status.OPEN)

    def test_only_the_owner_can_cancel(self):
        errand = self.make_errand(status=Status.ACCEPTED, taker=self.taker)
        self.login(self.other)
        response = self.client.post(reverse('errand_cancel', args=[errand.pk]))
        self.assertEqual(response.status_code, 404)

    def test_accepted_errand_past_deadline_is_overdue(self):
        errand = self.make_errand(
            status=Status.ACCEPTED, taker=self.taker,
            deadline=timezone.now() - timedelta(hours=2),
        )
        self.assertTrue(errand.is_overdue)
        self.assertEqual(errand.get_status_display(), 'Overdue')


class BrowseTests(ErrandTestBase):
    def test_browse_shows_only_other_users_open_errands(self):
        self.make_errand(title='My own errand here')
        self.make_errand(owner=self.other, title='Buy school supplies')
        self.make_errand(owner=self.other, title='Already taken errand',
                         status=Status.ACCEPTED, taker=self.taker)
        self.make_errand(owner=self.other, title='Expired old errand',
                         deadline=timezone.now() - timedelta(days=1))
        self.login(self.owner)
        response = self.client.get(reverse('errand_list'))
        self.assertContains(response, 'Buy school supplies')
        self.assertNotContains(response, 'My own errand here')
        self.assertNotContains(response, 'Already taken errand')
        self.assertNotContains(response, 'Expired old errand')

    def test_search_filters_results(self):
        self.make_errand(title='Print my thesis')
        self.make_errand(title='Claim my diploma')
        self.login(self.taker)
        response = self.client.get(reverse('errand_list'), {'q': 'thesis'})
        self.assertContains(response, 'Print my thesis')
        self.assertNotContains(response, 'Claim my diploma')

    def test_bad_filter_values_do_not_crash(self):
        self.login(self.taker)
        response = self.client.get(reverse('errand_list'), {'min_reward': 'abc', 'page': 'xyz'})
        self.assertEqual(response.status_code, 200)


class ErrorPageTests(ErrandTestBase):
    def test_unknown_errand_shows_custom_404_page(self):
        self.login(self.owner)
        response = self.client.get('/errands/999999/')
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, '404.html')
        self.assertContains(response, 'Page not found', status_code=404)