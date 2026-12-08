"""Mailpit container manager for email testing.

This module provides utilities for managing a Mailpit container for
integration testing of email functionality. Mailpit is a modern
fake SMTP server with a web UI and REST API.

Mailpit GitHub: https://github.com/axllent/mailpit
"""

import json
import shutil
import socket
import subprocess
import time
import urllib.request
from enum import StrEnum
from typing import Self, cast

__all__ = ("MailpitContainer", "NoRuntimeAvailableError", "RuntimeType")

DEFAULT_CONTAINER_NAME = "mailpit"
DEFAULT_SMTP_PORT = 1025
DEFAULT_WEB_PORT = 8025
DEFAULT_IMAGE = "axllent/mailpit"
_HTTP_OK = 200


class RuntimeType(StrEnum):
    """Container runtime types."""

    DOCKER = "docker"
    PODMAN = "podman"
    NONE = "none"


class NoRuntimeAvailableError(Exception):
    """Raised when no container runtime is detected."""


class MailpitContainer:
    """Manager for Mailpit container lifecycle.

    Handles starting, stopping, and interacting with a Mailpit container for
    email testing. Automatically detects Docker or Podman.

    Attributes:
        container_name: Name of the container (default: ``"mailpit"``).
        smtp_port: Host port for SMTP server (default: ``1025``).
        web_port: Host port for web UI and API (default: ``8025``).
        image: Docker image to use (default: ``"axllent/mailpit"``).
    """

    __slots__ = ("_runtime", "_runtime_type", "container_name", "image", "smtp_port", "web_port")

    def __init__(
        self,
        container_name: str = DEFAULT_CONTAINER_NAME,
        smtp_port: int = DEFAULT_SMTP_PORT,
        web_port: int = DEFAULT_WEB_PORT,
        image: str = DEFAULT_IMAGE,
    ) -> None:
        """Initialize Mailpit container manager.

        Args:
            container_name: Name for the container.
            smtp_port: Host port to map to SMTP (container port 1025).
            web_port: Host port to map to web UI (container port 8025).
            image: Container image to use.
        """
        self.container_name = container_name
        self.smtp_port = smtp_port
        self.web_port = web_port
        self.image = image
        self._runtime_type = self._detect_runtime()
        self._runtime: str | None = self._runtime_type.value if self._runtime_type != RuntimeType.NONE else None

    @property
    def is_available(self) -> bool:
        """Return ``True`` if Docker or Podman is available."""
        return self._runtime_type != RuntimeType.NONE

    @property
    def smtp_host(self) -> str:
        """Return the SMTP host address (``"localhost"``)."""
        return "localhost"

    @property
    def web_url(self) -> str:
        """Return the URL for the Mailpit web interface."""
        return f"http://localhost:{self.web_port}"

    @property
    def api_url(self) -> str:
        """Return the URL for the Mailpit REST API."""
        return f"http://localhost:{self.web_port}/api"

    def is_running(self) -> bool:
        """Return ``True`` if the Mailpit container is running."""
        if not self.is_available:
            return False

        try:
            _, stdout, _ = self._run_command(
                ["ps", "--filter", f"name=^{self.container_name}$", "--format", "{{.Names}}"], check=False
            )
            return self.container_name in stdout.strip()
        except (subprocess.CalledProcessError, NoRuntimeAvailableError):
            return False

    def exists(self) -> bool:
        """Return ``True`` if the container exists (running or stopped)."""
        if not self.is_available:
            return False

        try:
            _, stdout, _ = self._run_command(
                ["ps", "-a", "--filter", f"name=^{self.container_name}$", "--format", "{{.Names}}"], check=False
            )
            return self.container_name in stdout.strip()
        except (subprocess.CalledProcessError, NoRuntimeAvailableError):
            return False

    def start(self, wait: bool = True, timeout: int = 30) -> bool:
        """Start the Mailpit container, replacing any existing stopped instance.

        Args:
            wait: Whether to wait for the container to accept SMTP connections.
            timeout: Maximum seconds to wait for readiness.

        Returns:
            ``True`` if the container was started successfully.

        Raises:
            NoRuntimeAvailableError: If no runtime is available.
        """
        if self.is_running():
            return True

        if self.exists():
            self._run_command(["rm", "-f", self.container_name], check=False)

        self._run_command([
            "run",
            "-d",
            "--name",
            self.container_name,
            "-p",
            f"{self.smtp_port}:1025",
            "-p",
            f"{self.web_port}:8025",
            self.image,
        ])

        if wait:
            return self._wait_for_ready(timeout)
        return True

    def stop(self, remove: bool = True) -> None:
        """Stop and optionally remove the Mailpit container.

        Args:
            remove: Whether to remove the container after stopping.
        """
        if not self.is_available:
            return

        try:
            self._run_command(["stop", self.container_name], check=False, timeout=10)
            if remove:
                self._run_command(["rm", self.container_name], check=False)
        except (subprocess.TimeoutExpired, NoRuntimeAvailableError):
            pass

    def clear_messages(self) -> bool:
        """Delete all messages from Mailpit via the REST API."""
        try:
            req = urllib.request.Request(f"{self.api_url}/v1/messages", method="DELETE")
            with urllib.request.urlopen(req, timeout=5) as response:
                return bool(response.status == _HTTP_OK)
        except Exception:
            return False

    def get_messages(self) -> list[dict[str, object]]:
        """Return all messages stored in Mailpit via the REST API."""
        try:
            req = urllib.request.Request(f"{self.api_url}/v1/messages")
            with urllib.request.urlopen(req, timeout=5) as response:
                data = json.loads(response.read().decode())
                return cast("list[dict[str, object]]", data.get("messages", []))
        except Exception:
            return []

    def __enter__(self) -> Self:
        """Start the container on entering the context manager."""
        self.start()
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: object) -> None:
        """Stop the container on exiting the context manager."""
        self.stop()

    def _run_command(self, args: list[str], check: bool = True, timeout: int | None = 30) -> tuple[int, str, str]:
        """Run a container runtime CLI command."""
        if self._runtime is None:
            msg = (
                "No container runtime available. Please install Docker or Podman.\n"
                "Docker: https://docs.docker.com/get-docker/\n"
                "Podman: https://podman.io/getting-started/installation"
            )
            raise NoRuntimeAvailableError(msg)

        full_cmd: list[str] = [self._runtime, *args]
        result = subprocess.run(full_cmd, capture_output=True, timeout=timeout, check=check, text=True)
        return result.returncode, result.stdout, result.stderr

    def _wait_for_ready(self, timeout: int = 30) -> bool:
        """Poll the SMTP port until Mailpit accepts TCP connections."""
        start_time = time.time()
        while time.time() - start_time < timeout:
            try:
                with socket.create_connection((self.smtp_host, self.smtp_port), timeout=1):
                    return True
            except (OSError, TimeoutError):
                time.sleep(0.5)
        return False

    @staticmethod
    def _detect_runtime() -> RuntimeType:
        """Detect whether Docker or Podman is installed and runnable."""
        for candidate in (RuntimeType.DOCKER, RuntimeType.PODMAN):
            if shutil.which(candidate.value):
                try:
                    result = subprocess.run([candidate.value, "--version"], capture_output=True, timeout=5, check=False)
                    if result.returncode == 0:
                        return candidate
                except (subprocess.TimeoutExpired, FileNotFoundError):
                    pass

        return RuntimeType.NONE
