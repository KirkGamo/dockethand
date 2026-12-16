# Contributing to Dockethand

Thanks for taking an interest. This guide covers how to run the project, what a good change looks like and what the checks expect. For the design, start with [docs/architecture.md](docs/architecture.md) and [docs/contracts.md](docs/contracts.md).

To report a security problem, do not open an issue. Follow [SECURITY.md](SECURITY.md).

## Run it

You need Docker Desktop (or Docker Engine) with Compose v2.23 or later, about 8 GB of free disk and port 8080 free. The [quick start](README.md#quick-start) has the steps; in short:

```
cp docker/.env.example docker/.env     # then set GEMINI_API_KEY in docker/.env
docker compose -f docker/compose.yaml up -d --build
```

Open http://dockethand.localhost:8080 (use that address, not `localhost`). The code and assets are baked into the image, so rebuild with the same `up -d --build` after each change; a restart serves the old code. Re-seeding, resetting, replay mode (no model calls) and the other stack commands are in [docker/README.md](docker/README.md). Do not run `docker compose down -v` unless you mean to delete the demo site.

Keep keys in `docker/.env`, which git ignores. Never commit a secret, and never paste one into an issue or a pull request.

## Run the checks

Run these from the repository root before you push.

| What                    | Command                                                                    |
| ----------------------- | -------------------------------------------------------------------------- |
| Lint                    | `uvx ruff@0.17.6 check . && uvx ruff@0.17.6 format --check .`              |
| Unit tests              | `uv run --python 3.14 --with pytest==9.2.0 pytest -q`                      |
| Panel tests             | `node --test "tests/js/*.test.mjs"`                                        |
| JS, Vue, SCSS, Markdown | `npx --yes prettier@3.10.2 --check <files>`                                |
| Security                | `bench --site dockethand.localhost execute dockethand.checks.security.run` |

Run `bench` inside the container: `docker compose -f docker/compose.yaml exec -T backend bench ...`. The unit tests leave a `.venv` and `uv.lock` behind; delete them. [pre-commit](https://pre-commit.com) is configured in `.pre-commit-config.yaml`; run `pre-commit install` once and it runs Ruff, Prettier (on `dockethand/public` and `.github`) and the file checks on each commit.

The security check must exit 0 and end with "150 of 150" or more checks passed. Run it for any change that touches tools, the API, the store or doctype permissions. A new check goes in `dockethand/checks/security.py`, marked as needing the demo data or not, and the two floors in `.github/workflows/site.yml` go up with it.

## Where tests go

Unit tests live in `tests/` and run without Frappe. That is why `dockethand/agent/` imports nothing from `frappe`: keep it that way so the turn loop stays testable. Panel modules are tested under `tests/js/`. `tests/live/` calls real model providers and runs only when you name it; `tests/smoke/` drives the panel in a browser against a running site in replay mode. Give every behaviour you add or change a test, and write the failing test first for a bug fix.

## Branches, commits and pull requests

- Work on a branch named for the change: `feat/...`, `fix/...`, `docs/...`, `chore/...`, `test/...`, `ci/...` or `build/...`. Do not commit to `main`.
- Use [Conventional Commits](https://www.conventionalcommits.org): `type(scope): subject`, imperative, lower case, no trailing period, at most 72 characters. The types are feat, fix, docs, style, refactor, perf, test, build, ci, chore and revert. CI checks the pull request title against these rules; nothing in the repository checks local commit messages.
- Pull requests are squash-merged, so the pull request title becomes the commit on `main`. It must be a valid Conventional Commit, and CI checks it.
- Fill in the [pull request template](.github/pull_request_template.md): what changed, why, how you tested it, and `Closes #n` for the issue. For a change to the panel, tick the UI checklist.
- Keep a pull request to one change. Say so plainly in the body if something is untested.

## What CI runs

- `ci.yml` runs Ruff, Prettier on the panel and fixtures, the unit tests (Python and node) and a secret scan; `pr-title.yml` checks the pull request title. Neither makes model calls.
- `site.yml`, "Site checks", builds a fresh seeded site and runs the security check, the replay rehearsal of the demo prompts, the browser smoke test, a second site without demo data, and a `bench get-app` install in the stock ERPNext image. It takes about 8 minutes, needs no secrets and makes no model calls. It runs only when the app, the Docker stack, the live or smoke tests, or the workflow itself change.

## Rules that matter

- **No edits to Frappe or ERPNext.** Customisations ship in this app as fixtures, hooks and doctypes. Frappe v16 differs from older versions, so check the installed source before relying on an API.
- **Frappe ORM only in tools.** No raw SQL in `dockethand/tools/`. Reads and writes run as the signed-in user with ERPNext's permission checks.
- **Write tools prepare proposals only.** Nothing Dockethand does submits, cancels, deletes, pays or sends email.
- **Wrap user-facing strings** in `_()` (Python) or `__()` (JavaScript). Write them in sentence case, with plain verbs and no exclamation marks, in New Zealand English.
- **Text fields on Dockethand's log doctypes are `Code` with `ignore_xss_filter`.** Do not add Long Text, Small Text or JSON fields that hold user or model text: Desk renders them as raw HTML in Report view.
- **UI follows the design tokens.** Use the Espresso design tokens, not literal colours. The four brand colours are the only literal hex values allowed.
- **Python style:** type hints on public functions, docstrings where the reason is not obvious, no dead or commented-out code. Comments explain why, not what.

## Licence

By contributing you agree that your work is released under the project's licence, the [GNU General Public Licence v3](LICENSE).
