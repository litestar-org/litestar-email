"""Package metadata for litestar-email."""

from importlib import metadata

__all__ = ("__project__", "__version__")

__project__: str = "litestar-email"
try:
    __version__: str = metadata.version(__project__)
except metadata.PackageNotFoundError:
    __version__ = "0.0.0"
