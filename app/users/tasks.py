#!/usr/bin/env python
#
"""Celery tasks for the users app."""

# 3rd party imports
from django.contrib.auth import get_user_model
from django.core.management import call_command

# Project imports
from config import celery_app

User = get_user_model()


########################################################################
########################################################################
#
@celery_app.task()
def get_users_count():
    """A pointless Celery task to demonstrate usage."""
    return User.objects.count()


########################################################################
########################################################################
#
@celery_app.task(ignore_result=True)
def flush_expired_tokens() -> None:
    """Delete expired JWT refresh tokens and their blacklist entries.

    Every refresh adds a blacklisted token row (refresh tokens rotate),
    so the tables grow until expired rows are flushed.
    """
    call_command("flushexpiredtokens")
