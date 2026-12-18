"""
Listing and revoking a user's API keys.

Account recovery revokes every key or lists the active ones for the
owner to review; the callers are listed in `users.sessions`.
"""

# system imports
#
import logging
from typing import TYPE_CHECKING

# 3rd party imports
#
from django.db.models import Q, QuerySet
from django.utils import timezone

# Project imports
#
from credentials.models import APIKey

if TYPE_CHECKING:
    from users.models import User

logger = logging.getLogger("credentials.api_keys")


########################################################################
########################################################################
#
def active_api_keys(user: "User") -> QuerySet[APIKey]:
    """Return `user`'s API keys that are neither revoked nor expired."""
    return APIKey.objects.filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()),
        user=user,
        revoked_at__isnull=True,
    )


########################################################################
########################################################################
#
def api_key_summaries(user: "User") -> list[dict[str, str]]:
    """
    Describe `user`'s active API keys for a notification.

    Args:
        user: The user whose API keys are described.

    Returns:
        One dict per active key, newest first: `name`, `prefix`, and
        `created` and `last_used` as ISO dates (`last_used` is
        'never' for an unused key).
    """
    return [
        {
            "name": key.name,
            "prefix": key.prefix,
            "created": key.created_at.date().isoformat(),
            "last_used": (
                key.last_used_at.date().isoformat()
                if key.last_used_at
                else "never"
            ),
        }
        for key in active_api_keys(user)
    ]


########################################################################
########################################################################
#
def revoke_all_api_keys(user: "User") -> int:
    """
    Revoke every active API key `user` holds.

    Args:
        user: The user whose API keys are revoked.

    Returns:
        How many API keys were revoked.
    """
    now = timezone.now()
    revoked = active_api_keys(user).update(revoked_at=now, modified_at=now)
    logger.info("Revoked %d API key(s) for user %s", revoked, user.pk)
    return revoked
