"""Optional ``litestar-queues`` background email task extension.

Install with ``pip install litestar-email[queues]``.
"""

from litestar_email.extensions.queues.tasks import (
    DEFAULT_EMAIL_QUEUE,
    DEFAULT_EMAIL_RETRIES,
    DEFAULT_EMAIL_TASK_NAME,
    create_send_email_task,
    enqueue_email,
)

__all__ = (
    "DEFAULT_EMAIL_QUEUE",
    "DEFAULT_EMAIL_RETRIES",
    "DEFAULT_EMAIL_TASK_NAME",
    "create_send_email_task",
    "enqueue_email",
)
