# Running Dockethand locally

The Compose stack runs ERPNext v16.63.0 with the `dockethand` app baked into a local image (`dockethand-erpnext:dev`). It creates one site, `dockethand.localhost`, with ERPNext and Dockethand installed, and serves it at http://dockethand.localhost:8080. Browsers resolve `*.localhost` to your own machine, so no hosts entry is needed.

Use that address, not `localhost:8080`: Desk loads at both, but live updates only connect when the address matches the site name. The stack can also serve a second site beside the demo site; see [A second site](#a-second-site).

To install Dockethand on an ERPNext site you already run, without this stack, see [docs/install.md](../docs/install.md).

Run every command below from the repository root in PowerShell. Compose reads `docker/.env` if it exists.

## Prerequisites

- Docker Desktop with the WSL 2 backend and Compose v2.23 or later
- About 8 GB of free disk space and 4 GB of memory for Docker
- Port 8080 free on the host

## Configure

Copy the example environment file and add your Gemini API key from Google AI Studio; Gemini is Dockethand's default provider and the free tier is enough for the demo. The Administrator and database passwords default to `admin` and are only applied when the site and database are first created. The demo users' password, `DEMO_USER_PASSWORD`, is applied when the seed creates them. Those defaults are for a local demo; set your own before sharing or hosting the stack.

```powershell
Copy-Item docker/.env.example docker/.env
```

Set `GEMINI_API_KEY`. `ANTHROPIC_API_KEY` is optional: it is used only if the provider in Dockethand Settings is switched to `anthropic`. Compose passes both keys only to the backend and to `queue-dockethand`, the worker that runs Dockethand's turns on their own `dockethand` queue so an answer never waits behind ERPNext's long jobs; the other two workers never see them.

The stack also starts without `docker/.env`; Dockethand then has no model key and says so when asked a question. If you keep the env file somewhere else, pass it by path on every command, for example `docker compose --env-file path/to/.env -f docker/compose.yaml up -d --build`; variables the file does not set keep their defaults.

The site is published on 127.0.0.1 only, so other machines on your network cannot reach it.

A variable set in your shell wins over `docker/.env`. If `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` is already set in the terminal you run Compose from, that key is the one the stack uses.

## First start

```powershell
docker compose -f docker/compose.yaml up -d --build
```

This builds the image, starts MariaDB and Redis, creates the site, seeds the demo data (see [Demo data](#demo-data)), then starts the web, realtime and worker services. Expect about six minutes, about three and a half of them for the seed, on a machine that already has the base images, longer if Docker has to pull them first. The command returns once the site is ready.

Open http://dockethand.localhost:8080 and sign in as `Administrator` with the `ADMIN_PASSWORD` value (default `admin`), or as one of the [demo users](#demo-users).

Check that every service is up:

```powershell
docker compose -f docker/compose.yaml ps -a
```

`configurator`, `create-site` and `migrate-other-sites` are one-off jobs and should show `Exited (0)`; the rest should be `Up`.

## Demo data

On the first start, `create-site` runs the seed for the fictional company Tasman Ridge Structures Ltd (abbreviation TRS). It completes ERPNext's setup wizard (New Zealand, NZD, the New Zealand chart of accounts, fiscal years from 1 April), sets the site to Pacific/Auckland time, dd-mm-yyyy dates and Monday weeks, and creates:

- GST 15% sales and purchase templates (`NZ GST 15% - TRS`), and the cost centres Fabrication, Construction and Overheads (ERPNext's "Main" is renamed to Overheads, which is the company default)
- invoice totals to the cent, with no separate rounded total
- a workshop calendar of weekends (`TRS Workshop Calendar`), used by the company and the workstations
- the warehouses Raw Steel Yard, Fabrication WIP, Finished Goods and Consumables Store (all ending ` - TRS`)
- 46 items with lead times: steel sections such as `310UB40`, plate, purlins and girts, fasteners such as `FAS-M20-60`, paint, consumables, fabricated assemblies such as the `PF-18` portal frame, and services
- workstations, operations and a submitted default BOM for each of the eight assemblies
- 8 suppliers and 8 customers with addresses, contacts, payment terms, supplier links and supplier prices
- opening stock dated about six months ago, with some `310UB40` already cut and on the workshop floor
- four demo users
- five projects with tasks, estimates and site stores: Te Rapa Cold Store (complete), Coastal Distribution Centre (late and over budget), Harbour Warehouse (late, on budget), Whakatane Library Mezzanine and Petone Trade Showroom (just started)
- about six months of trading dated back from the day of the seed: quotations (some lost, some open), 25 sales orders, work orders with job cards and stock entries, delivery notes, sales invoices, 40 purchase orders with receipts and invoices, payments in and out, and weekly timesheets, all with GST and the project and cost centre set
- an opening bank balance, monthly wages and overheads paid by journal, and two-monthly GST returns paid to Inland Revenue, so the profit and loss and the bank read like a small fabricator's
- universal beams and columns bought in 12 m lengths (purchase unit `Length`), so a material request asks for whole lengths
- the Tasman Ridge wordmark in the navbar and on the login page, a default letter head that every seeded document prints with, and a "Tasman Ridge" home workspace. Every demo user lands on it after signing in, and each sees the number cards and charts their roles can read: work orders to finish, items below reorder level and purchase orders awaiting goods for everyone; overdue purchase orders for the supervisor and buyer too; projects at risk and overdue tasks for the project manager; overdue receivables for the managing director. An "Ask Dockethand" block shows the user's starter prompts and opens the panel, and the shortcuts match the sidebar. `/desk` opens Frappe's apps screen, which Frappe 16 cannot skip; its Home tile (Dockethand's app, shown as Home with the company's mark on a seeded site) opens the workspace. The sidebar lists the workspace and the documents the business uses daily, and only System Managers see the assistant's own records

The last seed step checks the story the demo prompts rely on and fails the seed if any part is missing: three invoices more than 30 days overdue, `FAS-M20-60` at about 300 against its reorder level of 500, the Harbour order for 20 `PF-18` frames waiting on `410UB54`, `360UB45` and `FAS-M20-60`, Pacific Fasteners' latest bolt price above the standard one, and three or four purchase orders due this week. The history takes about two and a half minutes of the seed.

The seed runs only when the site has no snapshot yet (see below), so later starts skip it. To start without demo data, set `DOCKETHAND_AUTO_SEED=0` in `docker/.env` before the first start. A failed seed stops the stack like a failed migration; read the reason with `docker compose -f docker/compose.yaml logs create-site`.

### Demo users

Every demo user signs in with the `DEMO_USER_PASSWORD` value from `docker/.env` (see `docker/.env.example` for the default). All four have the Dockethand User role.

| User                               | Email                                   | Roles                                                                                                                          |
| ---------------------------------- | --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| Andrew Mackay, managing director   | `andrew.mackay@tasmanridge.example.com` | System Manager and the manager and user roles for accounts, selling, buying, stock, items, manufacturing, projects and quality |
| Kiri Hemara, project manager       | `kiri.hemara@tasmanridge.example.com`   | Projects Manager, Projects User, Sales User, Purchase User, Stock User, Manufacturing User                                     |
| Priya Sharma, purchasing officer   | `priya.sharma@tasmanridge.example.com`  | Purchase Manager, Purchase User, Purchase Master Manager, Stock User, Item Manager                                             |
| Sione Tupou, shop floor supervisor | `sione.tupou@tasmanridge.example.com`   | Manufacturing User, Stock User only; the Accounts, Selling, Buying and CRM modules are hidden                                  |

### Seeding by hand

The seed is safe to run again: it creates only what is missing and says "Nothing to do" when everything is in place.

```powershell
docker compose -f docker/compose.yaml exec backend bench --site dockethand.localhost dockethand-seed
```

`bench --site dockethand.localhost execute dockethand.demo.seed.run` does the same. Add `--snapshot` to `dockethand-seed` to take a fresh snapshot even when nothing changed.

A site that already has a snapshot does not seed again on `up`, so seed steps added by a later change only run when you run `dockethand-seed` by hand, once (it then takes a new snapshot).

Dockethand's writes are opt-in. `bench migrate` never lets Dockethand propose documents; the seed step "Let Dockethand draft documents" turns on `allow_create` for purchase orders, quotations, material requests, tasks and comments in Dockethand Settings, on new sites and on existing ones when you run `dockethand-seed` by hand. Each proposal still needs the user's sign-off and their own ERPNext permission. Untick the rows in Dockethand Settings to make Dockethand read-only again.

The history is dated back from the day the seed runs, and it is one step that is skipped once any sales order exists. If a seed fails after the history step has committed and you run it again on a later day, the later steps see a history dated from the earlier day; start again from a fresh volume instead (see [Full reset](#full-reset)). Dates such as "overdue by more than 30 days" and "due this week" are worked out on the day of the seed, so seed on the day of the demo rather than the evening before.

### Resetting to the seeded state

After a seed that changed something, the seed saves a database snapshot to `sites/dockethand.localhost/private/dockethand-snapshot/seeded.sql.gz`, with a list of the tables it holds beside it, on the `sites` volume, so it survives restarts and rebuilds. To throw away everything done since, for example before a rehearsal:

```powershell
docker compose -f docker/compose.yaml exec backend bench --site dockethand.localhost dockethand-reset
```

It shows how old the snapshot is (and warns when it is more than seven days old, because the story dates such as overdue invoices drift), then asks for confirmation; add `--yes` to skip the question, which non-interactive runs (`exec -T`, scripts) need. It restores the snapshot, empties any table created after it, then migrates in case the code changed since the snapshot was taken. This takes about 30 seconds; if the code has not changed, `dockethand-reset --skip-migrate` takes about 15 seconds. Everyone is signed out; sign in again afterwards.

The reset replaces the whole database, so it only runs on a site that `create-site` marked as the demo site (`dockethand_demo_site` in its site config) and that has the Tasman Ridge company. If a reset is interrupted, run it again: it starts from the snapshot each time.

### Replay mode

Replay answers the ten demo prompts without a model, for a demo with no network or no quota left. The tools still run against the site, so every figure is today's; only the model's words come from a committed script, `dockethand/demo/data/replay.json`.

```powershell
docker compose -f docker/compose.yaml exec backend bench --site dockethand.localhost dockethand-replay on
docker compose -f docker/compose.yaml exec backend bench --site dockethand.localhost dockethand-replay status
docker compose -f docker/compose.yaml exec backend bench --site dockethand.localhost dockethand-replay off
```

`on` sets the site config key `dockethand_replay`; `off` removes it, and says so without changing anything if replay was not on. Replay never changes Dockethand Settings: while the key is set, new conversations use the script whatever provider the settings name, so restoring the snapshot with `dockethand-reset` or taking a new one with `dockethand-seed --snapshot` leaves replay as it was. `status` reports the key and the provider in Dockethand Settings, and warns when the settings name the `scripted` provider, which would leave Dockethand on the built-in scripted replies after replay is off. The switch applies to the very next message in every process: Dockethand reads the key from `site_config.json` on each message rather than from the copy each process keeps for a minute, and the provider and model are decided once, when the message is accepted, and passed to the worker that runs it. The key lives in a file, so a Redis restart does not change it, and `dockethand-reset` (which restores the database only) leaves it as it was. A conversation already open when replay is turned on or off ends at its next message with a prompt to start a new one.

Questions are matched loosely: case, punctuation and small wording changes do not matter. Every number and code must be the one in the script, so "Order 500 M20 bolts" or "Order 2,000 M24 bolts" is not answered as the 2,000 M20 bolt order. Each prompt also needs its own words: the customer for the quotation, the Harbour project for the material request, and "owes us" with "more than" for the receivables. A question that says not to do something or to undo it ("don't", "cancel", "delete", "instead of") is never matched. Anything else gets a short answer suggesting those of the user's own starter prompts that the script answers. To rehearse Stop, slow the answers down with a site config key, and remove it afterwards: `bench --site dockethand.localhost set-config -p dockethand_replay_pause_ms 800` (milliseconds between every three words).

The material request (prompt 5) takes its lines from the shortage check (prompt 4) earlier in the same conversation. Asked without one, it answers that it needs the shortages first and suggests prompt 4.

Nothing in the panel says an answer was replayed, because the audience can see the panel. The operator can: `dockethand-replay status` says whether it is on, and each replayed question is logged with the script entry it matched, the user who asked and the first 120 characters of the question:

```powershell
docker compose -f docker/compose.yaml exec backend tail -f logs/dockethand.log
```

### Rehearsing the demo

`tests/live/rehearse.py` asks the ten prompts over HTTP as the right users, signs off each proposal and discards the draft (the order from prompt 6 only once prompt 10 has changed it), and writes a Markdown transcript with each answer, its tool calls, the model requests it used, its latency and a pass or fail against simple expectations. CI runs it in replay mode only (see [Checks in CI](#checks-in-ci)). With replay off it spends model quota (about 20 requests, two per prompt; a live run of prompts 6 and 10 alone used 4); with replay on it spends none.

```powershell
Get-Content tests/live/rehearse.py | docker compose -f docker/compose.yaml exec -T backend env/bin/python - --out /tmp/rehearsal.md --mode live
docker compose -f docker/compose.yaml cp backend:/tmp/rehearsal.md rehearsal.md
```

### Smoke test in a browser

`tests/smoke/smoke.mjs` drives the panel in a real browser against the running site: it signs in as the shop floor supervisor, opens the panel with Ctrl+J, asks demo prompt 1 and checks the 310UB40 figures, opens a record chip, checks the supervisor is refused the overdue receivables, then signs in as the project manager, asks prompts 4 and 5, discards the material request proposal and checks no material request was saved, and finds the conversation on the full page. Any console error or uncaught exception fails it. It prints one PASS or FAIL line per step, stops at the first failure and exits 1; a passing run takes well under two minutes.

It runs in replay mode and makes no model call. It turns replay on for the run and back off afterwards if it was off. It uses an installed Chrome, or Edge if there is no Chrome (set `DOCKETHAND_SMOKE_BROWSER` to pick one), and downloads no browser. The demo users' password is read from `DEMO_USER_PASSWORD` if set, otherwise from the backend container, and is never printed. CI runs it too (see [Checks in CI](#checks-in-ci)).

```powershell
cd tests/smoke
npm ci
node smoke.mjs
```

Set `HEADED=1` to watch it, or `DOCKETHAND_URL` for a site at another address.

### Checks in CI

The "Site checks" workflow (`.github/workflows/site.yml`) runs on every pull request and every push to `main` that changes the app, the stack, the rehearsal, the smoke test or the workflow, and can be started by hand from the Actions tab. It has no secrets and makes no model call: the job has no model keys, and everything that asks Dockethand a question runs in replay mode. Its first job, "Fresh site", on a GitHub-hosted Ubuntu runner:

1. writes `docker/.env` from `docker/.env.example` with throwaway passwords made for the run and masked in the log, and the model keys empty;
2. builds the image and runs `up -d`, which creates and seeds the demo site from nothing; if `create-site` fails or takes more than 20 minutes, the job prints its log and stops;
3. runs the security check on the demo site and requires it to exit 0 with no FAIL line and a last line saying every check passed and none was skipped, with at least as many checks as `DEMO_SITE_SECURITY_CHECKS` in the workflow (150 today; it is raised when checks are added, so a run that shrinks fails);
4. runs the replay rehearsal of the ten demo prompts (replay on, then off again) and fails if any prompt fails; the transcript is kept as the `site-checks` artifact;
5. runs the browser smoke test with the runner's Chrome; its output is kept in the same artifact;
6. checks that no turn on the demo site was answered by a model and that some were replayed;
7. adds `plain.localhost` with `extra-site add`, checks that Dockethand is installed there, that the "Dockethand usage" workspace and the Dockethand User role exist, that Dockethand Settings has its defaults, that Frappe's own MCP server is off and that the Settings form's list of missing pieces can be read, then runs the security check on that site, which must exit 0 with no FAIL line and every check that ran passed: at least `PLAIN_SITE_SECURITY_CHECKS` of them (89 today), and those run and those skipped together at least `DEMO_SITE_SECURITY_CHECKS`, so a check cannot disappear or move into the skipped ones unnoticed;
8. always prints `ps -a`, prints the last 150 lines of every service's log when a step failed, copies the bench's `logs/` folder and every service's output into the artifact with the run's passwords replaced by their names, and removes the stack with `down -v` (the runner is thrown away anyway).

The second job, "bench get-app and uninstall", proves the install guide's route on the stock `frappe/erpnext:v16.63.0` image with MariaDB and Redis beside it: `bench get-app` from the checked-out commit (not from GitHub, so the change under test is what gets installed), `bench new-site` with ERPNext, then `bench --site <site> install-app dockethand`, and checks that the app is listed, its assets are built, the usage workspace and the Dockethand User role exist, Dockethand Settings has a provider and record types to read, and Frappe's own MCP server is off. It then stores a stand-in API key, gives a user the role and switches replay on, prints what of Dockethand's is on the site, and checks that `uninstall-app --dry-run` changes nothing; uninstalls the app and fails if anything of Dockethand's is left but the role, its holders, Frappe's MCP setting and Frappe's Version and Deleted Document records (the list covers doctypes and tables, settings values and stored passwords, the workspace, cards and charts, custom fields, site defaults and site config keys, scheduled jobs, files, custom permissions, comments, the Desktop Icon rows (the job switches the site to the icon grid so Frappe stores them) and Desk's sidebar rows; it prints the whole list either way); leaves an allowlists marker as releases up to v0.4.0 did, installs it again and checks the site starts as a first install does (the default provider, the default allowlists, no API key, replay off); then uninstalls it, runs `bench remove-app`, checks the app is gone from the bench, and gets and installs it once more.

The third job, "Upgrade from v0.3.1", tests upgrades from that release only. It gets v0.3.1 with `bench get-app --branch` and `bench exclude-app` on the same stock image, installs it on a new site, changes the provider, removes an allowlist row and gives a user the role, then follows the install guide's section 10 to move to the commit under test (tagged for the run; `bench restart` is left out, as nothing runs the bench there). It checks that the administrator's changes survive both migrates, that the second migrate changes nothing (it compares Dockethand Settings and its stored values, the allowlists, the workspace with its content, its cards and charts, the role's holders, Frappe's MCP setting and the allowlists marker, and every column of the role and the custom fields but who made or changed them and when, which Frappe rewrites on every migrate), that the usage workspace now exists, and runs the security check on that site with the same floors as the second site above. Last, it removes another allowlist row, runs `install-app --force` and checks the row stays removed. Every check runs and reports even when an earlier one failed.

The scripts the workflow calls are in `.github/scripts/`. A failed run's log names the step; the `site-checks` artifact has the rehearsal transcript, the smoke test's output and the logs.

CI does not cover live models or the providers other than replay, upgrading from releases other than v0.3.1, `bench update`, `dockethand-reset`, PDFs, MCP clients or the D365 loaders. The get-app and upgrade jobs start no worker and ask no question. Live rehearsals, `--mode live`, stay opt-in and are run by hand.

### Usage dashboard

System Managers see Dockethand's usage for today and the 29 days before it on the **Dockethand usage** workspace, under Assistant records in the Tasman Ridge sidebar: questions, people, answer times, tool calls, refusals, proposals, tokens and the estimated model cost. The figures are worked out at most once a minute. Cost estimates need the prices per million tokens in Dockethand Settings, under Prices for cost estimates; they default to 0. The cost card names the price currency and shows six decimal places. The app creates the workspace when it is installed, on any site. While it exists, `bench migrate` (which the stack runs on every start) leaves it and its cards and charts as they are, so a card taken off or deleted stays gone; delete the whole workspace and migrate to get it back complete. On a site without the demo, find it in the Dockethand sidebar or with Search.

Turns from before `answered_by` was recorded get it from their conversation's provider and model when the site migrates (`dockethand/patches/set_turn_answered_by.py`, run by `bench migrate`, which the stack runs on every start); any left without one count as unknown, not as model usage.

`/favicon.ico` redirects (302, cached for an hour) to the site's favicon: Website Settings' favicon when one is set, as the demo seed does, or else the Dockethand mark. A favicon set to anything but a path on the site falls back to the Dockethand mark.

### Loading D365 exports

`dockethand-import-d365` loads a Dynamics 365 Finance and Operations data management export of Customers V3, Vendors V2 or Released products V2 into Customer, Supplier and Item. It is a dry run unless you add `--commit`: it checks every row against the site, makes the same writes a commit would and rolls them back, and prints what it would create, update and reject, and why. With no file it loads the sample for that entity from `dockethand/demo/d365/samples/`, each with a few deliberately bad rows.

```powershell
docker compose -f docker/compose.yaml exec -T backend bench --site dockethand.localhost dockethand-import-d365 vendors
docker compose -f docker/compose.yaml exec -T backend bench --site dockethand.localhost dockethand-import-d365 vendors --commit
```

A committed run writes the file in one transaction and never deletes; if ERPNext refuses a row, nothing from the file is kept and the command exits with status 1. Running it again updates the records it created. To load your own export, copy it and your mapping file into the container with `docker compose -f docker/compose.yaml cp` and pass their absolute paths in the container (`dockethand-import-d365 customers /tmp/customers.csv --map /tmp/mapping.toml`); a relative path is read from `/home/frappe/frappe-bench/sites`. The records it creates are part of the database, so `dockethand-reset` removes them. The column mapping, the mapping file and the report are described in [Loading D365 exports](../docs/d365-mapping.md#loading-d365-exports).

## After changing the code

The app's code and built assets are part of the image, not mounted from your checkout, so a change only reaches the site after a rebuild. One command rebuilds the image, recreates the containers that use it and runs `bench migrate` (through `create-site`) before the web and worker services start again:

```powershell
docker compose -f docker/compose.yaml up -d --build
```

If the migration fails, the web and worker services stay down so that new code is never served against an old schema. Read the reason with `docker compose -f docker/compose.yaml logs create-site`, fix it and run the command again.

To run the migration again by hand:

```powershell
docker compose -f docker/compose.yaml exec backend bench --site dockethand.localhost migrate
```

## A second site

The stack can serve more than one site. The `frontend` service sends each request to the site its host name names: every site on the bench answers at `http://<site name>:8080`, and any other host name, including `localhost` and `127.0.0.1`, gets the demo site, as it always has. The list of sites is read when `frontend` starts and again every five seconds, so a site added or removed is reachable, or gone, within five seconds without a restart. Each new list is checked with `nginx -t` before it is used; one nginx refuses is logged by `frontend` and the previous list stays. Site names longer than 100 characters are not served. A browser keeps a separate sign-in for each site, and a session from one site is not accepted by another.

Adding or removing a site reloads the web server, which drops every open panel connection on all sites for a few seconds. The panel reconnects and catches up by itself, but do not add or remove a site during a demo.

The usual second site is `plain.localhost`: ERPNext and Dockethand installed, no demo data, for checking that the app works on an ordinary site.

### Adding it

Run it with the stack up and no `up` in progress; it refuses to run on a stack that has not been configured yet.

```powershell
docker compose -f docker/compose.yaml run --rm extra-site add
```

This takes about two and a half minutes. It runs `bench new-site plain.localhost` with both apps and without `--set-default`, so the demo site stays the bench's default, using `ADMIN_PASSWORD` and `DB_ROOT_PASSWORD` from `docker/.env` (the plain site's Administrator gets the same password as the demo site's); neither is printed. It then sets two keys in the new site's config:

- `mute_emails` 1, because the stack has no mail server and nothing on a test site should be sent;
- `host_name` `http://plain.localhost:8080`, so links in emails and PDFs, and the origin check on Dockethand's MCP endpoint, use the address the site is served at.

It is not marked as the demo site, so `dockethand-reset` refuses it. `extra-site` refuses to touch the demo site, by its name or by that mark, and refuses to add a site that already exists. For another name of at most 100 characters, pass it before the service name, here and for `remove`:

```powershell
docker compose -f docker/compose.yaml run --rm -e EXTRA_SITE=other.localhost extra-site add
```

Only `dockethand.localhost` and `plain.localhost` resolve inside the stack, which matters only for report PDFs (see [PDFs](#pdfs)).

If `add` fails or is interrupted, `bench new-site` leaves what it made so far. Run `remove` with the same name to clear it, then `add` again. If `remove` says there is no site because the folder has no `site_config.json` yet, nothing was installed: delete the folder with `docker compose -f docker/compose.yaml exec backend rm -rf sites/plain.localhost` (check the name twice) and add again.

### Using it

Open http://plain.localhost:8080 and sign in as `Administrator`. ERPNext's setup wizard comes first, as on any new site. Live updates work at that address, as they do for the demo site at its own.

Bench commands take the site's name:

```powershell
docker compose -f docker/compose.yaml exec backend bench --site plain.localhost list-apps
```

The site security check runs here too, before or after the setup wizard: `docker compose -f docker/compose.yaml exec backend bench --site plain.localhost execute dockethand.checks.security.run`. It acts as stand-in users it creates and rolls back, skips the checks that need the demo data, and ends with a line such as `96 of 96 checks passed, 54 skipped (they need the demo data)`. Creating those users runs the site's own User hooks (Server Scripts, other apps' `doc_events`) before the rollback, so on a site of your own run it on a copy first.

Dockethand on the plain site uses the provider in its own Dockethand Settings (Gemini by default, with the same key and quota as the demo site). To ask questions without a model call, switch replay on for that site only (`bench --site plain.localhost dockethand-replay on`; it answers only the demo prompts) or set the provider to `scripted`.

Every `up` migrates the other sites too, in the one-off `migrate-other-sites` service. It starts once the demo site is ready and nothing waits for it, so the demo site comes back as fast as before however long the other sites take. Each site's migration is stopped after 15 minutes. If any fails, the service shows `Exited (1)` in `ps -a`; read why with `docker compose -f docker/compose.yaml logs migrate-other-sites`, and run that site's migration again by hand with `docker compose -f docker/compose.yaml exec backend bench --site plain.localhost migrate`.

### Removing it

```powershell
docker compose -f docker/compose.yaml run --rm extra-site remove
```

This drops the site's database and folder without a backup. The demo site is not affected.

## PDFs

Print and "Download PDF" work out of the box. The site's PDF engine is Chrome (Print Settings, and ERPNext's own quotation and purchase order formats pin themselves to it). Frappe drives a headless Chrome shell it expects at `/home/frappe/frappe-bench/chromium` and, if none is there, tries to download one while the user waits, which fails without a fast connection. The image therefore fetches it at build time with `bench setup-chrome`, at the version Frappe pins (Chrome for Testing 133.0.6943.35 on Frappe 16.65), and installs the one library the shell needs that the base image lacks (`libatk-bridge2.0-0t64`). That adds about 255 MB to the image and is a cached layer, so code changes do not download it again.

Chrome reads the letter head image, styles and fonts from disk, so it needs no network. The older wkhtmltopdf engine, which report PDFs still use, fetches them from the site address, `http://dockethand.localhost:8080`; the `frontend` service carries that name, and `plain.localhost`, as network aliases, so they resolve inside the stack.

A quotation or purchase order renders in about 1.5 seconds (the first after a start about 3.5 seconds, while Chrome starts). To check, open any submitted purchase order and use **Print**, then **Download PDF**, or call `/api/method/frappe.utils.print_format.download_pdf?doctype=Purchase%20Order&name=<name>` while signed in.

## Running bench commands

```powershell
docker compose -f docker/compose.yaml exec backend bench --site dockethand.localhost list-apps
```

For an interactive shell in the bench directory:

```powershell
docker compose -f docker/compose.yaml exec backend bash
```

## Logs

All services, following new output:

```powershell
docker compose -f docker/compose.yaml logs -f
```

One service, for example the site setup job:

```powershell
docker compose -f docker/compose.yaml logs create-site
```

## Stopping and starting

Stop the stack and keep the site and database:

```powershell
docker compose -f docker/compose.yaml down
```

Start it again (about 40 seconds; `create-site` runs a quick migrate each time):

```powershell
docker compose -f docker/compose.yaml up -d
```

## Full reset

This deletes the site, the database, the seed snapshot and the logs. The next `up` creates a fresh site and seeds it again. To get back to the seeded state without rebuilding the site, use `dockethand-reset` instead (see [Resetting to the seeded state](#resetting-to-the-seeded-state)).

```powershell
docker compose -f docker/compose.yaml down -v
```

```powershell
docker compose -f docker/compose.yaml up -d --build
```

To also remove the local image:

```powershell
docker image rm dockethand-erpnext:dev
```
