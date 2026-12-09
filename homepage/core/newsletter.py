"""Site rules around django-cast's newsletter (docs/newsletter.rst).

* Newsletter mail only leaves with a sender that an editor set explicitly in the
  Newsletter settings. A blank sender would fall back to ``DEFAULT_FROM_EMAIL``;
  :class:`ConfiguredSenderEmailBackend` refuses such mail instead.
* Confirmation and unsubscribe URLs carry the subscriber's secret key.
  :func:`scrub_newsletter_tokens` removes it from Sentry events.
"""

import re
from email.utils import parseaddr
from typing import Any

from django.core import mail
from django.core.mail.backends.base import BaseEmailBackend

NEWSLETTER_TOKEN = re.compile(r"(/newsletter/(?:confirm|unsubscribe)/)[^/?#\s\"'<>]+")
FILTERED = "[Filtered]"


class NewsletterSenderNotConfigured(Exception):
    """The sender of a newsletter mail is not one an editor configured."""


def _address(value: str) -> str:
    return parseaddr(value or "")[1].strip().lower()


def configured_sender_addresses() -> set[str]:
    from cast.models import NewsletterSettings

    senders = NewsletterSettings.objects.exclude(from_email="").values_list("from_email", flat=True)
    return {address for address in map(_address, senders) if address}


class ConfiguredSenderEmailBackend(BaseEmailBackend):
    """Pass newsletter mail to the project's email backend only with a configured sender.

    Set as ``CAST_NEWSLETTER_MAILER``. A refused mail raises, so django-cast records
    it as failed (``NewsletterSenderNotConfigured``) instead of sending it.
    """

    def __init__(self, fail_silently: bool = False, **kwargs: Any) -> None:
        # The wrapped backend handles fail_silently; Django 6.1 deprecates it on BaseEmailBackend.
        super().__init__()
        self.connection = mail.get_connection(fail_silently=fail_silently, **kwargs)

    def open(self):
        return self.connection.open()

    def close(self):
        return self.connection.close()

    def send_messages(self, email_messages):
        if not email_messages:
            return 0
        allowed = configured_sender_addresses()
        for message in email_messages:
            if _address(message.from_email) not in allowed:
                raise NewsletterSenderNotConfigured("Set a sender in the Newsletter settings before sending.")
        return self.connection.send_messages(email_messages)


def _scrub(value: Any) -> Any:
    if isinstance(value, str):
        return NEWSLETTER_TOKEN.sub(rf"\g<1>{FILTERED}", value)
    if isinstance(value, dict):
        return {key: _scrub(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_scrub(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_scrub(item) for item in value)
    return value


def scrub_newsletter_tokens(event: dict[str, Any], hint: dict[str, Any] | None = None) -> dict[str, Any]:
    """Sentry ``before_send`` / ``before_send_transaction``: drop newsletter keys from every string."""
    return _scrub(event)
