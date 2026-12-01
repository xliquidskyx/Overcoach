import pytest
from django.urls import reverse
from pytest_django.asserts import assertRedirects, assertContains
from training.models import WorkoutSession

pytestmark = pytest.mark.django_db
TODAY_URL = reverse("training:today")
ONBOARDING_URL = reverse("training:onboarding")
LOGIN_URL = reverse("accounts:login")


@pytest.fixture
def url():
    return reverse("training:start_session")


def unfinished(user):
    return WorkoutSession.objects.filter(user=user, finished_at__isnull=True)


def test_post_starts_session_and_redirects_to_today(client, logged_in_cycle, url):
    response = client.post(url)

    assertRedirects(response, TODAY_URL, fetch_redirect_response=False)
    assert unfinished(logged_in_cycle["user"]).count() == 1
    session = unfinished(logged_in_cycle["user"]).get()
    assert session.planned_day == logged_in_cycle["day1"]


def test_second_post_returns_same_session(client, logged_in_cycle, url):
    user = logged_in_cycle["user"]
    client.post(url)
    first_pk = unfinished(user).get().pk

    response = client.post(url)

    assertRedirects(response, TODAY_URL, fetch_redirect_response=False)
    assert unfinished(user).count() == 1
    assert unfinished(user).get().pk == first_pk


def test_get_not_allowed(client, logged_in_cycle, url):
    response = client.get(url)

    assert response.status_code == 405
    assert response["Allow"] == "POST"
    assert unfinished(logged_in_cycle["user"]).count() == 0


def test_anonymous_post_redirects_to_login(client, url):
    response = client.post(url)

    assertRedirects(response, f"{LOGIN_URL}?next={url}", fetch_redirect_response=False)
    assert WorkoutSession.objects.count() == 0


def test_anonymous_get_redirects_to_login_not_405(client, url):
    response = client.get(url)

    assertRedirects(response, f"{LOGIN_URL}?next={url}", fetch_redirect_response=False)
    assert WorkoutSession.objects.count() == 0


def test_post_without_active_block_starts_off_plan_session(
    client, make_user, make_profile, url
):
    user = make_user()
    make_profile(user=user)
    client.force_login(user)

    response = client.post(url)

    assertRedirects(response, TODAY_URL, fetch_redirect_response=False)
    assert unfinished(user).count() == 1
    session = unfinished(user).get()
    assert session.planned_day is None


def test_after_start_today_shows_session_in_progress(client, logged_in_cycle, url):
    response = client.post(url, follow=True)

    assert response.redirect_chain == [(TODAY_URL, 302)]
    assertContains(response, "In progress")
    session = unfinished(logged_in_cycle["user"]).get()
    assert response.context["session"] == session
    assert response.context["day"] is None


def test_user_without_profile_redirected_to_onboarding(client, make_user, url):
    user = make_user()
    client.force_login(user)

    response = client.post(url)

    assertRedirects(response, ONBOARDING_URL, fetch_redirect_response=False)
    assert WorkoutSession.objects.count() == 0