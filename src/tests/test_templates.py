"""Tests for TemplateRenderer and html_to_text helpers."""

from pathlib import Path

import pytest

from litestar_email import TemplateRenderer, html_to_text

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    ("raw_html", "expected"),
    [
        ("", ""),
        ("<p>Hello <b>world</b>!</p>", "Hello world!"),
        ("<div>Line 1</div><div>Line 2</div>", "Line 1 Line 2"),
        ("<style>.a{color:red}</style><script>alert(1)</script><p>Safe &amp; sound</p>", "Safe & sound"),
        ("<h1>Title</h1><p>One<br>Two</p>", "Title One Two"),
    ],
)
def test_html_to_text(raw_html: str, expected: str) -> None:
    """Test html_to_text strips scripts/styles, unescapes entities, and normalizes whitespace."""
    assert html_to_text(raw_html) == expected


def test_template_renderer_escapes_and_caches(tmp_path: Path) -> None:
    """Test TemplateRenderer HTML-escapes values, applies aliases/defaults, and caches files."""
    template = tmp_path / "email-verification.html"
    template.write_text(
        '<p>Hi {{USER_NAME}} from {{APP_NAME}}</p><a href="{{VERIFICATION_URL}}">Verify</a>', encoding="utf-8"
    )
    renderer = TemplateRenderer(
        tmp_path,
        aliases={"local.verify": "email-verification"},
        url_keys={"VERIFICATION_URL"},
        defaults={"APP_NAME": "Litestar"},
    )
    rendered = renderer.render(
        "local.verify",
        {"USER_NAME": "<script>x</script>", "VERIFICATION_URL": "https://example.com/verify?token=abc&next=/home"},
    )
    assert "&lt;script&gt;x&lt;/script&gt;" in rendered
    assert "from Litestar" in rendered
    assert "https://example.com/verify?token=abc&amp;next=/home" in rendered

    template.write_text("<p>Updated</p>", encoding="utf-8")
    assert "from Litestar" in renderer.render("local.verify", {"USER_NAME": "A", "VERIFICATION_URL": "https://a.test"})

    renderer.clear_cache()
    assert renderer.render("local.verify", {}) == "<p>Updated</p>"


@pytest.mark.parametrize("bad_url", ["javascript:alert(1)", "data:text/html,hi", "/relative/path", "ftp://example.com"])
def test_template_renderer_rejects_non_http_urls(tmp_path: Path, bad_url: str) -> None:
    """Test url_keys enforce absolute http/https URLs with a host."""
    (tmp_path / "link.html").write_text('<a href="{{LINK}}">go</a>', encoding="utf-8")
    renderer = TemplateRenderer(tmp_path, url_keys={"LINK"})
    with pytest.raises(ValueError, match="http or https"):
        renderer.render("link", {"LINK": bad_url})


def test_template_renderer_missing_placeholder_modes(tmp_path: Path) -> None:
    """Test non-strict vs strict handling of missing placeholder keys."""
    (tmp_path / "hi.html").write_text("<p>{{MISSING_KEY}}</p>", encoding="utf-8")
    lenient = TemplateRenderer(tmp_path, strict=False)
    assert lenient.render("hi") == "<p>{{MISSING:MISSING_KEY}}</p>"

    strict = TemplateRenderer(tmp_path, strict=True)
    with pytest.raises(KeyError, match="MISSING_KEY"):
        strict.render("hi")


def test_template_renderer_missing_file_raises(tmp_path: Path) -> None:
    """Test loading a missing template file raises FileNotFoundError."""
    renderer = TemplateRenderer(tmp_path)
    with pytest.raises(FileNotFoundError, match="Email template not found"):
        renderer.render("does-not-exist")


@pytest.mark.parametrize("name", ["../secret", "../secret.html", "nested/../../secret", "outside"])
def test_template_renderer_rejects_paths_outside_template_dir(tmp_path: Path, name: str) -> None:
    """Test parent traversal, including through an alias, cannot read files outside the template directory."""
    (tmp_path / "secret.html").write_text("secret", encoding="utf-8")
    template_dir = tmp_path / "templates"
    template_dir.mkdir()
    renderer = TemplateRenderer(template_dir, aliases={"outside": "../secret"})

    with pytest.raises(ValueError, match="inside the template directory"):
        renderer.render(name)
    with pytest.raises(ValueError, match="inside the template directory"):
        renderer.preload(name)


def test_template_renderer_rejects_absolute_paths(tmp_path: Path) -> None:
    """Test an absolute path cannot bypass the template directory."""
    secret = tmp_path / "secret.html"
    secret.write_text("secret", encoding="utf-8")
    template_dir = tmp_path / "templates"
    template_dir.mkdir()

    with pytest.raises(ValueError, match="inside the template directory"):
        TemplateRenderer(template_dir).render(str(secret))


def test_template_renderer_loads_nested_templates(tmp_path: Path) -> None:
    """Test templates in subdirectories still load by relative path."""
    (tmp_path / "account").mkdir()
    (tmp_path / "account" / "verify.html").write_text("<p>Verify</p>", encoding="utf-8")
    assert TemplateRenderer(tmp_path).render("account/verify") == "<p>Verify</p>"


def test_template_renderer_render_message_auto_text(tmp_path: Path) -> None:
    """Test render_message builds EmailMultiAlternatives with automatic plain-text fallback."""
    (tmp_path / "welcome.html").write_text("<h1>Welcome {{NAME}}</h1><p>Glad you joined.</p>", encoding="utf-8")
    renderer = TemplateRenderer(tmp_path)
    message = renderer.render_message(
        "welcome", to="user@example.com", subject="Welcome", context={"NAME": "Cody"}, reply_to="support@example.com"
    )
    assert message.to == ["user@example.com"]
    assert message.reply_to == ["support@example.com"]
    assert message.body == "Welcome Cody Glad you joined."
    assert message.html_body == "<h1>Welcome Cody</h1><p>Glad you joined.</p>"


def test_template_renderer_is_cached_and_preload(tmp_path: Path) -> None:
    """Test is_cached and preload share resolved cache keys across aliases, stems, and filenames."""
    (tmp_path / "welcome.html").write_text("<p>Hi</p>", encoding="utf-8")
    renderer = TemplateRenderer(tmp_path, aliases={"greet": "welcome"})
    assert renderer.is_cached("greet") is False
    assert renderer.is_cached("welcome") is False
    assert renderer.is_cached("welcome.html") is False

    renderer.preload("greet")
    assert renderer.is_cached("greet") is True
    assert renderer.is_cached("welcome") is True
    assert renderer.is_cached("welcome.html") is True

    renderer.clear_cache()
    assert renderer.is_cached("greet") is False
