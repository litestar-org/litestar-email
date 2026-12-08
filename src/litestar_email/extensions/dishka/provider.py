"""Dishka provider for ``EmailConfig``, ``EmailService``, and ``TemplateRenderer``."""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack
from typing import TYPE_CHECKING

from litestar_email.config import EmailConfig
from litestar_email.service import EmailService
from litestar_email.templates import TemplateRenderer
from litestar_email.typing import DishkaProvider, DishkaScope, ensure_dishka

if TYPE_CHECKING:
    from dishka import Provider as BaseProvider
else:
    BaseProvider = DishkaProvider

__all__ = ("EmailProvider",)


class EmailProvider(BaseProvider):
    """Dishka provider wiring app-scoped config and request-scoped ``EmailService``.

    Registers :class:`~litestar_email.config.EmailConfig` at ``Scope.APP``,
    :class:`~litestar_email.service.EmailService` at ``Scope.REQUEST`` using an
    async generator with lazy backend opening, and optionally
    :class:`~litestar_email.templates.TemplateRenderer` at ``Scope.APP``.
    """

    def __init__(self, config: EmailConfig, *, renderer: TemplateRenderer | None = None) -> None:
        """Initialize the Dishka email provider.

        Args:
            config: Application email configuration.
            renderer: Optional shared HTML template renderer.
        """
        ensure_dishka()
        super().__init__(scope=DishkaScope.APP)
        self._config = config
        self._renderer = renderer
        self.provide(self._provide_config, scope=DishkaScope.APP, provides=EmailConfig)
        self.provide(self._provide_service, scope=DishkaScope.REQUEST, provides=EmailService)
        if renderer is not None:
            self.provide(self._provide_renderer, scope=DishkaScope.APP, provides=TemplateRenderer)

    def _provide_config(self) -> EmailConfig:
        """Return the configured :class:`EmailConfig`."""
        return self._config

    def _provide_renderer(self) -> TemplateRenderer:
        """Return the configured :class:`TemplateRenderer`."""
        if self._renderer is None:
            msg = "TemplateRenderer was not configured on EmailProvider"
            raise RuntimeError(msg)
        return self._renderer

    async def _provide_service(self, config: EmailConfig) -> AsyncIterator[EmailService]:
        """Yield a managed request-scoped :class:`EmailService`."""
        stack = AsyncExitStack()
        mailer = await stack.enter_async_context(config.provide_service())
        try:
            yield mailer
        finally:
            await stack.aclose()
