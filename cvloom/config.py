"""Project-level configuration: ``cvloom.yaml`` at the project root.

Settings that belong to the project as a whole rather than to one build profile.
A profile says how one output variant is rendered; this says what the project
*is*: the language it operates in, and which backend analyses it.

The file is optional — a project without one gets :class:`ProjectConfig`'s
defaults, which are exactly cvloom's behaviour before the file existed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from cvloom import schema

CONFIG_FILENAME = "cvloom.yaml"

DEFAULT_LOCALE = "en"
DEFAULT_PAGE_SIZE = "a4"


class ConfigError(Exception):
    """``cvloom.yaml`` or a locale pack could not be loaded.

    Carries the individual messages so each frontend can present them, matching
    :class:`~cvloom.builder.ResolveError`. ``builder`` translates this into a
    ``ResolveError`` so callers keep catching one pipeline error type.
    """

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors) if errors else "config failed")


def read_yaml_mapping(path: Path, label: str) -> dict[str, Any] | None:
    """Read *path* as a YAML mapping, or raise :class:`ConfigError` naming *label*.

    Returns ``None`` for an empty file — that means different things to different
    callers (no overrides for ``cvloom.yaml``, a broken pack for a locale), so the
    decision stays with them. Shared by ``cvloom.yaml`` and the locale packs
    because a user who mistypes either deserves the same message; schema
    validation is *not* done here, since each caller runs checks of its own
    between parsing and validating.
    """
    try:
        with path.open() as f:
            raw: Any = yaml.safe_load(f)
    except yaml.YAMLError as exc:
        raise ConfigError([f"{label}: not valid YAML: {exc}"]) from None
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ConfigError([f"{label}: expected a mapping"])
    return raw


@dataclass(frozen=True)
class AIConfig:
    """The ``ai:`` block of ``cvloom.yaml``.

    Both values are optional and both are overridden by the matching
    ``CVLOOM_AI_*`` variable — see :mod:`cvloom.ai.provider`, which owns the
    resolution. There is deliberately no ``api_key`` field: this file is
    committed by construction.
    """

    base_url: str | None = None
    model: str | None = None


@dataclass(frozen=True)
class PdfConfig:
    """The ``pdf:`` block of ``cvloom.yaml``.

    ``variant`` names a PDF conformance level to declare — ``pdf/ua-1`` for
    accessibility, the ``pdf/a-*`` set for archival. ``None`` means none is
    declared, which is what cvloom did before this block existed; the document is
    a tagged PDF either way, since :func:`~cvloom.builder._render_pdf` passes
    ``pdf_tags=True`` unconditionally.

    ``page_size`` is ``a4`` or ``letter``, and the DOCX export follows it too. It is
    not derived from ``locale``: English and Spanish are each written in countries
    that use A4 and in countries that use US Letter.

    Deliberately not per-profile settings: a profile says how one variant of the
    document is *tailored*, and these are properties of the document itself.
    """

    variant: str | None = None
    page_size: str = DEFAULT_PAGE_SIZE


@dataclass(frozen=True)
class ProjectConfig:
    """Parsed ``cvloom.yaml``. Defaults match cvloom's behaviour with no file."""

    locale: str = DEFAULT_LOCALE
    ai: AIConfig = field(default_factory=AIConfig)
    pdf: PdfConfig = field(default_factory=PdfConfig)


def load_project_config(root: Path) -> ProjectConfig:
    """Load and validate ``root/cvloom.yaml``.

    An absent file is not an error — it yields the defaults. Anything present is
    validated, so a typo'd key fails here with the file path rather than being
    silently ignored.
    """
    path = root / CONFIG_FILENAME
    if not path.exists():
        return ProjectConfig()

    # An empty file parses to None and means "no overrides", not "invalid".
    raw = read_yaml_mapping(path, CONFIG_FILENAME)
    if raw is None:
        return ProjectConfig()

    # Checked before the schema so the credential gets its own message. The
    # schema would reject it too (`additionalProperties: false` on `ai`), but
    # "additional properties are not allowed" does not tell a user why, and this
    # is the one key whose presence means a secret may already be in git.
    raw_ai = raw.get("ai")
    ai_block: dict[str, Any] = raw_ai if isinstance(raw_ai, dict) else {}
    # Spelling-insensitive: `additionalProperties` would reject `API_KEY` and
    # `apiKey` anyway, but with a message about unexpected properties. Someone
    # who just wrote a live credential into a tracked file should be told that,
    # however they capitalised it.
    if any(k.lower().replace("-", "").replace("_", "") == "apikey" for k in ai_block):
        raise ConfigError(
            [
                f"{CONFIG_FILENAME}:ai.api_key: an API key must not live here — "
                f"{CONFIG_FILENAME} sits at the project root and is committed. "
                "Set CVLOOM_AI_API_KEY in the environment instead, and rotate this "
                "key if it has been pushed."
            ]
        )

    errors = schema.validate("project-config", raw, source_path=CONFIG_FILENAME)
    if errors:
        raise ConfigError(errors)

    # No isinstance guard: the schema types `pdf` as an object and has just run.
    # The `ai` block above needs one because that check precedes validation.
    pdf_block: dict[str, Any] = raw.get("pdf") or {}

    return ProjectConfig(
        locale=raw.get("locale", DEFAULT_LOCALE),
        ai=AIConfig(base_url=ai_block.get("base_url"), model=ai_block.get("model")),
        pdf=PdfConfig(
            variant=pdf_block.get("variant"),
            page_size=pdf_block.get("page_size", DEFAULT_PAGE_SIZE),
        ),
    )
