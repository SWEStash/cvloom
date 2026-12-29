# PII Safety Guide

[Back to README](../../README.md)

cvloom is designed so that your name, email, phone number, and address **stay out of version control**.

## How it works

```
cvloom/
├── data/          ← committed: all CV content, PII-free
├── profiles/      ← committed: build configurations
├── private/       ← GITIGNORED: contact.yaml, cover letters
└── dist/          ← GITIGNORED: build output
```

`private/` is the first line of `.gitignore`. The pre-commit hook provides a second layer of protection.

## The two build modes

| Mode | Contact data | When to use |
|---|---|---|
| `cvloom build` (default) | `private/contact.yaml` (real data) | Local builds for applications |
| `cvloom build --public` | `email` and `phone` removed. Name and location stay, unless you set `public_name`. With no `private/contact.yaml`, a placeholder name | CI, GitHub Actions, GitHub Pages |

## Pre-commit hook

Installed by `cvloom init` (refresh it later with `cvloom sync`). Three rules:

1. **Anything staged under `private/` blocks the commit outright.** That directory should be gitignored; staging a file from it is the failure the hook exists to catch.
2. **Added lines are scanned for email addresses and phone numbers.** A match outside `private/` blocks the commit and prints the offending value.
3. **Added lines are scanned for API keys**: `api_key`-style assignments and `sk-` tokens. `cvloom.yaml` is committed, so a key pasted there would be published.

### Why added lines, not whole files

The hook diffs what you are introducing. Re-scanning entire files means every commit touching a file that has always held a placeholder gets blocked, which trains you to reach for `--no-verify` by reflex, the exact habit that eventually lets real PII through.

### Reserved placeholder values

Values reserved for documentation and testing are never real contact data, so the hook allows them:

| Kind | Allowed | Source |
|---|---|---|
| Email | `example.com`, `example.org`, `example.net` | RFC 2606 |
| Email | any `.example`, `.test`, `.invalid` domain | RFC 2606 |
| Email | any `.localhost` domain | RFC 6761 |
| Phone | North American `555` exchange, e.g. `+1 (555) 123-4567` | NANP fiction range |
| Phone | UK Ofcom drama range, e.g. `+44 7700 900123` | Ofcom |

Prefer these in sample data, docs, and tests. A placeholder the hook recognises is better than one you have to bypass.

To bypass anyway:
```bash
git commit --no-verify
```

## GitHub Pages safety

The provided GitHub Actions workflow always uses `--public` mode. Your real contact details are never in `dist/` when building for Pages.

## What to put in private/contact.yaml

```yaml
name: "Jane Smith"
email: "jane@example.com"
phone: "+44 7700 900000"
location: "London, UK"
public_name: "Jane S."   # optional; replaces name in --public builds only
```

Keep `private/cover-letters/` for job-specific prose as well.

## What *not* to put there

Profile links belong in committed `data/basics.yaml` under `links`:

```yaml
links:
  - label: LinkedIn
    url: https://linkedin.com/in/janesmith
  - label: GitHub
    url: https://github.com/janesmith
```

A LinkedIn or GitHub URL is public by definition: it is a page you *want*
found. Filing it under PII costs you real protection and buys none: `--public`
strips only `email` and `phone`, so links kept in `contact.yaml` were never
being hidden anyway. Keeping them in `data/` means a CV built in CI, with no
`private/` directory present, still shows them.

What genuinely needs the private file is the pair that identifies and reaches
you: `email` and `phone`. Those are what `--public` removes and what the
pre-commit hook scans for.
