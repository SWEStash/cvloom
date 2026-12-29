<div align="center">
  <h1>cvloom</h1>
  <p>Keep your CV as one YAML dataset. Build a tailored PDF for every job application from it.</p>

[![PyPI](https://img.shields.io/pypi/v/cvloom)](https://pypi.org/project/cvloom/)
[![CI](https://github.com/SWEStash/cvloom/actions/workflows/build.yml/badge.svg?branch=main)](https://github.com/SWEStash/cvloom/actions/workflows/build.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[Getting started](docs/user/getting-started.md) · [CLI reference](docs/user/cli-reference.md) · [Examples](examples/) · [Changelog](CHANGELOG.md)

</div>

Most CV tools render one document. cvloom manages all the versions you send out. You write each
job, project and skill once, and a small **profile** per application picks what to show and how to
word it. Correct a fact in one place and every version has it on the next build.

It is a local command-line tool. There is no account, your contact details stay out of git, and
the PDFs are tested against the kind of text extraction that applicant tracking systems (ATS) do.

![The same sample CV built with the ats-clean, timeline-clean and executive-dark templates](https://raw.githubusercontent.com/SWEStash/cvloom/main/docs/img/templates.png)

## Install

You need Python 3.11 or later, [uv](https://docs.astral.sh/uv/), and Pango for the PDFs:

```bash
sudo apt install libpango-1.0-0 libpangoft2-1.0-0   # Debian, Ubuntu
brew install pango                                  # macOS
```

```bash
uv tool install cvloom
```

Without Pango you can still build HTML with `--skip-pdf`. DOCX export, the AI commands and the MCP
server are optional extras: `uv tool install 'cvloom[docx,ai,mcp]'`.

## Quick start

```bash
mkdir my-cv && cd my-cv && git init
cvloom init          # sample data, two profiles, and a hook that blocks contact details
cvloom build
```

You should see:

```
✓ HTML  → /home/you/my-cv/dist/cv.html
✓ PDF   → /home/you/my-cv/dist/Your_Name_Resume_general.pdf
```

Now replace the sample content in `data/` and `private/contact.yaml` with your own and build again.
The [getting-started guide](docs/user/getting-started.md) covers each file and command.

To write a CV in Spanish, start with `cvloom init --locale es`. Headings, dates and the writing
checks follow the language. See [Locales](docs/reference/locales.md).

## Tailor it to a job

A profile is a YAML file in `profiles/`. This one keeps the relevant jobs and skills, rewrites the
headline, and picks two bullets from one role:

```yaml
# profiles/backend-role.yaml
template: cv/ats-clean

select:                       # which entries to keep
  work:
    tags: [python, kafka]
  skills:
    categories: [Languages, "Data & Messaging"]

overlays:                     # what to change in them
  basics:
    headline: "Backend Engineer, Data Platforms"
  work:
    - match: {company: "Acme Corp"}
      highlights:
        mode: pick
        items: [microservices, kafka-pipeline]
```

`items` refers to the `id` you give a bullet in `data/work.yaml`. Your data files are not touched. The
[profiles and overlays reference](docs/reference/profiles-and-overlays.md) has every option and a [worked
example](docs/reference/profiles-and-overlays.md#one-dataset-n-applications-a-worked-example) with
two applications built from the same data.

The [`examples/`](examples/) project in this repository has a tailored profile you can try:

```console
$ git clone https://github.com/SWEStash/cvloom && cd cvloom/examples
$ cvloom build --profile example-job --public
$ cvloom diff general example-job
Words: 257 vs 246 (-11)
Highlights: 12 vs 12

$ cvloom match --jd stripe-infra-jd.txt --profile example-job
Coverage: 47% (31 of 66 JD keywords found)
```

## Features

- **Build:** HTML and PDF from one command, `--all` for every profile, A4 or US Letter, and export
  to DOCX, Markdown, plain text and [JSON Resume](https://jsonresume.org).
- **Check the writing:** `cvloom check` runs 25 rules for things like passive voice, missing
  numbers and inconsistent dates. It does not print an "ATS score", and [the docs explain
  why](docs/reference/ats-readiness.md).
- **Compare with a job description:** `cvloom match` lists the keywords your CV lacks.
- **Fit the page:** `cvloom trim` counts words per section and suggests what to cut.
- **See what a parser sees:** `cvloom build --extract-text` reads the finished PDF back and reports
  any word that got lost (needs the `extract` extra).
- **Publish:** `cvloom init` adds an opt-in GitHub Pages workflow. See
  [GitHub Pages setup](docs/user/github-pages-setup.md).

## Templates

An ATS starts by extracting the text from your PDF. The **Parses** column says how well each layout
survives that, measured with five different extraction methods.

| Template | Parses | Best for |
|---|---|---|
| `cv/ats-clean` | ✅ safe | Job portals. Single column, system fonts, no network access. |
| `cv/academic` | ✅ safe | Academic CVs. Education first, serif, no page limit. |
| `cv/modern-single` | ✅ safe | Single column with an aligned skills section. |
| `cv/timeline-clean` | ✅ safe | Minimal, with a timeline beside your experience. |
| `cv/executive-dark` | ✅ safe | Dark header band, job titles first. |
| `cv/sidebar-compact` | ⚠️ caution | Sending to a person. Its two columns can get mixed up when extracted. |

There are also two cover letters (`cover-letter/standard`, `cover-letter/brief`) and a one-page
project summary (`project-summary/card`). `cvloom list-templates` prints the details, and
`cvloom build` warns when a CV template is not rated safe. To add your own, save it in the project's
`templates/` directory: see [Custom templates](docs/dev/custom-templates.md).

## AI commands (optional)

`cvloom ai` works with any OpenAI-compatible backend, including a local model through
[Ollama](https://ollama.com):

| Command | What it does |
|---|---|
| `cvloom ai review` | Rates each section and lists the three most useful improvements |
| `cvloom ai suggest` | Proposes new bullets, rewordings and removals for a role |
| `cvloom ai align` | Compares your CV's tone and framing with a job description |
| `cvloom ai cover` | Drafts a cover letter from your CV and a job description |

They only suggest: your data files are never edited. See [AI features](docs/user/ai-features.md)
for setup.

## MCP server (optional)

`cvloom-mcp` lets Claude and other MCP clients read your data, create profiles and build CVs
through 17 tools. To add it to Claude Code from your project directory:

```bash
uv tool install 'cvloom[mcp]'
claude mcp add cvloom -- cvloom-mcp
```

Changes to your files are validated before they are saved. See
[MCP server](docs/reference/mcp-server.md) for the tool list and other clients.

## Privacy

- **Contact details live in `private/contact.yaml`**, which is gitignored. A pre-commit hook blocks
  commits that add email addresses, phone numbers or API keys.
- **`--public` builds leave out your email and phone.** Your name and location stay, unless you set
  a `public_name`.
- **cvloom has no server and no telemetry.** Two things use the network: the AI commands send your
  CV, without email or phone, to the backend you configure, and four templates download a web font
  from Google Fonts. `cv/ats-clean` and `cv/academic` download nothing.

An AI assistant connected through MCP sees whatever its tools return. [PII
safety](docs/user/pii-safety.md) and the [MCP safety notes](docs/reference/mcp-server.md) describe
the limits.

## Directory structure

What `cvloom init` creates:

```
my-cv/
├── cvloom.yaml          # project settings: language, page size, AI backend
├── data/                # your CV content, committed
│   ├── basics.yaml      # headline, summary, links
│   ├── work.yaml
│   ├── education.yaml
│   ├── skills.yaml
│   └── projects/        # one file per project
├── profiles/            # one file per CV version, committed
├── private/             # contact details and cover letters, gitignored
├── dist/                # build output, gitignored
├── templates/           # your own templates (optional)
└── .github/workflows/   # publish-cv.yml, for GitHub Pages
```

Publications, certifications, awards and languages are optional files in `data/`. The [user
guide](docs/user/user-guide.md) documents every field.

## Upgrade

```bash
uv tool upgrade cvloom
cvloom sync            # run in your project; reports outdated files, --force updates them
```

See [Keeping your instance updated](docs/user/keeping-updated.md).

## Documentation

**Using cvloom**

- [Getting started](docs/user/getting-started.md): a tutorial that goes through every feature
- [User guide](docs/user/user-guide.md): data files, profiles, templates, exports, settings
- [CLI reference](docs/user/cli-reference.md): every command and flag
- [AI features](docs/user/ai-features.md): backends and commands
- [PII safety](docs/user/pii-safety.md): how contact details are kept out of git
- [GitHub Pages setup](docs/user/github-pages-setup.md): publishing a public CV
- [Keeping your instance updated](docs/user/keeping-updated.md): upgrading a project

**Reference**

- [Profiles and overlays](docs/reference/profiles-and-overlays.md): selecting and patching content
- [Writing lint rules](docs/reference/ats-linter-rules.md): all 25 rules, with examples
- [ATS-readiness](docs/reference/ats-readiness.md): what is measured, and what cannot be
- [Locales](docs/reference/locales.md): writing a CV in another language
- [MCP server](docs/reference/mcp-server.md): setup and tools

**Developing cvloom**

- [Architecture](docs/dev/architecture.md): the build pipeline and modules
- [Custom templates](docs/dev/custom-templates.md): writing a template
- [Releasing](docs/dev/releasing.md): the release checklist

## Contributing

Bug reports, templates and lint rules are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) covers setup
and scope. Please report security problems privately, as described in [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
