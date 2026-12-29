"""Orchestrate: load → validate → render → write HTML + PDF."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

from cvloom import config, dates, loader, overlays, renderer, schema, sections, select
from cvloom import locale as locale_mod
from cvloom.locale import LocalePack
from cvloom.models import BuildResult, ResolvedProfile


class ResolveError(Exception):
    """A profile could not be resolved (profile/data validation, missing template).

    Carries the individual error messages so each frontend can present them.
    """

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors) if errors else "resolve failed")


def _estimate_pages(html: str) -> tuple[int, int]:
    """Strip HTML tags, count words, estimate pages at 350 words/page."""
    # Strip <style> blocks before removing tags so CSS tokens aren't counted.
    text = re.sub(r"<style[^>]*>.*?</style>", " ", html, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    words = len(text.split())
    pages = max(1, round(words / 350))
    return words, pages


def _uncomputable_durations(entries: list[dict[str, Any]], pack: LocalePack) -> list[str]:
    """Warn about work entries whose tenure the profile asked for but cannot get.

    ``filters.duration`` drops the suffix silently, which is right for a template
    but leaves a user staring at one entry that lost it. Recomputed here rather
    than passed down from the render: the filter is pure and has no route to
    ``ResolvedProfile.warnings``, and ``dates.span_months`` is cheap.

    The message names the reason, since the two cases have different fixes — a
    free-text date needs rewriting, an inverted range needs the dates swapped.
    """
    warnings: list[str] = []
    for i, entry in enumerate(entries):
        start = str(entry.get("start_date", "")).strip()
        end = str(entry.get("end_date") or "").strip()
        if dates.span_months(start, end or None, pack.ongoing) is not None:
            continue

        label = sections.entry_label("work", entry)
        if dates.parse_partial(start) is None:
            reason = f"'{start or '(missing)'}' is not YYYY or YYYY-MM"
        elif end and not pack.ongoing.matches(end) and dates.parse_partial(end) is None:
            reason = f"'{end}' is not YYYY, YYYY-MM, or '{pack.ongoing.render}'"
        else:
            reason = f"the range starting '{start}' does not end after it begins"
        warnings.append(f"work[{i}] ({label}): no duration shown — {reason}.")
    return warnings


def resolve(
    data_dir: Path,
    private_dir: Path,
    profiles_dir: Path,
    profile_name: str = "general",
    template_override: str | None = None,
    public: bool = False,
    locale: LocalePack | None = None,
    locale_warnings: list[str] | None = None,
    templates_dir: Path | None = None,
) -> ResolvedProfile:
    """Run the pipeline up to rendering: load, filter, overlay, validate.

    Returns a :class:`ResolvedProfile` with fully resolved data.

    *locale* defaults to the ``en`` pack. This function takes three directories
    rather than a project root, so it cannot read ``cvloom.yaml`` itself —
    :func:`resolve_project` resolves the pack and passes it (with any fallback
    warnings) down, which keeps this function pure. *templates_dir* is searched
    before the packaged templates.
    """
    pack = locale if locale is not None else locale_mod.default_pack()

    # Load profile
    profile_path = profiles_dir / f"{profile_name}.yaml"
    profile = loader.load_profile(profile_path)

    # Validate profile against schema
    profile_errors = schema.validate(
        "profile", profile, source_path=f"profiles/{profile_name}.yaml"
    )
    if profile_errors:
        raise ResolveError(profile_errors)

    template_name = template_override or profile.get("template", "cv/ats-clean")

    if not renderer.template_exists(template_name, templates_dir):
        available = renderer.list_templates(templates_dir)
        raise ResolveError(
            [
                f"Template '{template_name}' not found. "
                f"Available templates: {', '.join(available) or 'none'}"
            ]
        )

    output_filename = profile.get("output_filename") or profile_name
    sections_cfg: dict[str, bool] = profile.get("sections", {}) or {}

    # Load data
    load_warnings: list[str] = []
    data = loader.load_data(
        data_dir=data_dir,
        private_dir=private_dir,
        public=public,
        locale=pack,
        warnings=load_warnings,
    )

    # Narrow each section the profile names. Selection runs before anything
    # normalizes or patches the data, so overlays only ever see what survives.
    select_warnings = select.apply_selection(data, profile.get("select", {}) or {})

    # Fill schema-optional keys, then normalize highlights to {id, text} for
    # overlay processing.
    for section in sections.ARRAY_SECTIONS:
        entries = data.get(section, [])
        if entries:
            loader.normalize_optional_fields(section, entries)
            loader.normalize_highlights(entries)

    # Validate overlays before applying — warnings are returned to the caller,
    # not printed here (resolve() stays free of terminal I/O).
    overlay_warnings = overlays.validate_overlays(data, profile)

    # Apply overlays
    overlays.apply_overlays(data, profile)

    # Flatten highlights back to plain strings for templates
    for section in sections.ARRAY_SECTIONS:
        entries = data.get(section, [])
        if entries:
            loader.flatten_highlights(entries)

    # Apply section visibility
    show_sections = {
        **dict.fromkeys(sections.DEFAULT_SECTION_ORDER, True),
        **sections_cfg,
    }

    # Section ordering
    section_order = profile.get("section_order", list(sections.DEFAULT_SECTION_ORDER))

    # Heading text overrides. Schema restricts the keys, so anything here is known.
    section_titles: dict[str, str] = dict(profile.get("section_titles") or {})

    # Validate data
    data_errors = schema.validate_all(data, private_path=str(private_dir / "contact.yaml"))
    if data_errors:
        raise ResolveError(data_errors)

    show_durations = bool(profile.get("show_durations", False))
    duration_warnings = (
        _uncomputable_durations(data.get("work", []), pack)
        if show_durations and show_sections.get("work")
        else []
    )

    return ResolvedProfile(
        profile=profile,
        data=data,
        show_sections=show_sections,
        section_order=section_order,
        section_titles=section_titles,
        template_name=template_name,
        output_filename=output_filename,
        warnings=(
            (locale_warnings or [])
            + load_warnings
            + select_warnings
            + overlay_warnings
            + duration_warnings
        ),
        profile_name=profile_name,
        locale=pack,
        show_durations=show_durations,
        template_is_packaged=renderer.is_packaged(template_name, templates_dir),
    )


def resolve_project(
    root: Path,
    profile_name: str = "general",
    *,
    template_override: str | None = None,
    public: bool = False,
) -> ResolvedProfile:
    """Resolve a profile using the conventional ``data/``, ``private/``,
    ``profiles/`` layout under a project *root*.

    Thin wrapper over :func:`resolve` that fixes the directory convention and
    resolves the project's locale — the one place ``cvloom.yaml`` is read, so
    every frontend gets the same answer without asking for it.
    """
    pack, locale_warnings = project_locale(root)
    return resolve(
        data_dir=root / "data",
        private_dir=root / "private",
        profiles_dir=root / "profiles",
        profile_name=profile_name,
        template_override=template_override,
        public=public,
        locale=pack,
        locale_warnings=locale_warnings,
        templates_dir=project_templates(root),
    )


def project_templates(root: Path) -> Path:
    """Where a project keeps its own templates. The directory need not exist."""
    return root / "templates"


def _project_config(root: Path) -> config.ProjectConfig:
    """Load ``cvloom.yaml``, restating config failures as pipeline failures.

    Config problems surface as :class:`ResolveError` so callers keep catching one
    pipeline error type; ``config`` and ``locale`` stay free of it.
    """
    try:
        return config.load_project_config(root)
    except config.ConfigError as exc:
        raise ResolveError(exc.errors) from None


def project_locale(root: Path) -> tuple[LocalePack, list[str]]:
    """Read ``cvloom.yaml`` and load the pack it names.

    Public because three entry points need it: :func:`resolve_project` and
    :func:`build_project` reach ``resolve`` by different routes, and
    ``mcp_server.validate_data`` validates a project without resolving one.
    """
    cfg = _project_config(root)
    try:
        pack, warnings = locale_mod.load_pack(cfg.locale)
    except config.ConfigError as exc:
        raise ResolveError(exc.errors) from None
    return pack, list(warnings)


def project_pdf(root: Path) -> config.PdfConfig:
    """The ``pdf:`` block of ``cvloom.yaml``: conformance variant and page size.

    Separate from :func:`project_locale` rather than returned alongside it: three
    callers depend on that function's current signature and none of them renders
    a PDF, so widening its return type would change all three to serve none. The
    cost is parsing a small YAML file twice per build.
    """
    return _project_config(root).pdf


def build_project(
    root: Path,
    *,
    output_dir: Path | None = None,
    profile_name: str = "general",
    template_override: str | None = None,
    public: bool = False,
    templates_dir: Path | None = None,
    skip_pdf: bool = False,
) -> BuildResult:
    """Build a profile using the conventional project layout under *root*.

    Thin wrapper over :func:`build`; *output_dir* defaults to ``root/"dist"``
    and *templates_dir* to ``root/"templates"``.
    Resolves the project's locale for the same reason :func:`resolve_project`
    does — this is the other entry point that knows the root, and a build that
    skipped it would render with the wrong locale while ``check`` used the right
    one.
    """
    pack, locale_warnings = project_locale(root)
    pdf = project_pdf(root)
    return build(
        data_dir=root / "data",
        private_dir=root / "private",
        profiles_dir=root / "profiles",
        output_dir=output_dir if output_dir is not None else root / "dist",
        profile_name=profile_name,
        template_override=template_override,
        public=public,
        templates_dir=templates_dir if templates_dir is not None else project_templates(root),
        skip_pdf=skip_pdf,
        locale=pack,
        locale_warnings=locale_warnings,
        pdf_variant=pdf.variant,
        page_size=pdf.page_size,
    )


def _pdf_filename(resolved: ResolvedProfile) -> str:
    """Derive the PDF output stem from profile format string or contact name.

    The default carries a ``_<profile>`` suffix so building several profiles does
    not overwrite a single contact-derived stem.
    """
    name = resolved.data.get("contact", {}).get("name", "")
    parts = name.split()
    first = parts[0] if parts else ""
    last = parts[-1] if len(parts) > 1 else ""
    profile = resolved.profile_name

    fmt = resolved.profile.get("pdf_filename_format")
    if fmt:
        return str(
            fmt.format(
                first=first,
                last=last,
                name=name.replace(" ", "_"),
                profile=profile,
            )
        )

    if name:
        stem = f"{first}_{last}_Resume" if last else f"{first}_Resume"
        return f"{stem}_{profile}" if profile else stem

    # No contact name: output_filename is already unique per profile.
    return resolved.output_filename


def build(
    data_dir: Path,
    private_dir: Path,
    profiles_dir: Path,
    output_dir: Path,
    profile_name: str = "general",
    template_override: str | None = None,
    public: bool = False,
    templates_dir: Path | None = None,
    skip_pdf: bool = False,
    locale: LocalePack | None = None,
    locale_warnings: list[str] | None = None,
    pdf_variant: str | None = None,
    page_size: str = config.DEFAULT_PAGE_SIZE,
) -> BuildResult:
    """Full build pipeline for one profile. Returns structured result.

    ``pdf_variant`` and ``page_size`` stay arguments rather than lookups for the
    same reason ``locale`` does: this function takes a project's settings, it does not go
    and find them. :func:`build_project` is the entry point that knows the root.
    """
    resolved = resolve(
        data_dir=data_dir,
        private_dir=private_dir,
        profiles_dir=profiles_dir,
        profile_name=profile_name,
        template_override=template_override,
        public=public,
        locale=locale,
        locale_warnings=locale_warnings,
        templates_dir=templates_dir,
    )

    # Same StrictUndefined contract as the data sections: cover-letter
    # templates test job_context keys for truthiness, so they must all exist.
    job_context: dict[str, Any] = {
        **schema.entry_defaults("profile", "job_context"),
        **(resolved.profile.get("job_context") or {}),
    }

    # Build render context
    context: dict[str, Any] = {
        **resolved.data,
        "profile": resolved.profile,
        "show": resolved.show_sections,
        "section_order": resolved.section_order,
        # Read by the `section_title` Jinja global. Templates keep owning the
        # wording that suits their design; a profile overrides it without forking.
        "section_titles": resolved.section_titles,
        # Read by the work macro of every cv/* template. Off by default, so a
        # template that honours it changes nothing until a profile asks.
        "show_durations": resolved.show_durations,
        "job_context": job_context,
        "public": public,
        # Read by the base template's `@page` rule.
        "page_size": page_size,
        # Formatted from the pack, not `strftime("%B")`, which reads the C locale
        # and so dates a Spanish letter in English.
        "today": resolved.locale.format_date(date.today()),
    }

    # Render HTML
    html = renderer.render_template(
        resolved.template_name, context, templates_dir=templates_dir, locale=resolved.locale
    )

    # Write outputs
    output_dir.mkdir(parents=True, exist_ok=True)
    html_path = output_dir / f"{resolved.output_filename}.html"
    html_path.write_text(html, encoding="utf-8")

    pdf_path: Path | None = None
    if not skip_pdf:
        pdf_path = output_dir / f"{_pdf_filename(resolved)}.pdf"
        _render_pdf(html, pdf_path, variant=pdf_variant)

    words, pages = _estimate_pages(html)
    section_word_counts = sections.count_words(resolved)

    return BuildResult(
        resolved=resolved,
        html=html,
        html_path=html_path,
        pdf_path=pdf_path,
        words=words,
        pages=pages,
        section_word_counts=section_word_counts,
    )


def _render_pdf(html: str, output_path: Path, *, variant: str | None = None) -> None:
    try:
        from weasyprint import HTML  # type: ignore[import-untyped]
    except ImportError:
        raise SystemExit("WeasyPrint is not installed. Install it with: uv pip install weasyprint")
    # Tagged output carries the logical reading order in a structure tree. Always
    # on: it costs nothing and an untagged PDF states no reading order at all.
    #
    # `variant` is separate and off unless the project asks. It writes conformance
    # metadata (PDF/UA, PDF/A) and changes neither the glyphs nor the structure
    # tree — `test_extraction_fidelity` asserts exactly that — so it buys standards
    # conformance, not parseability.
    options: dict[str, Any] = {"pdf_tags": True}
    if variant is not None:
        options["pdf_variant"] = variant
    if variant is not None and variant.startswith("pdf/a-"):
        # PDF/A requires a device-independent colour space and a file identifier,
        # and WeasyPrint emits neither by default — a document asking for
        # `pdf/a-2b` without them writes the conformance metadata and then fails
        # validation on clauses 6.2.4.3 and 6.3.2. Measured with veraPDF 1.30.2:
        # all six templates FAIL without these two and PASS with them.
        #
        # Not set for PDF/UA, which passes without them, and not set by default,
        # so an ordinary build is byte-for-byte what it was.
        options["srgb"] = True
        options["pdf_identifier"] = True
    HTML(string=html).write_pdf(str(output_path), **options)
