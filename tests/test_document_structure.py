"""What a built PDF says about its own structure, beyond which words survive.

`test_extraction_fidelity.py` asks whether every word comes back. A document can
pass that and still lose its shape: a bullet separated from its text, a section
heading painted smaller than the entries under it, an entry title that is only a
styled `div`. Software that rebuilds a document from its text layer, and a person
skimming the page, both depend on that shape.
"""

from __future__ import annotations

import functools
import re
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from cvloom import builder, locale, renderer
from cvloom import extract as extract_mod
from tests.test_extraction_fidelity import _struct_kinds

pytest.importorskip("weasyprint")
pytest.importorskip("pdfminer")

_ENGINES = extract_mod.available_engines()
_TEMPLATES = [t for t in renderer.list_templates() if t.startswith("cv/")]
_LOCALES = ["en", "es"]

# Long enough to wrap in every template, so the hanging indent is measurable.
_LONG = "and a deliberately long tail of ordinary words that carries this line past the margin " * 2

# Section key -> the entry titles the fixture puts under it, as they are rendered.
_ENTRY_TITLES = {
    "work": [f"WORKTITLE{i}" for i in range(6)],
    "education": ["DEGREE0", "DEGREE1"],
    "projects": ["PROJECT0", "PROJECT1"],
    "publications": ["PUBLICATION0", "PUBLICATION1"],
    "certifications": ["CERTIFICATE0"],
    "professional_development": ["COURSE0"],
    "awards": ["AWARD0"],
}
# Sections with no entries of their own, which must still be headed.
_FLAT_SECTIONS = ["summary", "skills", "languages"]


def _write_project(root: Path, code: str) -> None:
    for name in ("data", "data/projects", "private", "profiles"):
        (root / name).mkdir(parents=True)
    (root / "cvloom.yaml").write_text(f"locale: {code}\n")
    (root / "private" / "contact.yaml").write_text(
        'name: "Jane Smith"\nemail: "jane@example.com"\n'
        'phone: "+44 7700 900000"\nlocation: "Somewhere"\n'
    )
    (root / "data" / "basics.yaml").write_text(
        'headline: "Engineer"\nsummary: "A summary sentence of adequate length here."\n'
        'links:\n  - {label: "GitHub", url: "https://github.com/janesmith"}\n'
    )

    def bullets(tag: str, n: int) -> str:
        return "  highlights:\n" + "".join(f'    - "{tag}B{j} {_LONG}"\n' for j in range(n))

    dates = '  start_date: "2020-01"\n  end_date: "2021-02"\n'
    files = {
        "work": "".join(
            f'- title: "{t}"\n  company: "Acme Corp"\n{dates}{bullets(t, 3)}'
            for t in _ENTRY_TITLES["work"]
        ),
        "education": "".join(
            f'- degree: "{t}"\n  institution: "SCHOOL"\n{dates}' for t in _ENTRY_TITLES["education"]
        ),
        "publications": "".join(
            f'- name: "{t}"\n  publisher: "Journal"\n  release_date: "2023"\n'
            for t in _ENTRY_TITLES["publications"]
        ),
        "certifications": '- name: "CERTIFICATE0"\n  issuer: "Issuer"\n  date: "2023-01"\n'
        '- name: "COURSE0"\n  issuer: "Issuer"\n  date: "2023-01"\n  type: course\n',
        "awards": '- title: "AWARD0"\n  awarder: "Acme Corp"\n  date: "2023"\n',
        "skills": '- category: "Tools"\n  items: ["Alpha", {name: "Beta", level: "expert"}]\n',
        "languages": '- language: "Klingon"\n  fluency: "Native"\n',
    }
    for name, text in files.items():
        (root / "data" / f"{name}.yaml").write_text(text)
    for title in _ENTRY_TITLES["projects"]:
        (root / "data" / "projects" / f"{title.lower()}.yaml").write_text(
            f'name: "{title}"\ntags: [demo]\ndescription: "What it does."\n'
            f'start_date: "2020-01"\nhighlights:\n  - "{title}B0 {_LONG}"\n'
        )


@pytest.fixture(scope="module")
def projects(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    roots = {}
    for code in _LOCALES:
        roots[code] = tmp_path_factory.mktemp(f"structure-{code}")
        _write_project(roots[code], code)
    return roots


@functools.cache
def _build(root: Path, template: str) -> Path:
    slug = template.replace("/", "-")
    (root / "profiles" / f"{slug}.yaml").write_text(
        f"template: {template}\noutput_filename: {slug}\n"
    )
    result = builder.build_project(root, output_dir=root / "dist", profile_name=slug)
    assert result.pdf_path is not None
    return result.pdf_path


@functools.cache
def _pages(pdf: Path) -> list[Any]:
    from pdfminer.high_level import extract_pages

    return list(extract_pages(str(pdf)))


def _walk(node: Any, kind: type) -> Iterator[Any]:
    if isinstance(node, kind):
        yield node
    elif hasattr(node, "__iter__"):
        for child in node:
            yield from _walk(child, kind)


def _lines(pdf: Path) -> list[tuple[str, float]]:
    """Every painted line with its largest glyph size, in points."""
    from pdfminer.layout import LTChar, LTTextLine

    return [
        (line.get_text().strip(), max(c.size for c in _walk(list(line), LTChar)))
        for page in _pages(pdf)
        for line in _walk(page, LTTextLine)
        if line.get_text().strip()
    ]


def _section_titles(code: str) -> dict[str, str]:
    pack, _ = locale.load_pack(code)
    return {k: pack.section_titles[k] for k in [*_FLAT_SECTIONS, *_ENTRY_TITLES]}


@pytest.mark.parametrize("engine", _ENGINES)
@pytest.mark.parametrize("template", _TEMPLATES)
def test_no_bullet_is_separated_from_its_text(
    projects: dict[str, Path], template: str, engine: str
) -> None:
    """A marker on a line of its own is a list the reader has to guess at."""
    text = extract_mod.extract(_build(projects["en"], template), engine).text
    # The structure reader prints every tagged run on a line of its own, so its line
    # breaks say nothing here; the count below still requires marker, then text.
    if engine != extract_mod.STRUCTURE:
        lone = re.findall(r"^\s*•\s*$", text, re.MULTILINE)
        assert not lone, f"{template}/{engine}: {len(lone)} bullet(s) detached"
    # Absence alone would pass a template that stopped painting bullets.
    want = 3 * len(_ENTRY_TITLES["work"]) + len(_ENTRY_TITLES["projects"])
    attached = re.findall(r"•\s*(?:WORKTITLE|PROJECT)\dB\d", text)
    assert len(attached) == want, f"{template}/{engine}: {len(attached)} of {want} attached"


@pytest.mark.parametrize("template", _TEMPLATES)
def test_a_wrapped_bullet_aligns_under_its_own_text(
    projects: dict[str, Path], template: str
) -> None:
    """The second line starts where the first line's words do, not under the marker."""
    from pdfminer.layout import LTChar, LTTextLine

    page = _pages(_build(projects["en"], template))[0]
    lines = sorted(_walk(page, LTTextLine), key=lambda ln: -ln.y1)
    first = next(ln for ln in lines if "WORKTITLE0B0" in ln.get_text())
    column = [ln for ln in lines if ln.y1 < first.y1 - 2 and abs(ln.x0 - first.x0) < 40]
    start = next(c.x0 for c in _walk(list(first), LTChar) if c.get_text() == "W")
    assert abs(column[0].x0 - start) < 1.0, f"{template}: {column[0].x0:.1f} vs {start:.1f}"


@pytest.mark.parametrize("code", _LOCALES)
@pytest.mark.parametrize("template", _TEMPLATES)
def test_every_section_and_entry_is_a_heading(
    projects: dict[str, Path], template: str, code: str
) -> None:
    """Counted, because "at least one H3" passed with half the entry titles as divs."""
    kinds = _struct_kinds(_build(projects[code], template))
    # `sidebar-compact` heads its contact block as well.
    sections = len(_section_titles(code)) + (template == "cv/sidebar-compact")
    assert kinds.count("/H1") == 1
    assert kinds.count("/H2") == sections
    assert kinds.count("/H3") == sum(map(len, _ENTRY_TITLES.values()))


@pytest.mark.parametrize("code", _LOCALES)
@pytest.mark.parametrize("template", _TEMPLATES)
def test_a_section_heading_is_larger_than_the_entries_under_it(
    projects: dict[str, Path], template: str, code: str
) -> None:
    """Software that ignores PDF tags infers rank from size, and so does a reader."""
    lines = _lines(_build(projects[code], template))

    def size_of(wanted: str) -> float:
        # Joined without spaces: a narrow column wraps a long heading.
        for i, (text, size) in enumerate(lines):
            pair = text + (lines[i + 1][0] if i + 1 < len(lines) else "")
            for candidate in (text, pair):
                if candidate.replace(" ", "").upper() == wanted.replace(" ", "").upper():
                    return size
        raise AssertionError(f"{template}: {wanted!r} is not on a line of its own")

    titles = _section_titles(code)
    for section, entries in _ENTRY_TITLES.items():
        heading = size_of(titles[section])
        for entry in entries:
            assert heading > size_of(entry) + 0.1, (
                f"{template}: {titles[section]!r} at {heading:.1f}pt does not outrank {entry!r}"
            )


# Points. The sidebar is a narrow column, and is not a template for a portal.
_SMALLEST_TEXT = {"cv/sidebar-compact": 8.5}


@pytest.mark.parametrize("template", _TEMPLATES)
def test_no_text_is_painted_below_the_size_floor(projects: dict[str, Path], template: str) -> None:
    floor = _SMALLEST_TEXT.get(template, 9.0)
    small = {
        (text[:30], round(size, 1))
        for text, size in _lines(_build(projects["en"], template))
        if size < floor - 0.05
    }
    assert not small, f"{template} paints text below {floor}pt: {sorted(small)[:4]}"


def _luminance(rgb: tuple[float, ...]) -> float:
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


@pytest.mark.skipif(not shutil.which("pdftoppm"), reason="poppler is not installed")
@pytest.mark.parametrize("template", _TEMPLATES)
def test_all_text_meets_the_wcag_aa_contrast_minimum(
    projects: dict[str, Path], template: str, tmp_path: Path
) -> None:
    """4.5:1 against what is visibly behind it, not against an assumed white page.

    The ink comes from the PDF. The ground is the commonest pixel around the line in
    a rasterized page: the filled shapes in the file are no guide, since a border is
    drawn as a larger shape under a clip.
    """
    from pdfminer.layout import LTChar, LTTextLine
    from PIL import Image

    pdf = _build(projects["en"], template)
    subprocess.run(["pdftoppm", "-r", "72", "-png", pdf, tmp_path / "p"], check=True)
    images = [Image.open(p).convert("RGB") for p in sorted(tmp_path.glob("p*.png"))]
    failures: dict[tuple[float, ...], float] = {}
    for page, image in zip(_pages(pdf), images, strict=True):
        for line in _walk(page, LTTextLine):
            if not line.get_text().strip():
                continue
            top, bottom = page.height - line.y1, page.height - line.y0
            region = image.crop((int(line.x0), int(top), int(line.x1) + 1, int(bottom) + 1))
            _, pixel = max(region.getcolors(maxcolors=region.width * region.height))
            ground = _luminance(tuple(c / 255 for c in pixel))
            for ink in {tuple(c.graphicstate.ncolor) for c in _walk(list(line), LTChar)}:
                assert len(ink) == 3, f"{template}: {ink} is not an RGB colour"
                dark, light = sorted((_luminance(ink), ground))
                ratio = (light + 0.05) / (dark + 0.05)
                if ratio < 4.5:
                    failures[ink] = round(ratio, 2)
    assert not failures, f"{template}: ink colours below 4.5:1: {failures}"


# Points, as (width, height).
_PAGE_SIZES = {"a4": (595, 842), "letter": (612, 792)}


@pytest.mark.parametrize("page_size", [None, *_PAGE_SIZES])
@pytest.mark.parametrize("template", renderer.list_templates())
def test_the_project_page_size_reaches_every_template(
    tmp_path: Path, template: str, page_size: str | None
) -> None:
    pypdf = pytest.importorskip("pypdf")
    _write_project(tmp_path, "en")
    if page_size:
        (tmp_path / "cvloom.yaml").write_text(f"pdf:\n  page_size: {page_size}\n")
    box = pypdf.PdfReader(str(_build(tmp_path, template))).pages[0].mediabox
    # A project that sets nothing keeps the A4 pages it has always had.
    assert (round(box.width), round(box.height)) == _PAGE_SIZES[page_size or "a4"]


@pytest.mark.parametrize("template", _TEMPLATES)
def test_every_figure_carries_alternate_text(projects: dict[str, Path], template: str) -> None:
    """PDF/UA rejects a figure without it, and only veraPDF would otherwise notice."""
    pypdf = pytest.importorskip("pypdf")
    reader = pypdf.PdfReader(str(_build(projects["en"], template)))
    figures = [
        node
        for number in range(1, int(reader.trailer["/Size"]))
        if isinstance(node := reader.get_object(number), dict) and node.get("/S") == "/Figure"
    ]
    assert all(figure.get("/Alt") for figure in figures), f"{template}: a figure has no /Alt"
    if template not in ("cv/ats-clean", "cv/academic"):
        assert figures, f"{template} draws contact icons, but none reached the tree"
