"""Tests for users Celery tasks."""

# system imports
#
from collections.abc import Callable
from datetime import timedelta
from typing import cast

# 3rd party imports
#
import pytest
import pytest_check as check
from celery.result import EagerResult
from django.conf import LazySettings
from django.utils import timezone
from freezegun import freeze_time
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

# app imports
#
from users.models import User
from users.tasks import flush_expired_tokens, get_users_count

pytestmark = pytest.mark.django_db


########################################################################
########################################################################
#
class TestGetUsersCountTask:
    """Tests for the get_users_count Celery task."""

    def test_returns_correct_count(
        self, user_factory: Callable[..., User], settings: LazySettings
    ) -> None:
        """
        GIVEN: three users created via the factory
        WHEN:  the get_users_count task is executed eagerly
        THEN:  the task returns an EagerResult whose value matches the
               database count of User objects
        """
        for _ in range(3):
            user_factory()
        settings.CELERY_TASK_ALWAYS_EAGER = True

        task_result = get_users_count.delay()

        check.is_instance(task_result, EagerResult, "ran eagerly")
        check.equal(task_result.result, User.objects.count(), "counts users")


########################################################################
########################################################################
#
class TestFlushExpiredTokens:
    """Tests for the flush_expired_tokens Celery task."""

    ####################################################################
    #
    def test_removes_only_expired_tokens(
        self, user: User, settings: LazySettings
    ) -> None:
        """
        GIVEN: one refresh token issued long enough ago to have expired,
               and one issued now
        WHEN:  flush_expired_tokens() runs
        THEN:  only the current token is left
        """
        lifetime = cast(
            timedelta, settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"]
        )
        with freeze_time(timezone.now() - lifetime - timedelta(days=1)):
            RefreshToken.for_user(user)
        current = RefreshToken.for_user(user)

        flush_expired_tokens()

        assert list(OutstandingToken.objects.values_list("jti", flat=True)) == [
            current["jti"]
        ]
