from typing import TYPE_CHECKING, Any, cast

from litestar.plugins import InitPlugin

if TYPE_CHECKING:
    from litestar.config.app import AppConfig
    from litestar.datastructures import State

    from litestar_email.backends.base import BaseEmailBackend
    from litestar_email.config import EmailConfig
    from litestar_email.service import EmailService

__all__ = ("EmailPlugin",)


class EmailPlugin(InitPlugin):
    """Litestar plugin for email functionality.

    This plugin provides email sending capabilities for Litestar applications.
    It supports multiple backend providers (SMTP, SendGrid, Resend, etc.) through
    a pluggable backend system.

    Example:
        Basic plugin configuration::

            from litestar import Litestar
            from litestar_email import (
                EmailConfig,
                EmailPlugin,
                SMTPConfig,
            )

            email_config = EmailConfig(
                backend=SMTPConfig(host="localhost", port=1025),
                from_email="noreply@example.com",
            )
            app = Litestar(plugins=[EmailPlugin(config=email_config)])

        Dependency injection in route handlers::

            from litestar import get
            from litestar.di import NamedDependency
            from litestar.params import FromPath
            from litestar_email import EmailMessage, EmailService


            @get("/welcome/{email:str}")
            async def send_welcome(
                email: FromPath[str],
                mailer: NamedDependency[EmailService],
            ) -> dict[str, str]:
                await mailer.send_message(
                    EmailMessage(
                        subject="Welcome",
                        body="Thanks for signing up.",
                        to=[email],
                    )
                )
                return {"status": "sent"}

        On Litestar 3.0+, ``TypeDependency[EmailService]`` resolves
        to the same handler-scoped instance as the named key. When
        registering multiple ``EmailPlugin`` instances, set distinct
        ``email_service_dependency_key`` and
        ``email_service_state_key`` values on each ``EmailConfig``.

        Standalone usage with context manager::

            from litestar_email import (
                EmailConfig,
                EmailMessage,
                SMTPConfig,
            )

            config = EmailConfig(
                backend=SMTPConfig(host="localhost", port=1025),
                from_email="noreply@example.com",
            )

            async with config.provide_service() as mailer:
                await mailer.send_message(
                    EmailMessage(
                        subject="Hello",
                        body="World",
                        to=["user@example.com"],
                    )
                )

        Using with event listeners::

            Event listeners execute outside the request lifecycle. Open a
            managed service from ``EmailConfig`` inside the listener.

            from litestar import Request, get
            from litestar.events import listener
            from litestar.params import FromPath
            from litestar_email import EmailMessage


            @get("/register/{email:str}")
            async def register(
                email: FromPath[str], request: Request
            ) -> dict[str, str]:
                request.app.emit("user.registered", email)
                return {"status": "queued"}


            @listener("user.registered")
            async def on_user_registered(email: str) -> None:
                async with config.provide_service() as mailer:
                    await mailer.send_message(
                        EmailMessage(
                            subject="Welcome",
                            body="Thanks for signing up.",
                            to=[email],
                        )
                    )
    """

    __slots__ = ("_config",)

    def __init__(self, config: "EmailConfig | None" = None) -> None:
        """Initialize the email plugin.

        Args:
            config: Optional email configuration. If not provided, defaults will be used.
        """
        from litestar_email.config import EmailConfig

        self._config = config or EmailConfig()

    @property
    def config(self) -> "EmailConfig":
        """Plugin configuration."""
        return self._config

    def get_service(self, state: "State | None" = None) -> "EmailService":
        """Return an EmailService for this plugin.

        Args:
            state: Optional application state to fetch a cached service instance or config.

        Returns:
            An EmailService instance.
        """
        return self._config.get_service(state)

    def get_backend(self, fail_silently: bool | None = None) -> "BaseEmailBackend":
        """Return a backend instance configured for this plugin.

        Args:
            fail_silently: Optional override for fail_silently behavior.

        Returns:
            A configured backend instance.
        """
        return self._config.get_backend(fail_silently=fail_silently)

    def on_app_init(self, app_config: "AppConfig") -> "AppConfig":
        """Handle application initialization.

        Registers the named ``EmailService`` dependency (plus a delegating typed
        provider on Litestar 3), signature namespace entries, and app state
        without overwriting entries supplied by the caller or earlier plugins.

        Args:
            app_config: The Litestar application configuration.

        Returns:
            The updated application configuration.
        """
        from litestar_email._compat import build_typed_service_provider, resolve_dependency_scope
        from litestar_email.service import EmailService

        scope = resolve_dependency_scope(app_config)
        dependencies = cast("dict[Any, Any]", app_config.dependencies)
        for key, provider in self._config.build_dependencies(scope=scope).items():
            dependencies.setdefault(key, provider)
        typed_provider = build_typed_service_provider(
            named_key=self._config.email_service_dependency_key, target_type=EmailService, scope=scope
        )
        if typed_provider is not None:
            dependencies.setdefault(EmailService, typed_provider)
        for name, symbol in self._config.signature_namespace.items():
            app_config.signature_namespace.setdefault(name, symbol)
        if self._config.email_service_state_key not in app_config.state:
            app_config.state[self._config.email_service_state_key] = self._config
        return app_config
