"""Jinja2 template rendering for CV outputs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import jinja2
import jinja2.sandbox

from cvloom import locale as locale_mod
from cvloom.filters import register_filters
from cvloom.locale import LocalePack

# Packaged templates live alongside this module in cvloom/templates/.
_TEMPLATES_DIR = Path(__file__).parent / "templates"


def _search_path(templates_dir: Path | None) -> list[Path]:
    """Directories to look in, first match winning: the caller's, then the packaged one."""
    return [_TEMPLATES_DIR] if templates_dir is None else [templates_dir, _TEMPLATES_DIR]


def _make_env(templates_dir: Path | None, locale: LocalePack | None = None) -> jinja2.Environment:
    loader = jinja2.FileSystemLoader([str(d) for d in _search_path(templates_dir)])
    # Sandboxed because a template can come from the project being built, and an
    # MCP call can name any project root.
    env = jinja2.sandbox.SandboxedEnvironment(
        loader=loader,
        autoescape=jinja2.select_autoescape(["html", "j2"]),
        trim_blocks=True,
        lstrip_blocks=True,
        undefined=jinja2.StrictUndefined,
    )
    # A global rather than a context key: templates and filters read the pack
    # unconditionally, so a caller that passes no locale must still get one
    # instead of an UndefinedError under StrictUndefined.
    env.globals["locale"] = locale if locale is not None else locale_mod.default_pack()
    register_filters(env)
    return env


def template_exists(template_name: str, templates_dir: Path | None = None) -> bool:
    """Return True if *template_name* is one of :func:`list_templates`."""
    return template_name.removesuffix(".html.j2") in list_templates(templates_dir)


def is_packaged(template_name: str, templates_dir: Path | None = None) -> bool:
    """Return True if *template_name* renders exactly as cvloom ships it.

    False when *templates_dir* supplies the template or replaces the base every
    template extends. The ratings in ``templates_meta`` were measured on the
    packaged files, so they say nothing about either.
    """
    name = f"{template_name.removesuffix('.html.j2')}.html.j2"
    if templates_dir is not None and any(
        (templates_dir / f).exists() for f in (name, "base.html.j2")
    ):
        return False
    return (_TEMPLATES_DIR / name).exists()


def list_templates(templates_dir: Path | None = None) -> list[str]:
    """Return sorted template names (without the .html.j2 extension).

    The packaged ones, plus those in *templates_dir* when it is given and exists.
    """
    return sorted(
        {
            p.relative_to(d).as_posix().removesuffix(".html.j2")
            for d in _search_path(templates_dir)
            if d.is_dir()
            for p in d.rglob("*.html.j2")
            if p.name != "base.html.j2"
        }
    )


def render_template(
    template_name: str,
    context: dict[str, Any],
    templates_dir: Path | None = None,
    locale: LocalePack | None = None,
) -> str:
    """Render *template_name* (e.g. ``'cv/ats-clean'``) with *context*.

    The ``.html.j2`` extension is appended automatically if not already present.
    *templates_dir* is searched before the packaged templates, so a template there
    can extend the packaged ``base.html.j2`` or replace a built-in of the same name.
    *locale* supplies the document-facing strings the templates no longer
    hardcode — section headings, ``<html lang>``, the open-ended end date. It
    defaults to the ``en`` pack, so a caller that has none still renders.
    """
    if not template_name.endswith(".html.j2"):
        template_name = f"{template_name}.html.j2"

    env = _make_env(templates_dir, locale)
    try:
        template = env.get_template(template_name)
    except jinja2.TemplateNotFound:
        searched = " or ".join(str(d) for d in _search_path(templates_dir))
        raise SystemExit(
            f"Template '{template_name}' not found in {searched}.\n"
            f"Available templates: {', '.join(list_templates(templates_dir)) or 'none'}"
        )

    return template.render(**context)
