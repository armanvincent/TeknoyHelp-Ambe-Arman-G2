from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from .models import Category
from .tests import ErrandTestBase


class FeedTests(ErrandTestBase):
    def test_home_feed_shows_other_members_errands_with_accept_button(self):
        errand = self.make_errand(title='Feed errand one')
        self.login(self.taker)
        response = self.client.get(reverse('member_dashboard'))
        self.assertContains(response, 'Feed errand one')
        self.assertContains(response, reverse('errand_accept', args=[errand.pk]))

    def test_home_feed_has_no_accept_button_for_own_errands(self):
        errand = self.make_errand(title='My feed errand')
        self.login(self.owner)
        response = self.client.get(reverse('member_dashboard'))
        self.assertNotContains(response, reverse('errand_accept', args=[errand.pk]))

    def test_ajax_request_returns_only_cards_and_next_page_marker(self):
        for i in range(9):
            self.make_errand(title=f'Feed item number {i}')
        self.login(self.taker)
        ajax = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
        first = self.client.get(reverse('member_dashboard'), **ajax)
        self.assertNotContains(first, '<html')
        self.assertContains(first, 'th-feed-more')
        second = self.client.get(reverse('member_dashboard'), {'page': 2}, **ajax)
        self.assertContains(second, 'Feed item number')
        self.assertNotContains(second, 'th-feed-more')

    def test_home_feed_filters_by_category(self):
        other_category = Category.objects.create(name='Zzz test category')
        self.make_errand(title='In the first category')
        self.make_errand(title='In the other category', category=other_category)
        self.login(self.taker)
        response = self.client.get(reverse('member_dashboard'), {'category': other_category.pk})
        self.assertContains(response, 'In the other category')
        self.assertNotContains(response, 'In the first category')

    def test_explore_filters_by_location(self):
        self.make_errand(title='Library errand', location='Main Library')
        self.make_errand(title='Gym errand', location='Sports Complex')
        self.login(self.taker)
        response = self.client.get(reverse('errand_list'), {'location': 'library'})
        self.assertContains(response, 'Library errand')
        self.assertNotContains(response, 'Gym errand')

    def test_explore_filters_by_deadline(self):
        self.make_errand(title='Due very soon', deadline=timezone.now() + timedelta(hours=12))
        self.make_errand(title='Due much later', deadline=timezone.now() + timedelta(days=5))
        self.login(self.taker)
        response = self.client.get(reverse('errand_list'), {'due': 'today'})
        self.assertContains(response, 'Due very soon')
        self.assertNotContains(response, 'Due much later')