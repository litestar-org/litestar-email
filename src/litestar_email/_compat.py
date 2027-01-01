"""Feature-checked Litestar 2 and 3 dependency injection helpers."""

import inspect
from typing import TYPE_CHECKING, Annotated, Any

import litestar.di as _litestar_di

if TYPE_CHECKING:
    from collections.abc import Callable

    from litestar.config.app import AppConfig

__all__ = ("HAS_V3_DI", "build_service_provider", "build_typed_service_provider", "resolve_dependency_scope")

HAS_V3_DI: bool = hasattr(_litestar_di, "Provider")


def resolve_dependency_scope(app_config: "AppConfig") -> str:
    """Return the handler-lifetime DI scope configured on ``app_config``.

    Returns ``"handler"`` when ``dependency_scopes`` is unset or includes it,
    otherwise the innermost configured scope entry.

    Args:
        app_config: The Litestar application configuration.

    Returns:
        Scope name for the ``EmailService`` dependency provider.
    """
    configured_scopes = getattr(app_config, "dependency_scopes", None)
    if not configured_scopes or "handler" in configured_scopes:
        return "handler"
    return str(configured_scopes[-1])


def build_service_provider(factory: "Callable[..., Any]", *, key: str, scope: str = "handler") -> Any:
    """Wrap an async-generator service factory as ``Provider`` (v3) or ``Provide`` (v2).

    Omits ``sync_to_thread`` because Litestar 3 rejects it on generator and
    async callables.

    Args:
        factory: Async generator callable yielding the service instance.
        key: Named dependency key to register under.
        scope: Lifetime scope name used when ``litestar.di.Provider`` is available.

    Returns:
        A ``Provider`` instance on Litestar 3 or a ``Provide`` instance on Litestar 2.
    """
    provider_cls: Any = getattr(_litestar_di, "Provider", None)
    if provider_cls is None:
        return _litestar_di.Provide(factory)
    return provider_cls(factory, key=key, kind="named", scope=scope)


def build_typed_service_provider(*, named_key: str, target_type: type[Any], scope: str = "handler") -> Any | None:
    """Return a Litestar 3 typed ``Provider`` delegating to ``named_key``, or ``None`` on v2.

    Delegating through the named key ensures co-injecting ``NamedDependency`` and
    ``TypeDependency`` shares one service instance and lets named overrides
    propagate to typed consumers.

    Args:
        named_key: Named dependency key that supplies the service.
        target_type: Service class registered as the typed dependency key.
        scope: Lifetime scope name matching the named provider.

    Returns:
        A typed ``Provider`` on Litestar 3, or ``None`` when unavailable on Litestar 2.
    """
    provider_cls: Any = getattr(_litestar_di, "Provider", None)
    dependency_cls: Any = getattr(_litestar_di, "Dependency", None)
    if provider_cls is None or dependency_cls is None or not hasattr(_litestar_di, "TypeDependency"):
        return None

    target_any: Any = target_type
    value_annotation = Annotated[target_any, dependency_cls(key=named_key, kind="named")]

    def _provide_by_type(value: Any) -> Any:
        return value

    setattr(
        _provide_by_type,
        "__signature__",
        inspect.Signature(
            parameters=[
                inspect.Parameter("value", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=value_annotation)
            ],
            return_annotation=target_type,
        ),
    )
    _provide_by_type.__annotations__ = {"value": value_annotation, "return": target_type}
    return provider_cls(_provide_by_type, key=target_type, kind="type", scope=scope, sync_to_thread=False)
