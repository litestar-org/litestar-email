"""Sphinx documentation configuration for Litestar Email."""

import os
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from litestar_email.__metadata__ import __version__

if TYPE_CHECKING:
    from sphinx.application import Sphinx

current_year = datetime.now(tz=UTC).year
project = "Litestar Email"
version = __version__
copyright = f"{current_year}, Litestar Organization"
author = "Litestar Organization"
release = os.getenv("_LITESTAR_EMAIL_DOCS_BUILD_VERSION", version.rsplit(".")[0])

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.autosectionlabel",
    "sphinx.ext.githubpages",
    "sphinx.ext.intersphinx",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "auto_pytabs.sphinx_ext",
    "sphinx_copybutton",
    "sphinx_design",
    "sphinx_togglebutton",
    "sphinxcontrib.mermaid",
]

intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "litestar": ("https://docs.litestar.dev/latest/", None),
}

auto_pytabs_min_version = (3, 11)
auto_pytabs_max_version = (3, 15)

napoleon_google_docstring = True
napoleon_numpy_docstring = False
napoleon_include_special_with_doc = False
napoleon_use_admonition_for_examples = True
napoleon_use_admonition_for_notes = True
napoleon_attr_annotations = True
napoleon_use_param = True
napoleon_use_rtype = True
napoleon_preprocess_types = True

autoclass_content = "class"
autodoc_class_signature = "mixed"
autodoc_default_options = {"members": True, "show-inheritance": True, "special-members": False}
autodoc_member_order = "bysource"
autodoc_typehints_format = "short"
autodoc_typehints = "description"
autodoc_typehints_description_target = "documented_params"
autodoc_preserve_defaults = True
python_maximum_signature_line_length = 68
python_use_unqualified_type_names = True
python_display_short_literal_types = True
toc_object_entries = False

autosectionlabel_prefix_document = True
autosectionlabel_maxdepth = 2
viewcode_follow_imported_members = False

copybutton_prompt_text = "$ "

suppress_warnings = ["app.add_node", "ref.python", "intersphinx.external"]

templates_path = ["_templates"]
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]

html_theme = "shibuya"
html_baseurl = "https://litestar-org.github.io/litestar-email/"
html_title = "Litestar Email"
html_short_title = "Litestar Email"
pygments_style = "default"
html_static_path = ["_static"]
html_favicon = "_static/favicon.svg"
html_css_files = ["custom.css", "syntax-highlighting.css"]
html_show_sourcelink = True
html_copy_source = True

site_description = (
    "Async email plugin for Litestar with SMTP, Gmail, Resend, SendGrid, Mailgun, and Amazon SES support."
)
html_meta = {
    "description": site_description,
    "keywords": "litestar, email, smtp, gmail, resend, sendgrid, mailgun, ses, python, async",
    "author": "Litestar Organization",
    "og:title": "Litestar Email Documentation",
    "og:type": "website",
    "og:description": site_description,
    "og:site_name": "Litestar Email",
    "twitter:card": "summary_large_image",
}

html_context = {
    "source_type": "github",
    "source_user": "litestar-org",
    "source_repo": "litestar-email",
    "current_version": "latest",
    "version": release,
}

html_theme_options: dict[str, Any] = {
    "logo_target": "/",
    "accent_color": "amber",
    "github_url": "https://github.com/litestar-org/litestar-email",
    "discord_url": "https://discord.gg/dSDXd4mKhp",
    "navigation_with_keys": True,
    "globaltoc_expand_depth": 2,
    "light_logo": "_static/logo.svg",
    "dark_logo": "_static/logo.svg",
    "og_image_url": "https://litestar-org.github.io/litestar-email/_static/og-social-dark.png",
    "nav_links": [
        {
            "title": "Usage",
            "url": "usage/index",
            "children": [
                {"title": "Quickstart", "url": "usage/quickstart", "summary": "Install and send your first email"},
                {
                    "title": "Backends",
                    "url": "usage/backends",
                    "summary": "SMTP, Gmail, File, Resend, SendGrid, Mailgun, and SES",
                },
                {
                    "title": "Templates",
                    "url": "usage/templates",
                    "summary": "HTML templates with escaping and plain-text conversion",
                },
                {
                    "title": "Extensions",
                    "url": "usage/extensions",
                    "summary": "External DI containers, litestar-queues, and litestar-security helpers",
                },
                {
                    "title": "Testing",
                    "url": "usage/testing",
                    "summary": "InMemoryBackend, FileBackend, Mailpit, and httpx.MockTransport",
                },
            ],
        },
        {"title": "Reference", "url": "reference/index"},
        {
            "title": "About",
            "children": [
                {"title": "Changelog", "url": "changelog", "summary": "Release history for Litestar Email"},
                {
                    "title": "Litestar Organization",
                    "url": "https://litestar.dev/about/organization",
                    "summary": "Details about the Litestar organization",
                    "icon": "org",
                },
                {
                    "title": "Code of Conduct",
                    "url": "https://github.com/litestar-org/.github?tab=coc-ov-file",
                    "summary": "Community standards and etiquette",
                    "icon": "coc",
                },
                {
                    "title": "Discord Help Forum",
                    "url": "https://discord.gg/dSDXd4mKhp",
                    "summary": "Ask questions and get help in Discord",
                    "icon": "coc",
                },
                {"title": "Sponsor", "url": "https://github.com/sponsors/Litestar-Org", "icon": "heart"},
            ],
        },
    ],
}

linkcheck_ignore = [
    r"http://localhost(:\d+)?(/.*)?",
    r"https://app\.sendgrid\.com/.*",
    r"https://app\.mailgun\.com/.*",
    r"https://resend\.com/.*",
    r"https://discord\.gg/.*",
    r"https://img\.shields\.io/.*",
    r"https://github\.com/litestar-org/litestar-email/(pull|issues|releases)/.*",
    r"https://github\.com/litestar-org/\.github.*",
    r"https://github\.com/sponsors/.*",
]
linkcheck_timeout = 15
linkcheck_retries = 2


def setup(app: "Sphinx") -> dict[str, bool]:
    """Register the Shibuya Sphinx theme extension."""
    app.setup_extension("shibuya")
    return {"parallel_read_safe": True, "parallel_write_safe": True}
