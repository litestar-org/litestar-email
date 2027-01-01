"""Task factory and enqueue helpers for ``litestar-queues``."""

from typing import TYPE_CHECKING, Any

from litestar_email.exceptions import EmailAuthenticationError
from litestar_email.message import EmailMessage, EmailMultiAlternatives
from litestar_email.typing import (
    QueueNonRetryableError,
    QueueRetryBackoff,
    ensure_litestar_queues,
    get_current_task_context,
    queue_task,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from litestar_email.config import EmailConfig

__all__ = (
    "DEFAULT_EMAIL_QUEUE",
    "DEFAULT_EMAIL_RETRIES",
    "DEFAULT_EMAIL_TASK_NAME",
    "create_send_email_task",
    "enqueue_email",
)

DEFAULT_EMAIL_TASK_NAME = "email.send"
DEFAULT_EMAIL_QUEUE = "emails"
DEFAULT_EMAIL_RETRIES = 3


def create_send_email_task(
    config: "EmailConfig",
    *,
    name: str = DEFAULT_EMAIL_TASK_NAME,
    queue: str = DEFAULT_EMAIL_QUEUE,
    retries: int = DEFAULT_EMAIL_RETRIES,
    retry_backoff: Any | None = None,
    unique_by: str | None = None,
) -> Any:
    """Build a ``litestar-queues`` ``@task`` that delivers serialized email payloads.

    Authentication errors (:class:`EmailAuthenticationError`) are converted to
    ``NonRetryableError`` so invalid credentials stop retrying immediately while
    transient connection and rate-limit errors follow the configured backoff.

    Args:
        config: Email configuration used inside the worker.
        name: Registered task name.
        queue: Target queue name.
        retries: Maximum retry attempts on transient errors.
        retry_backoff: Optional ``RetryBackoff`` instance. Defaults to
            exponential backoff starting at 2s (2x multiplier, 120s max).
        unique_by: Optional deduplication mode forwarded to ``@task``.

    Returns:
        Decorated ``litestar_queues.Task`` callable.
    """
    ensure_litestar_queues()
    resolved_backoff = (
        retry_backoff
        if retry_backoff is not None
        else QueueRetryBackoff(initial_delay=2.0, multiplier=2.0, max_delay=120.0)
    )
    task_kwargs: dict[str, Any] = {
        "queue": queue,
        "retries": retries,
        "retry_backoff": resolved_backoff,
        "non_retryable": (EmailAuthenticationError,),
    }
    if unique_by is not None:
        task_kwargs["unique_by"] = unique_by

    @queue_task(name, **task_kwargs)
    async def send_email_task(payload: "Mapping[str, Any]") -> int:
        """Deserialize ``payload`` and deliver the email via ``config``."""
        message = (
            EmailMultiAlternatives.from_dict(payload) if "html_body" in payload else EmailMessage.from_dict(payload)
        )
        context = get_current_task_context()
        if context is not None:
            await context.log(f"Sending email: {message.subject}")
        try:
            async with config.provide_service() as mailer:
                return await mailer.send_message(message)
        except EmailAuthenticationError as exc:
            raise QueueNonRetryableError(str(exc)) from exc

    return send_email_task


async def enqueue_email(
    email_task: Any, message: EmailMessage, *, key: str | None = None, **enqueue_kwargs: Any
) -> Any:
    """Serialize ``message`` and enqueue it onto ``email_task``.

    Args:
        email_task: Task created by :func:`create_send_email_task`.
        message: Email message to enqueue.
        key: Optional idempotency / deduplication key applied via ``task.using(key=...)``.
        **enqueue_kwargs: Additional keyword arguments forwarded to ``enqueue()``.

    Returns:
        Queued task handle returned by ``litestar-queues``.
    """
    ensure_litestar_queues()
    payload = message.to_dict()
    target = email_task.using(key=key) if key is not None else email_task
    return await target.enqueue(payload=payload, **enqueue_kwargs)
