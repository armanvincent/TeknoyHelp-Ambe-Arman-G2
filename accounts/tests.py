import os
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from .models import User

PASSWORD = 'Str0ng!Passw0rd#2026'
CIT_ONLY = {'ALLOWED_EMAIL_DOMAINS': 'cit.edu'}


def register_data(**overrides):
    data = {
        'first_name': 'Juan',
        'last_name': 'Dela Cruz',
        'username': 'juan_dc',
        'email': 'juan@cit.edu',
        'contact_number': '09171234567',
        'password1': PASSWORD,
        'password2': PASSWORD,
    }
    data.update(overrides)
    return data


class RegistrationTests(TestCase):
    def test_valid_registration_hashes_the_password(self):
        response = self.client.post(reverse('register'), register_data())
        self.assertRedirects(response, reverse('login'))
        user = User.objects.get(username='juan_dc')
        self.assertNotEqual(user.password, PASSWORD)
        self.assertTrue(user.check_password(PASSWORD))
        self.assertEqual(user.role, User.Role.MEMBER)

    def test_password_mismatch_is_rejected(self):
        response = self.client.post(reverse('register'), register_data(password2='different'))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='juan_dc').exists())

    def test_duplicate_email_is_rejected(self):
        User.objects.create_user('first', 'juan@cit.edu', PASSWORD)
        response = self.client.post(reverse('register'), register_data())
        self.assertIn('email', response.context['form'].errors)
        self.assertEqual(User.objects.count(), 1)

    def test_user_cannot_choose_the_admin_role(self):
        self.client.post(reverse('register'), register_data(role='admin'))
        self.assertEqual(User.objects.get(username='juan_dc').role, User.Role.MEMBER)

    @mock.patch.dict(os.environ, CIT_ONLY)
    def test_non_school_email_is_rejected(self):
        response = self.client.post(reverse('register'), register_data(email='juan@gmail.com'))
        self.assertIn('email', response.context['form'].errors)
        self.assertFalse(User.objects.filter(username='juan_dc').exists())

    @mock.patch.dict(os.environ, CIT_ONLY)
    def test_school_email_is_accepted(self):
        self.client.post(reverse('register'), register_data())
        self.assertTrue(User.objects.filter(username='juan_dc').exists())


class LoginLogoutTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create_user('member1', 'member1@cit.edu', PASSWORD)
        cls.admin = User.objects.create_user('admin1', 'admin1@cit.edu', PASSWORD, role=User.Role.ADMIN)

    def test_invalid_credentials_show_an_error(self):
        response = self.client.post(reverse('login'), {'username': 'member1', 'password': 'wrong'})
        self.assertContains(response, 'Invalid username or password')

    def test_member_lands_on_member_dashboard(self):
        response = self.client.post(
            reverse('login'), {'username': 'member1', 'password': PASSWORD}, follow=True
        )
        self.assertEqual(response.redirect_chain[-1][0], reverse('member_dashboard'))

    def test_admin_lands_on_admin_dashboard(self):
        response = self.client.post(
            reverse('login'), {'username': 'admin1', 'password': PASSWORD}, follow=True
        )
        self.assertEqual(response.redirect_chain[-1][0], reverse('admin_dashboard'))

    def test_logout_requires_post_and_ends_the_session(self):
        self.client.login(username='member1', password=PASSWORD)
        self.assertEqual(self.client.get(reverse('logout')).status_code, 405)
        self.client.post(reverse('logout'))
        response = self.client.get(reverse('member_dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)


class DashboardAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create_user('member1', 'member1@cit.edu', PASSWORD)
        cls.admin = User.objects.create_user('admin1', 'admin1@cit.edu', PASSWORD, role=User.Role.ADMIN)

    def test_logged_out_user_is_sent_to_login(self):
        url = reverse('member_dashboard')
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_member_cannot_open_admin_dashboard(self):
        self.client.login(username='member1', password=PASSWORD)
        response = self.client.get(reverse('admin_dashboard'))
        self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)

    def test_admin_cannot_open_member_dashboard(self):
        self.client.login(username='admin1', password=PASSWORD)
        response = self.client.get(reverse('member_dashboard'))
        self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)


class ProfileTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('member1', 'member1@gmail.com', PASSWORD)
        cls.other = User.objects.create_user('member2', 'member2@cit.edu', PASSWORD, first_name='Keep')

    def test_profile_requires_login(self):
        url = reverse('profile')
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_user_can_update_own_profile_only(self):
        self.client.login(username='member1', password=PASSWORD)
        response = self.client.post(reverse('profile_edit'), {
            'first_name': 'Maria', 'last_name': 'Santos',
            'email': 'member1@gmail.com', 'contact_number': '09171234567',
        })
        self.assertRedirects(response, reverse('profile'))
        self.user.refresh_from_db()
        self.other.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Maria')
        self.assertEqual(self.other.first_name, 'Keep')

    @mock.patch.dict(os.environ, CIT_ONLY)
    def test_changing_to_a_non_school_email_is_rejected(self):
        self.client.login(username='member1', password=PASSWORD)
        response = self.client.post(reverse('profile_edit'), {
            'first_name': 'Maria', 'last_name': 'Santos',
            'email': 'new@yahoo.com', 'contact_number': '',
        })
        self.assertIn('email', response.context['form'].errors)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'member1@gmail.com')