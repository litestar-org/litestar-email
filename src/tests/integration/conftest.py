"""Pytest configuration for container-backed email integration tests."""

from importlib.util import find_spec

import pytest

if find_spec("pytest_databases") is None:
    collect_ignore_glob = ["test_*.py"]


def pytest_configure(config: pytest.Config) -> None:
    """Register Mailpit and MailDotNull plugins when ``pytest-databases`` is installed."""
    if find_spec("pytest_databases") is None:
        return
    from pytest_databases import register_plugins

    register_plugins(config, "mailpit", "maildotnull")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Apply the ``integration`` marker to every test collected under this package."""
    for item in items:
        if "integration" in item.path.parts:
            item.add_marker(pytest.mark.integration)
