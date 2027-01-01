"""Zero-dependency HTML template rendering and plain-text conversion helpers."""

import html
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from litestar_email.message import EmailMultiAlternatives

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping

__all__ = ("TemplateRenderer", "html_to_text")

_PLACEHOLDER_PATTERN = re.compile(r"\{\{(\w+)\}\}")
_WHITESPACE_PATTERN = re.compile(r"\s+")
_ALLOWED_URL_SCHEMES = frozenset({"http", "https"})
_SKIP_TAGS = frozenset({"script", "style"})
_BLOCK_TAGS = frozenset({"br", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "p", "tr"})


class _HTMLTextExtractor(HTMLParser):
    """HTMLParser collecting visible text while skipping ``script`` and ``style`` blocks."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Track skipped container depth and separate block elements with spaces."""
        lowered = tag.lower()
        if lowered in _SKIP_TAGS:
            self._skip_depth += 1
        elif self._skip_depth == 0 and lowered in _BLOCK_TAGS:
            self._parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        """Exit skipped containers and separate closing block tags with spaces."""
        lowered = tag.lower()
        if lowered in _SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif self._skip_depth == 0 and lowered in _BLOCK_TAGS:
            self._parts.append(" ")

    def handle_data(self, data: str) -> None:
        """Append visible character data outside ignored tags."""
        if self._skip_depth == 0 and data:
            self._parts.append(data)

    def get_text(self) -> str:
        """Return collapsed, stripped plain text."""
        joined = "".join(self._parts)
        return _WHITESPACE_PATTERN.sub(" ", joined).strip()


def html_to_text(html_content: str) -> str:
    """Convert an HTML email body into a collapsed plain-text fallback.

    Strips ``<script>`` and ``<style>`` blocks, unescapes HTML character
    references, separates block-level elements, and normalizes whitespace.

    Args:
        html_content: Raw HTML string.

    Returns:
        Plain-text representation of the HTML content.
    """
    if not html_content:
        return ""
    extractor = _HTMLTextExtractor()
    extractor.feed(html_content)
    extractor.close()
    return extractor.get_text()


class TemplateRenderer:
    """Render pre-built HTML email templates with ``{{PLACEHOLDER}}`` substitution.

    Values are HTML-escaped with ``html.escape(..., quote=True)``. Placeholders
    listed in ``url_keys`` are validated to require an ``http`` or ``https``
    scheme with a non-empty host before escaping.
    """

    __slots__ = ("_aliases", "_cache", "_defaults", "_strict", "_template_dir", "_url_keys")

    def __init__(
        self,
        template_dir: str | Path,
        *,
        aliases: "Mapping[str, str] | None" = None,
        url_keys: "Collection[str] | None" = None,
        defaults: "Mapping[str, Any] | None" = None,
        strict: bool = False,
    ) -> None:
        """Initialize the template renderer.

        Args:
            template_dir: Directory containing ``.html`` template files.
            aliases: Optional mapping from logical template names (for example,
                ``"local.verify"``) to file stems or filenames.
            url_keys: Optional collection of placeholder names that must hold
                absolute ``http`` or ``https`` URLs.
            defaults: Optional default context values merged beneath per-call
                context.
            strict: When ``True``, raise ``KeyError`` if a placeholder in the
                template has no value in context. When ``False``, emit
                ``{{MISSING:<KEY>}}``.
        """
        self._template_dir = Path(template_dir)
        self._aliases = dict(aliases) if aliases else {}
        self._url_keys = frozenset(url_keys) if url_keys else frozenset()
        self._defaults = dict(defaults) if defaults else {}
        self._strict = strict
        self._cache: dict[str, str] = {}

    @property
    def template_dir(self) -> Path:
        """Directory containing HTML template files."""
        return self._template_dir

    def clear_cache(self) -> None:
        """Clear cached template file contents."""
        self._cache.clear()

    def is_cached(self, template_name: str) -> bool:
        """Return whether ``template_name`` is already stored in the template cache."""
        return self._resolve_filename(template_name) in self._cache

    def preload(self, template_name: str) -> None:
        """Load ``template_name`` into the template cache without rendering it."""
        self._load_template(template_name)

    def render(self, template_name: str, context: "Mapping[str, Any] | None" = None) -> str:
        """Render a named template with HTML-escaped placeholder values.

        Args:
            template_name: Template alias, stem (``"welcome"``), or filename
                (``"welcome.html"``).
            context: Mapping of placeholder keys to values.

        Returns:
            Rendered HTML string.

        Raises:
            FileNotFoundError: If the resolved template file does not exist.
            KeyError: If ``strict=True`` and a placeholder is missing.
            ValueError: If the template name points outside ``template_dir`` or
                a key listed in ``url_keys`` fails URL validation.
        """
        merged: dict[str, Any] = {**self._defaults, **context} if context else dict(self._defaults)

        def replace_placeholder(match: re.Match[str]) -> str:
            key = match.group(1)
            value = merged.get(key)
            if value is None:
                if self._strict:
                    msg = f"Missing template placeholder: {key!r}"
                    raise KeyError(msg)
                return f"{{{{MISSING:{key}}}}}"
            text = str(value)
            if key in self._url_keys:
                text = self._validate_http_url(text)
            return html.escape(text, quote=True)

        return _PLACEHOLDER_PATTERN.sub(replace_placeholder, self._load_template(template_name))

    def render_message(
        self,
        template_name: str,
        *,
        to: str | list[str],
        subject: str,
        context: "Mapping[str, Any] | None" = None,
        text_body: str | None = None,
        from_email: str | None = None,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        reply_to: str | list[str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> EmailMultiAlternatives:
        """Render a template directly into an :class:`EmailMultiAlternatives`.

        When ``text_body`` is omitted, a plain-text fallback is generated via
        :func:`html_to_text`.
        """
        html_body = self.render(template_name, context)
        recipients = [to] if isinstance(to, str) else list(to)
        resolved_reply_to = (
            [reply_to] if isinstance(reply_to, str) else (list(reply_to) if reply_to is not None else [])
        )

        return EmailMultiAlternatives(
            subject=subject,
            body=text_body if text_body is not None else html_to_text(html_body),
            html_body=html_body,
            from_email=from_email,
            to=recipients,
            cc=list(cc) if cc else [],
            bcc=list(bcc) if bcc else [],
            reply_to=resolved_reply_to,
            headers=dict(headers) if headers else {},
        )

    def _resolve_filename(self, template_name: str) -> str:
        """Resolve a template alias, stem, or filename to an ``.html`` filename."""
        resolved = self._aliases.get(template_name, template_name)
        return resolved if resolved.endswith(".html") else f"{resolved}.html"

    def _load_template(self, template_name: str) -> str:
        """Load and cache raw template text from disk."""
        filename = self._resolve_filename(template_name)
        if filename not in self._cache:
            relative_path = Path(filename)
            if relative_path.anchor or ".." in relative_path.parts:
                msg = f"Email template must be inside the template directory: {template_name!r}"
                raise ValueError(msg)
            template_path = self._template_dir / filename
            if not template_path.exists():
                msg = f"Email template not found: {template_path}"
                raise FileNotFoundError(msg)
            self._cache[filename] = template_path.read_text(encoding="utf-8")
        return self._cache[filename]

    @staticmethod
    def _validate_http_url(url: str) -> str:
        """Validate that ``url`` is an absolute ``http`` or ``https`` URL."""
        stripped = url.strip()
        parsed = urlsplit(stripped)
        if parsed.scheme.lower() not in _ALLOWED_URL_SCHEMES or not parsed.netloc:
            msg = "Template URL must use http or https scheme with a valid host"
            raise ValueError(msg)
        return stripped
