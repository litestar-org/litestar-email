"""Adapter dispatching ``litestar_security.accounts.NotificationCommand`` via email."""

import asyncio
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from litestar_email.typing import ensure_litestar_security

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

    from litestar_email.message import EmailMultiAlternatives
    from litestar_email.service import EmailService
    from litestar_email.templates import TemplateRenderer
    from litestar_email.typing import NotificationCommand

__all__ = ("SecurityEmailDispatcher",)

_DEFAULT_SUBJECTS: dict[str, str] = {
    "local.verify": "Verify your email address",
    "local.recovery": "Reset your password",
}


class SecurityEmailDispatcher:
    """Render and deliver ``litestar-security`` ``NotificationCommand`` objects.

    Supports either direct delivery through an :class:`EmailService` or deferred
    dispatch through an async ``enqueue`` callback (for example, wrapping
    :func:`~litestar_email.extensions.queues.enqueue_email`).
    """

    __slots__ = (
        "_default_subject",
        "_enqueue",
        "_from_email",
        "_mailer",
        "_renderer",
        "_reply_to",
        "_subjects",
        "_url_builders",
    )

    def __init__(
        self,
        renderer: "TemplateRenderer",
        *,
        mailer: "EmailService | None" = None,
        enqueue: "Callable[[EmailMultiAlternatives], Awaitable[Any]] | None" = None,
        subjects: "Mapping[str, str] | None" = None,
        url_builders: "Mapping[str, Callable[[NotificationCommand], str]] | None" = None,
        default_subject: str = "Security notification",
        from_email: str | None = None,
        reply_to: str | list[str] | None = None,
    ) -> None:
        """Initialize the security email dispatcher.

        Args:
            renderer: Template renderer resolving notification templates.
            mailer: Optional default :class:`EmailService` for direct sending.
            enqueue: Optional async callback receiving rendered messages for
                background queue dispatch. Takes precedence over ``mailer`` when set.
            subjects: Optional mapping from ``NotificationCommand.template`` to
                email subject lines.
            url_builders: Optional mapping from template name to callables that
                produce the action URL for ``ACTION_URL`` / template URL keys.
            default_subject: Fallback subject when a template has no entry in ``subjects``.
            from_email: Optional sender email override.
            reply_to: Optional reply-to address or list of addresses.
        """
        ensure_litestar_security()
        self._renderer = renderer
        self._mailer = mailer
        self._enqueue = enqueue
        self._subjects = {**_DEFAULT_SUBJECTS, **(dict(subjects) if subjects else {})}
        self._url_builders = dict(url_builders) if url_builders else {}
        self._default_subject = default_subject
        self._from_email = from_email
        self._reply_to = reply_to

    def build_message(
        self, notification: "NotificationCommand", *, extra_context: "Mapping[str, Any] | None" = None
    ) -> "EmailMultiAlternatives":
        """Render ``notification`` into an :class:`EmailMultiAlternatives` without sending."""
        expires_minutes = self._minutes_until(notification.expires_at)
        expires_hours = max(1, (expires_minutes + 59) // 60)
        url_builder = self._url_builders.get(notification.template)
        action_url = url_builder(notification) if url_builder is not None else (notification.return_url or "")

        context: dict[str, Any] = {
            "ACTION_URL": action_url,
            "DESTINATION": notification.destination,
            "EXPIRES_AT": notification.expires_at.isoformat(),
            "EXPIRES_HOURS": expires_hours,
            "EXPIRES_MINUTES": expires_minutes,
            "RETURN_URL": notification.return_url or "",
            "TOKEN": notification.token,
            "VERIFICATION_URL": action_url,
            "RESET_URL": action_url,
        }
        if extra_context:
            context.update(extra_context)

        subject = self._subjects.get(notification.template, self._default_subject)
        return self._renderer.render_message(
            notification.template,
            to=notification.destination,
            subject=subject,
            context=context,
            from_email=self._from_email,
            reply_to=self._reply_to,
        )

    async def dispatch(
        self,
        notification: "NotificationCommand",
        *,
        mailer: "EmailService | None" = None,
        extra_context: "Mapping[str, Any] | None" = None,
    ) -> Any:
        """Render and dispatch ``notification`` via ``enqueue`` or ``mailer``.

        Raises:
            RuntimeError: If neither ``enqueue`` nor a ``mailer`` instance was supplied.
        """
        if not self._renderer.is_cached(notification.template):
            await asyncio.to_thread(self._renderer.preload, notification.template)
        message = self.build_message(notification, extra_context=extra_context)
        if self._enqueue is not None:
            return await self._enqueue(message)
        active_mailer = mailer or self._mailer
        if active_mailer is None:
            msg = "SecurityEmailDispatcher requires either an enqueue callback or an EmailService"
            raise RuntimeError(msg)
        return await active_mailer.send_message(message)

    @staticmethod
    def _minutes_until(expires_at: datetime) -> int:
        """Return whole positive minutes remaining until ``expires_at``."""
        target = expires_at if expires_at.tzinfo is not None else expires_at.replace(tzinfo=UTC)
        remaining = int((target - datetime.now(UTC)).total_seconds() // 60)
        return max(1, remaining)
