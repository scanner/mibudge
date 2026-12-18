"""
Ending a user's sessions.

A session is a JWT refresh token; blacklisting it stops it minting new
access tokens, and access tokens already issued run out within
`SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"]`.  API keys are separate
credentials, revoked explicitly (`credentials.api_keys`).  Callers:

- password change: `end_all_sessions`, then a fresh refresh cookie for
  the request that changed it (`users.api.v1.views`);
- completed password reset: `end_all_sessions`, and the reset
  notification lists `api_key_summaries` for the owner to review
  (`users.signals`);
- email-change revocation: `end_all_sessions` always; once the change
  was confirmed `revoke_all_api_keys` too, otherwise the alert lists
  `api_key_summaries` (`users.email_change`);
- the revoke-all endpoint: `revoke_all_api_keys`
  (`credentials.api.v1.views`).
"""

# system imports
#
import logging
from typing import TYPE_CHECKING

# 3rd party imports
#
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)

if TYPE_CHECKING:
    from users.models import User

logger = logging.getLogger("users.sessions")


########################################################################
########################################################################
#
def end_all_sessions(user: "User") -> int:
    """
    Blacklist every outstanding refresh token for `user`.

    Args:
        user: The user whose sessions end.

    Returns:
        How many refresh tokens were newly blacklisted.
    """
    tokens = OutstandingToken.objects.filter(user=user).exclude(
        blacklistedtoken__isnull=False
    )
    ended = 0
    for token in tokens:
        _, created = BlacklistedToken.objects.get_or_create(token=token)
        ended += created
    logger.info("Ended %d session(s) for user %s", ended, user.pk)
    return ended
