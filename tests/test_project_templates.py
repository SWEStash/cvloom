"""A project's own `templates/` directory, searched before the packaged one."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from jinja2.exceptions import SecurityError

from cvloom import builder, mcp_server, renderer
from cvloom.ai.analysis import _template_line
from cvloom.cli import cli

_MINE = """{% extends "base.html.j2" %}
{% block body %}<h1>MINE {{ contact.name }}</h1>{% endblock %}
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("data", "profiles", "private", "templates/cv"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "data" / "basics.yaml").write_text("headline: Engineer\nsummary: Builds things.\n")
    (tmp_path / "private" / "contact.yaml").write_text("name: Jane Smith\n")
    (tmp_path / "profiles" / "general.yaml").write_text("template: cv/mine\n")
    (tmp_path / "templates" / "cv" / "mine.html.j2").write_text(_MINE)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _override_ats_clean(project: Path) -> None:
    (project / "templates" / "cv" / "ats-clean.html.j2").write_text(_MINE)


def test_project_template_builds_and_extends_the_packaged_base(project: Path) -> None:
    result = builder.build_project(project, skip_pdf=True)
    assert "MINE Jane Smith" in result.html
    assert "--page-width" in result.html  # comes from the packaged base


def test_project_template_replaces_the_built_in_of_the_same_name(project: Path) -> None:
    _override_ats_clean(project)
    result = builder.build_project(project, template_override="cv/ats-clean", skip_pdf=True)
    assert "MINE Jane Smith" in result.html


def test_built_in_templates_still_resolve_beside_project_ones(project: Path) -> None:
    result = builder.build_project(project, template_override="cv/ats-clean", skip_pdf=True)
    assert "MINE" not in result.html
    assert result.resolved.template_is_packaged


def test_project_without_a_templates_directory_is_fine(project: Path) -> None:
    (project / "templates" / "cv" / "mine.html.j2").unlink()
    (project / "templates" / "cv").rmdir()
    (project / "templates").rmdir()
    builder.build_project(project, template_override="cv/ats-clean", skip_pdf=True)


def test_unknown_template_error_lists_project_templates(project: Path) -> None:
    with pytest.raises(builder.ResolveError, match="cv/mine"):
        builder.resolve_project(project, template_override="cv/nope")


def test_template_name_cannot_leave_the_templates_directory(project: Path) -> None:
    (project / "outside.html.j2").write_text(_MINE)
    with pytest.raises(builder.ResolveError, match="not found"):
        builder.resolve_project(project, template_override="../outside")


@pytest.mark.parametrize("name", ["cv/ats-clean", "cv/ats-clean.html.j2"])
def test_replaced_built_in_is_not_packaged(project: Path, name: str) -> None:
    assert renderer.is_packaged(name, project / "templates")
    _override_ats_clean(project)
    assert not renderer.is_packaged(name, project / "templates")


def test_replacing_the_base_unrates_every_built_in(project: Path) -> None:
    (project / "templates" / "base.html.j2").write_text("{% block body %}{% endblock %}")
    assert not renderer.is_packaged("cv/ats-clean", project / "templates")


def test_replaced_sidebar_does_not_print_the_built_in_caveat(project: Path) -> None:
    args = ["build", "--template", "cv/sidebar-compact", "--skip-pdf"]
    assert "parses with caveats" in CliRunner().invoke(cli, args).output
    (project / "templates" / "cv" / "sidebar-compact.html.j2").write_text(_MINE)
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 0, result.output
    assert "parses with caveats" not in result.output


def test_ai_prompt_does_not_rate_a_replaced_built_in() -> None:
    assert 'rated "safe"' in _template_line("cv/ats-clean", is_packaged=True)
    assert "parse risk unknown" in _template_line("cv/ats-clean", is_packaged=False)


def test_list_templates_shows_project_templates_unrated(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COLUMNS", "200")
    _override_ats_clean(project)
    lines = CliRunner().invoke(cli, ["list-templates"]).output.splitlines()
    mine = next(line for line in lines if "cv/mine" in line)
    replaced = next(line for line in lines if "cv/ats-clean" in line)
    assert "unrated" in mine and "this project" in mine
    assert "unrated" in replaced and "replaces the built-in" in replaced


def test_mcp_build_uses_project_templates(project: Path) -> None:
    result = json.loads(mcp_server.build_cv(skip_pdf=True, project_root=str(project)))
    assert "MINE" in Path(result["html_path"]).read_text()


def test_templates_run_sandboxed(project: Path) -> None:
    """An MCP call can name any project root, so a template is not trusted code."""
    (project / "templates" / "cv" / "mine.html.j2").write_text(
        "{{ ''.__class__.__mro__[1].__subclasses__() }}"
    )
    with pytest.raises(SecurityError):
        builder.build_project(project, skip_pdf=True)


@pytest.mark.parametrize("body", ["<p>\n{{ contact.nope }}", "<p>\n{% if %}"])
def test_broken_template_error_names_the_file_and_line(project: Path, body: str) -> None:
    (project / "templates" / "cv" / "mine.html.j2").write_text(body)
    result = CliRunner().invoke(cli, ["build", "--skip-pdf"])
    assert result.exit_code == 1
    # Compared without whitespace: a long path wraps at the terminal width.
    assert "mine.html.j2,line2" in "".join(result.output.split())
