# Changelog

All notable changes to Dockethand are recorded here, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/) while the project is below 1.0: a minor release can break compatibility, and the entry says so. Pull request numbers are in brackets.

The app was called Foreman through v0.2.1 and was renamed Dockethand in v0.3.0. Entries below v0.3.0 keep the old name because that is what those releases were called.

## [Unreleased]

## [0.4.1] - 2026-12-16

Fixes for a site that uninstalls the app and installs it again, and for the warehouse Dockethand picks when it prepares a purchase order or a material request.

### Fixed

- Uninstalling the app clears the marker that says the default allowlists were added, and the replay setting in site config. Releases up to 0.4.0 left the marker behind, so a site that installed the app again started with empty allowlists. Installing 0.4.1 also clears a marker an older release left (#118).
- Material requests get the same warehouse checks and fallbacks as purchase orders. A line with no warehouse of its own falls back to the company's default warehouse, and a group warehouse, a disabled one or another company's is refused in plain words instead of reaching ERPNext as a validation error (#115).
- A warehouse named in words is looked for among the order's company's warehouses first, so a name two companies share no longer stops the order (#115).
- The reorder note is worked out for the warehouse each line is delivered to, against the reorder level kept for that warehouse (#115).
- A stock transfer whose target would be its own source is refused, and Dockethand asks where the stock goes (#115).

### Added

- A contributing guide, a security policy and this changelog (#114).
- CI uninstalls and reinstalls the app in the stock ERPNext image and fails on anything of Dockethand's left behind, and upgrades a v0.3.1 site by the install guide's steps (#118).

### Upgrading

From 0.4.0: update the app as [docs/install.md](docs/install.md) section 10 describes, run `bench --site <site> migrate` and restart the bench. The demo stack needs only a rebuild.

### Known limits

- `bench update` is not tested with Dockethand; the install guide keeps the app out of it.
- CI upgrades from v0.3.1 only. The step from 0.4.0 was run on the project's own Docker stack, not in CI.
- Nobody has followed the install guide end to end on a production bench.
- Uninstalling keeps the Dockethand User role and who holds it, and leaves Frappe's own MCP server switched off.

## [0.4.0] - 2026-12-15

The first release that installs on an existing ERPNext 16 site without the demo stack. Start with [docs/install.md](docs/install.md).

### Added

- An install guide for a bench that already runs ERPNext 16 (#109).
- Dockethand Settings lists what is still missing before the first question: a model, a key, something Dockethand may read, and people who may use it (#102).
- The usage workspace is created at install, not by the demo seed (#103).
- The security check runs on any site. Off the demo it acts as stand-in users that it creates and rolls back, skips the checks that need the demo data and says so (#112).
- Starter prompts and tool examples are generic on a site without the demo (#92).
- A second site without demo data can run beside the demo in the Docker stack (#96).
- CI installs the app on a fresh site, runs the site checks, and proves `bench get-app` and `install-app` in the stock ERPNext image (#108).

### Fixed

- Questions are answered on the `long` queue when a bench has no `dockethand` queue. Before, they only ran on a bench that declared one (#101).
- A purchase order can name its warehouse, and says when no tax applies (#91).

### Upgrading

From 0.3.1: update the app, run `bench --site <site> migrate` and restart the bench. The demo stack needs only a rebuild.

### Known limits

- The install guide's worker, update and uninstall sections are read from bench's source and have not been followed end to end on a production bench.
- Off the demo site the security check does not cover the prepare-and-sign-off path.

## [0.3.1] - 2026-12-14

### Fixed

- The demo seed makes the same forty purchase orders whatever day it runs. It made 39 to 42 depending on the seed date, so the first order Dockethand drafts was not always PUR-ORD-2026-00041 as the demo script says. Recreate a site seeded with 0.3.0 to pick this up (#85).
- The usage card "People using Dockethand" was cut off at full width. It is now "Dockethand users"; a re-seed renames the existing card (#86).

### Documentation

- All eleven README screenshots were retaken under the new name (#88, #90).
- The demo script has a shorter path that uses the Administrator account only (#82).

### Known limits

- The seeded cost of the Coastal Distribution Centre project and the total of unpaid invoices still vary with the seed date (#87).

## [0.3.0] - 2026-12-14

The app is now called Dockethand. It was Foreman through 0.2.1, and the repository moved from `erpnext-foreman` to `dockethand` (the old address redirects). [ADR 0013](docs/adr/0013-rename-to-dockethand.md) records why.

### Breaking

- There is no upgrade path from 0.2.x. Every doctype, the role, the Desk page, the API and MCP paths, the worker queue, the bench commands and the site config keys carry the new name. Recreate the site.
- In `docker/.env`, `FOREMAN_AUTO_SEED` is now `DOCKETHAND_AUTO_SEED`. The old name is ignored without a warning.
- The default demo user password changed; a value set in `docker/.env` is unaffected.
- The demo site is now `http://dockethand.localhost:8080`, and the commands are `dockethand-seed`, `dockethand-reset`, `dockethand-replay` and `dockethand-import-d365`.

### Changed

- A letter D mark replaces the letter F, in the browser tab, the apps screen, the sidebar and the panel header.

### Known limits

- The README's screenshots still showed the old name; they were retaken in 0.3.1.
- On a site seeded on a Monday the seed makes 42 purchase orders, so the demo's draft order is PUR-ORD-2026-00043 where the demo script says 00041; fixed in 0.3.1.

## [0.2.1] - 2026-12-10

### Security

- Frappe's own MCP server is switched off when Foreman is installed (#64). Frappe 16 ships a generic MCP server that is on by default and offers create, update, delete and call-method tools outside Foreman's allowlists, sign-off and log. Until now only the demo seed turned it off. Foreman now does it once at install and leaves the setting alone afterwards; a forced reinstall runs the step again. A site that had Foreman before this release should switch off System Settings, "Enable MCP", by hand.

### Documentation

- Four new screenshots in the README: the change docket, the heat trace, the full page and the usage workspace (#63).

## [0.2.0] - 2026-12-10

The demo site needs a fresh seed for heat tracking.

### Added

- Full page and resizable drawer (#52). `/desk/foreman` lists your conversations beside the open one; the drawer resizes from 360 to 640 px by mouse or keyboard.
- D365 loaders (#51). `foreman-import-d365 customers|vendors|products` loads Dynamics 365 Finance and Operations data entity exports. A run is a dry run unless `--commit` is given, and the dry run predicts the commit exactly.
- Heat-number traceability (#53). Three beam sections are tracked by heat, with mill, certificate and grade on each batch. The read tool `trace_heat` follows a heat from receipt to work orders, projects and deliveries.
- MCP server (#55). The twelve read tools are served to other clients over Streamable HTTP, as the user whose API key signs in, under the same permissions and audit log as the panel. Off by default; the write tools are not exposed.
- Changing a draft (#60). `propose_draft_changes` changes a draft Foreman prepared, through a new docket showing before and after, and a new sign-off. Nothing is ever submitted.
- Usage and cost (#59). A "Foreman usage" workspace for System Managers shows questions, tool calls, refusals, proposals, tokens and an estimated cost from prices set on Foreman Settings.
- An opt-in browser smoke test that runs in replay mode.

### Fixed

- `/favicon.ico` is answered.

### Known limits

- The D365 loaders cover customers, vendors and released products, and were tested against documented column names and sample files, not a real export.
- Cost is an estimate from prices an administrator enters; the demo runs on a free tier, so its prices are 0.

## [0.1.1] - 2026-12-10

### Fixed

- A reminder is written for each overdue customer, naming the customer, the invoice, the amount, the due date and the days overdue, instead of one generic draft. Totals are shown in the customer's own currency (#46).
- The Tasman Ridge home workspace has the company's mark in the sidebar header and on the apps screen, so it no longer repeats Foreman's mark. The apps screen tile is now titled "Home" (#46).

## [0.1.0] - 2026-12-10

First tagged version of Foreman for ERPNext: an assistant inside ERPNext Desk that answers questions from the ERP's own records and prepares documents for sign-off, with a Docker Compose stack running ERPNext v16.63.0 and six months of demo data for a fictional steel fabrication and construction company.

### Added

- Walking skeleton for the panel (#13), the tool registry, model clients and turn loop (#19), and an OpenAI-compatible client for Gemini (#22).
- Real turns with session doctypes, a store and read tools (#23).
- Seeded company setup and master data (#20), and projects, transactions and story hooks (#24).
- The chat panel with activity, tables and recovery (#26).
- Domain tools for stock, projects, receivables and buying (#30).
- Confirmed writes with sign-off and draft documents (#32).
- A scripted replay for the demo path, and hardening of that path (#38).
- Interface contracts, architecture, D365 mapping, fit-gap and demo script (#7, #12, #36).
- The Frappe app scaffold (#9), CI with lint, tests, title and secret checks (#6), and the Docker Compose stack (#11).

### Fixed

- Server-side PDF downloads (#35).
- The replay switch applies at once, and panel edge states are tidied (#41).
- Seeded documents print with the Tasman Ridge letter head (#43).

### Known limits

- The model runs on a free tier; the full-page view with a conversation list (#29) was not built until 0.2.0.

[Unreleased]: https://github.com/KirkGamo/dockethand/compare/v0.4.1...HEAD
[0.4.1]: https://github.com/KirkGamo/dockethand/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/KirkGamo/dockethand/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/KirkGamo/dockethand/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/KirkGamo/dockethand/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/KirkGamo/dockethand/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/KirkGamo/dockethand/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/KirkGamo/dockethand/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/KirkGamo/dockethand/releases/tag/v0.1.0
