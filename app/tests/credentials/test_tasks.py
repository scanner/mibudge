"""Tests for credentials Celery tasks."""

# system imports
#
from datetime import timedelta

# 3rd party imports
#
import pytest
import pytest_check as check

# app imports
#
from credentials.models import APIKey
from credentials.notification_kinds import API_KEY_EXPIRING
from credentials.tasks import notify_expiring_api_keys
from django.conf import LazySettings
from django.utils import timezone
from freezegun import freeze_time

from notifications.models import Notification
from users.models import User

pytestmark = pytest.mark.django_db


########################################################################
########################################################################
#
class TestNotifyExpiringApiKeys:
    """Tests for the notify_expiring_api_keys periodic task."""

    ################################################################
    #
    @pytest.mark.parametrize(
        "scenario,expires_in_days,revoked,already_notified,expect_notice",
        [
            ("inside the notice window", 7, False, False, True),
            ("last day of the window", 13, False, False, True),
            ("outside the window", 30, False, False, False),
            ("never expires", None, False, False, False),
            ("already expired", -1, False, False, False),
            ("revoked", 7, True, False, False),
            ("already notified", 7, False, True, False),
        ],
    )
    # Frozen so the task computes days_left from the same 'now' the
    # expiry was derived from; otherwise the sub-second lag makes
    # (expires_at - now).days come out one day short.
    @freeze_time("2026-07-09 12:00:00")
    def test_notifies_only_active_keys_inside_window(
        self,
        user: User,
        scenario: str,
        expires_in_days: int | None,
        revoked: bool,
        already_notified: bool,
        expect_notice: bool,
    ) -> None:
        """
        GIVEN: an API key in a particular expiry/revocation/notified state
        WHEN:  notify_expiring_api_keys() runs
        THEN:  only active, not-yet-notified keys expiring inside the
               notice window produce a notification, and the send is
               recorded in expiry_notified_at
        """
        now = timezone.now()
        expires_at = (
            None
            if expires_in_days is None
            else now + timedelta(days=expires_in_days)
        )
        api_key, _ = APIKey.make(user, "importer", expires_at=expires_at)
        if revoked:
            api_key.revoke()
        if already_notified:
            api_key.expiry_notified_at = now - timedelta(days=1)
            api_key.save(update_fields=["expiry_notified_at"])

        notify_expiring_api_keys()

        notices = Notification.objects.filter(kind=API_KEY_EXPIRING)
        assert notices.exists() == expect_notice, scenario
        if expect_notice:
            api_key.refresh_from_db()
            notice = notices.get()
            check.is_not_none(api_key.expiry_notified_at, "send recorded")
            check.equal(notice.user, user, "owner notified")
            check.equal(notice.context["key_name"], "importer", "key name")
            check.equal(notice.context["key_prefix"], api_key.prefix, "prefix")
            check.equal(
                notice.context["days_left"], expires_in_days, "days left"
            )
            check.is_true(notice.context["expires_at"], "expiry date")

    ################################################################
    #
    def test_each_key_is_warned_exactly_once(self, user: User) -> None:
        """
        GIVEN: a key inside the notice window that was already processed
               by one task run
        WHEN:  notify_expiring_api_keys() runs again
        THEN:  no second notification is created for that key
        """
        APIKey.make(
            user, "importer", expires_at=timezone.now() + timedelta(days=7)
        )

        notify_expiring_api_keys()
        notify_expiring_api_keys()

        assert Notification.objects.filter(kind=API_KEY_EXPIRING).count() == 1

    ################################################################
    #
    def test_notice_window_is_configurable(
        self, user: User, settings: LazySettings
    ) -> None:
        """
        GIVEN: API_KEY_EXPIRY_NOTICE_DAYS lowered to 3
        WHEN:  notify_expiring_api_keys() runs against a key expiring in 7 days
        THEN:  no notification is sent (7 days is outside the 3-day window)
        """
        settings.API_KEY_EXPIRY_NOTICE_DAYS = 3
        APIKey.make(
            user, "importer", expires_at=timezone.now() + timedelta(days=7)
        )

        notify_expiring_api_keys()

        assert not Notification.objects.filter(kind=API_KEY_EXPIRING).exists()
