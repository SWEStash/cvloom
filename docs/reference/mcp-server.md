# MCP Server

[Back to README](../../README.md)

The [Model Context Protocol (MCP)](https://modelcontextprotocol.io) is an open standard that lets AI assistants interact with external tools and data sources through a structured interface. cvloom ships an MCP server that exposes 17 typed tools, so an LLM can query your CV data, build tailored outputs, create profiles, validate schemas, and run AI-powered analysis, all without leaving the conversation.

## Installation

The MCP server requires the optional `mcp` dependency group. Which command adds
it depends on how you installed cvloom:

```bash
# Installed globally with `uv tool install cvloom` (the default in the README):
uv tool install 'cvloom[mcp]'

# Installed with pipx:
pipx install --force 'cvloom[mcp]'

# Installed with pip, in a venv:
pip install --upgrade 'cvloom[mcp]'

# Working from a git clone (dev checkout, has its own pyproject.toml):
uv sync --extra mcp
```

`uv sync --extra mcp` only works inside a cloned cvloom repo: it reads the
project's own `pyproject.toml`, which isn't present when cvloom was installed
as a packaged tool. Running it elsewhere fails with `No pyproject.toml found`.

> Reinstalling replaces the extras list rather than adding to it. Want both
> MCP and AI features? Install them together: `uv tool install 'cvloom[mcp,ai]'`.
> See the [uv tool docs](https://docs.astral.sh/uv/guides/tools/) for details.

## Starting the server

Run the entry point directly:

```bash
cvloom-mcp
```

The server communicates over stdio using the MCP protocol. You do not interact with it directly: an MCP-aware client (Claude Desktop, Claude Code, etc.) connects to it automatically.

## Client configuration

### Claude Desktop

Add the following to your Claude Desktop configuration file (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "cvloom": {
      "command": "cvloom-mcp",
      "args": []
    }
  }
}
```

To run without installing anything first, use `uvx`. The extra goes in `--from`, not a
separate flag:

```json
{
  "mcpServers": {
    "cvloom": {
      "command": "uvx",
      "args": [
        "--directory", "/absolute/path/to/your-cv-project",
        "--from", "cvloom[mcp]",
        "cvloom-mcp"
      ]
    }
  }
}
```

`--directory` matters here; see [Which project the server operates on](#which-project-the-server-operates-on) below.

### Claude Code

In your project directory, run:

```bash
claude mcp add cvloom -- cvloom-mcp
```

Claude Code starts the server in the directory you ran this from, so it picks up that
project automatically. Add `--scope user` if you want the server available in every
session rather than just this project, but then pin the project explicitly, as below.

### Which project the server operates on

Four sources, narrowest winning:

| Source | How |
|---|---|
| 1. Per-call argument | `project_root` on any tool call |
| 2. Server flag | `cvloom-mcp --project-root /path/to/your-cv-project` |
| 3. Environment | `CVLOOM_PROJECT_ROOT=/path/to/your-cv-project` |
| 4. Current working directory | The fallback: whatever directory the client launched the server in |

The cwd fallback is right for Claude Code started inside a cvloom project, and arbitrary
for Claude Desktop, which has no project notion. Pick whichever of the first three your
client supports:

- **`--project-root`** fills the `"args": []` slot in the config above. Explicit and
  greppable.
- **`CVLOOM_PROJECT_ROOT`** goes in the client's `env` block. This is the one that works
  with the plain `{"command": "cvloom-mcp", "args": []}` config, which has no
  `--directory` equivalent.
- **`uvx --directory /path/to/your-cv-project …`** pins the cwd instead, if you launch
  through `uvx`.
- **Pass `project_root` on every call** and tell the assistant the absolute path once at
  the start of the conversation. Best when you juggle several projects: it overrides all
  of the above per call.

Both server-level mechanisms exist because clients disagree about which they support: some
expose only `env`, some only `args`.

Getting this wrong is worth avoiding: the tools will read a `data/` directory that isn't
yours (usually surfacing as an empty `list_profiles` or a `data/work.yaml not found`
error), and, since `cvloom.yaml` is read from the same root, they will apply another
project's *settings* rather than only its data. `validate_data` and `check_cv` both report
the locale they resolved, so you can confirm which project answered.

## Tool reference

All tools accept an optional `project_root` parameter (string). When omitted, the server resolves the root as described in [Which project the server operates on](#which-project-the-server-operates-on). All tools return JSON strings.

**Every tool that resolves a profile also returns `warnings`**, a list of strings, empty when there are none. These are the non-fatal advisories resolution produced: a data file that is missing, a `select` clause that matched nothing, an overlay whose `match` hit no entry, a locale key falling back to `en`, a work range whose duration could not be computed. Each names a silent failure (the build succeeds and the output is quietly wrong), so an empty list and an absent key must not be read the same way. `diff_profiles` splits them into `warnings_a` / `warnings_b`, since which profile produced a warning is the point of a comparison. The CLI prints these to stderr; until they were returned here an agent had no way to see them at all.

### Core tools (always available)

| Tool | Parameters | Returns | Description |
|------|-----------|---------|-------------|
| `list_profiles` | `project_root?` | Array of profile objects (`name`, `template`, `output_filename`, `select`, `job_context`) | Lists all profiles found in `profiles/*.yaml`. |
| `list_projects` | `project_root?`, `tags?` (string array) | Array of project objects (`name`, `description`, `tags`) | Lists projects from `data/projects/*.yaml`. When `tags` is provided, only projects matching at least one tag are returned. |
| `list_locales` | `project_root?` | Array of locale objects (`code`, `active`, `document_complete`, `inherited_from_en`, `headings_unnamed`, `rules_run`, `rules_total`, `rules_skipped`, `lint_data`) | Lists the locales cvloom ships and how completely each is supported. Two independent axes: the document pack and the linter data. `lint_data: "en fallback"` means a CV in that language is written correctly and then graded by English heuristics. See [Locales](locales.md). |
| `get_section` | `section` (string), `project_root?` | Section data (object or array) | Reads raw YAML for a section. Valid values: `basics`, `skills`, `contact`, and every entry-list section: `work`, `education`, `projects`, `publications`, `certifications`, `awards`, `languages`. |
| `build_cv` | `profile?` (default `"general"`), `public?` (bool), `skip_pdf?` (bool), `project_root?` | `{html_path, pdf_path, words, pages, section_word_counts, warnings}` | Builds the CV for the given profile. Set `public` to use placeholder contact info. |
| `create_profile` | `name` (string), `config` (object), `project_root?` | `{created: path}` or `{error, details}` | Validates `config` against the profile schema and writes it to `profiles/{name}.yaml`. |
| `upsert_project` | `project` (object), `project_root?` | `{written: path}` or `{error, details}` | Validates `project` against the project schema and writes it to `data/projects/{slug}.yaml`. Creates or overwrites. |
| `validate_data` | `project_root?` | `{valid, locale, warnings}`, or `{valid: false, errors: [...]}` when `cvloom.yaml` itself is invalid (no locale resolved yet) | Runs schema validation against `cvloom.yaml` and all data files in the project. Config is checked first: a project whose config is invalid cannot build, so reporting the data as valid would be misleading. `locale` names which project's settings were applied, not inferable from `valid: true` alone. |
| `export_json_resume` | `profile?` (default `"general"`), `public?` (bool, default **true**), `project_root?` | `{document, warnings}`, the JSON Resume document under `document` | Resolves the given profile and exports it in [JSON Resume](https://jsonresume.org) format. **PII fence:** `public` defaults to `true` (email/phone stripped); pass `public=false` to include real contact PII. |
| `check_cv` | `profile?` (default `"general"`), `rule_ids?` (string array), `project_root?` | `{locale, rules_run, rules_total, rules_skipped: [...], findings: [...], warnings}`; each finding has `rule_id`, `category`, `severity`, `section`, `entry`, `message`, `fix_hint` | Runs the writing lint on the resolved profile; each finding carries a `category` (`writing`/`structure`/`ats-parse`). Optionally filter by rule IDs. Findings are wrapped in coverage because not every rule runs in every language: an empty `findings` list under a locale that skipped rules is a weaker result than one under a locale that ran them all. |
| `trim_report` | `profile?` (default `"general"`), `target_pages?` (int, default 3), `project_root?` | `{total_words, estimated_pages, words_to_cut, sections: [...], recommendations: [...], warnings}` | Per-section word count breakdown with actionable trim recommendations. |
| `diff_profiles` | `profile_a` (string), `profile_b` (string), `project_root?` | `{template_a, template_b, sections_only_in_a, sections_only_in_b, entries_only_in_a, entries_only_in_b, word_count_a, word_count_b, highlight_count_a, highlight_count_b, warnings_a, warnings_b}` | Compares two profiles: sections, entries, word counts, and highlight counts. |
| `match_jd` | `jd_text` (string), `profile?` (default `"general"`), `project_root?` | `{coverage, jd_word_count, matched: [...], gaps: [...], top_jd_keywords: [...], warnings}` | Keyword gap analysis comparing CV content against a job description. |

### AI tools (require `--extra ai` and a provider)

| Tool | Parameters | Returns | Description |
|------|-----------|---------|-------------|
| `ai_review_cv` | `profile?` (default `"general"`), `project_root?` | `{overall_band, sections: [...], top_priorities: [...], warnings}` | AI section assessment banded `strong`/`adequate`/`needs work`, with strengths, weaknesses, and improvement suggestions. `overall_band` is the worst section, computed by cvloom. |
| `ai_generate_cover` | `profile?` (default `"general"`), `jd_text` (string), `project_root?`, `body_only?` (default `false`) | `{letter, word_count, key_alignments: [...], context_notes: [...], body_only, warnings}` | AI-generated tailored cover letter from CV and job description text. With `body_only`, `letter` is body paragraphs alone, for a profile's `job_context.notes`: a `cover-letter/*` template renders the greeting, closing and signature itself. |
| `ai_suggest_improvements` | `profile?` (default `"general"`), `role?` (string), `project_root?` | `{suggestions: [...], missing_skills: [...], summary, warnings}` | AI content improvement suggestions for a target role. |
| `ai_align_to_jd` | `profile?` (default `"general"`), `jd_text` (string), `project_root?` | `{alignment_band, narrative, repositioning: [...], tone_gaps: [...], strengths: [...], warnings}` | Qualitative AI analysis of CV-to-JD alignment: tone, framing, and repositioning actions. |

> A provider is `CVLOOM_AI_BASE_URL`, or an `ai.base_url` in the target project's `cvloom.yaml`, resolved against the same `project_root` the tool operates on, so a project that pins its own backend is honoured rather than whatever the server's cwd says. AI tools return `{"error": "...", "project_root": "..."}` instead of raising when none resolves; the root is named because a wrong root is the likely cause.

## Example workflow

Suppose you are tailoring your CV for a new job application. Here is a realistic sequence of tool calls an LLM might make:

1. **Explore what you have.** Call `list_profiles` to see existing profiles and `list_projects` to browse your project catalog.

2. **Create a targeted profile.** Call `create_profile` with a name like `acme-sre` and a config that selects the right template, includes only relevant tags (`["kubernetes", "observability"]`), and sets a `job_context` describing the role.

3. **Check the data.** Call `validate_data` to make sure all YAML files pass schema validation before building.

4. **Build and review.** Call `build_cv` with `profile="acme-sre"` and `skip_pdf=true` for a quick HTML preview. The response includes word counts per section so the LLM can suggest trims if the CV is too long.

5. **Add a missing project.** Call `upsert_project` to add a new project entry, then rebuild.

6. **Run AI analysis.** Call `ai_align_to_jd` with the job description text to get qualitative alignment insights beyond keyword coverage.

7. **Export.** Call `export_json_resume` to produce a JSON Resume file for uploading to job boards. The document is under `document`, so write that rather than the whole response.

Throughout this workflow, the LLM reads your data, validates changes, and builds outputs, all through the MCP server, without requiring you to run any CLI commands manually.

## Data privacy

The MCP server runs on your machine, talks to the connected client over local stdio, and has no telemetry. Your data can still leave the machine in three ways:

- **Through the client.** Whatever a tool returns goes to the connected assistant, and usually on to its model provider.
- **Through the `ai_*` tools**, which send your CV, without email or phone, to the backend you configured.
- **Through web fonts.** Building a PDF with one of the four templates that use them downloads a font from Google Fonts. No CV content is sent.

### Agent-safety guarantees

The server is designed to be a *safe data layer for LLM agents*, with two explicit guarantees:

- **Schema-validated writes.** The mutating tools (`create_profile`, `upsert_project`) validate their input against the JSON Schema **before** writing anything. On failure they return a structured `{"error": "Validation failed", "details": [...]}` and write nothing: a malformed write never lands a partial file.
- **PII fence.** Read/analysis tools (`check_cv`, `trim_report`, `diff_profiles`, `match_jd`, `export_json_resume`, and the `ai_*` tools) resolve in **public mode**, so the agent never sees your email or phone. The only ways to surface real contact PII are `get_section("contact")`, a deliberate, named read, and `export_json_resume(public=false)`, an explicit opt-out. Both require the caller to ask for it on purpose.
