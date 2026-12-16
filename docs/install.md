# Install Dockethand on an existing ERPNext site

This guide takes an ERPNext 16 site you already run on a bench, in development with `bench start` or in production under supervisor or systemd, to a first answered question in the Dockethand panel. It does not use the Docker demo stack or the Tasman Ridge demo data; for those, see [the Quick start in the README](../README.md#quick-start) and [docker/README.md](../docker/README.md).

**What has been tested.** Dockethand runs on ERPNext v16.63.0 with Frappe 16 in this project's own Docker image, both on the demo site and on a second site with no demo data. CI also follows this guide's route in the stock `frappe/erpnext:v16.63.0` image: `bench get-app` and `install-app`, an uninstall and a second install, `bench remove-app`, and an upgrade from v0.3.1 by the steps in section 10. Nobody has yet followed these steps on a production bench under supervisor or systemd, and `bench update` and `bench restart` are not covered by CI. Please report anything that differs from what is written here.

In the commands below, replace `<site>` with your site's name and run them from your bench folder (`frappe-bench`).

**Short version.** With the current release, v0.4.1:

```bash
bench get-app --branch v0.4.1 https://github.com/KirkGamo/dockethand
bench exclude-app dockethand
bench --site <site> install-app dockethand
bench restart
```

Then enter the model key on Dockethand Settings, give people the Dockethand User role, and have them reload Desk and press `Ctrl+J`. The rest of this guide explains each step and what to do when something does not work.

## Contents

1. [Requirements](#1-requirements)
2. [Get and install the app](#2-get-and-install-the-app)
3. [First setup](#3-first-setup)
4. [Who can use it](#4-who-can-use-it)
5. [What it may read and prepare](#5-what-it-may-read-and-prepare)
6. [Background workers (optional: a queue of its own)](#6-background-workers-optional-a-queue-of-its-own)
7. [Check that it works](#7-check-that-it-works)
8. [Optional: MCP clients](#8-optional-mcp-clients)
9. [Troubleshooting](#9-troubleshooting)
10. [Update and remove](#10-update-and-remove)

## 1. Requirements

- Frappe 16.60 or later and ERPNext 16.63 or later, both below 17, with Python 3.14. This is what the app declares, so today it is for ERPNext 16 only.
- A site where the ERPNext setup wizard has been completed, with at least one company.
- A model to answer questions: a key for Google Gemini (the default) or Anthropic, or the address of a server with an OpenAI-compatible chat API, such as a local Ollama.
- Network access from the bench to PyPI and the npm registry while installing, and from the web and worker processes to the model provider while running.
- Background workers and the realtime (socketio) process running, as they are for any ERPNext site.

## 2. Get and install the app

Fetch the app at a release tag, keep `bench update` from pulling it, install it on your site, then restart:

```bash
bench get-app --branch v0.4.1 https://github.com/KirkGamo/dockethand
bench exclude-app dockethand
bench --site <site> install-app dockethand
bench restart
```

This guide needs release **v0.4.0 or later**: in v0.3.1 and earlier, questions only run on a bench that has a `dockethand` queue (section 6), and the setup checklist and the usage workspace on a site without the demo data are missing. Prefer v0.4.1 or later: v0.4.0 leaves a marker behind when it is uninstalled, so installing it again starts with empty allowlists (section 10).

- `bench exclude-app dockethand` matters: a tag leaves the app on no branch, and `bench update` stops with an error when it tries to pull an app that is on no branch, after it has pulled Frappe and ERPNext and before it installs requirements, builds and migrates. Excluded, Dockethand stays at the release you chose while `bench update` keeps working for the other apps; requirements, builds and migrations still include it. Section 10 covers moving to a newer release.

- `bench get-app` clones the repository, installs its Python dependencies (the Anthropic SDK, httpx, Pydantic and tzdata), runs `yarn install` for the panel's one browser dependency and builds the app's assets. If you passed `--skip-assets`, run `bench build --app dockethand` before you restart.
- If you run the bench with `bench start`, stop it and start it again instead of `bench restart`.
- On a bench with several sites, run `install-app` on each site that should have Dockethand. Settings, the role, the allowlists and the usage workspace are per site. The app itself, the optional `dockethand` queue and its worker (section 6) are per bench, and one worker serves every site.

What installing does on the site, without any other step:

- **Fills in Dockethand Settings** with its defaults: Enabled ticked, provider `gemini`, and the limits and prices listed in section 3. It adds the default allowlists of record types and reports (section 5), with every write turned off. These defaults are written once: a later migrate fills in only fields that have never been stored, and never adds back an allowlist row you removed.
- **Adds the Dockethand User role** and three custom fields that hold Dynamics 365 keys (`D365 customer account` on Customer, `D365 vendor account` on Supplier, `D365 item number` on Item), used only by Dockethand's D365 import command.
- **Creates the Dockethand usage workspace** for System Managers (section 7).
- **Switches off Frappe's own MCP server.** Frappe 16 has a generic MCP server at `/api/v2/mcp`, controlled by System Settings, **Enable MCP**, and on by default. It gives every system user, and any assistant holding one of their API keys, tools to create, update and delete documents and to call methods, outside Dockethand's allowlists, sign-off and log. Dockethand turns it off once, at install, and prints a line saying so. It does not touch the setting again on migrate, so if you want Frappe's server, tick **Enable MCP** in System Settings again; those generic write tools are then open to every system user with only ERPNext's role permissions in the way, and none of their calls reach Dockethand's log. Reinstalling with `install-app --force` switches it off again. Dockethand's own MCP endpoint is separate and offers read tools only (section 8).

## 3. First setup

Open **Dockethand Settings** (search for it in Desk; System Managers only). While anything is missing, the top of the form shows a yellow box headed "Before people can use Dockethand:" with one line per missing piece and a link to the field that fixes it. Work down it; it disappears when nothing is missing.

**Enabled.** Ticked after install. With it unticked, nobody sees the launcher and questions are refused.

**Provider and Model.** Choose the provider, then the model, or leave Model blank to use the provider's default:

| Provider            | What it is                                                                      | Default model           |
| ------------------- | ------------------------------------------------------------------------------- | ----------------------- |
| `gemini`            | Google Gemini, through its OpenAI-compatible endpoint. The installed default.   | `gemini-3.5-flash-lite` |
| `anthropic`         | Anthropic's Claude, through the Anthropic SDK.                                  | `claude-opus-5-5`       |
| `openai_compatible` | Any server with an OpenAI-style chat completions API, such as Ollama or a proxy | none: enter one         |
| `scripted`          | Plays recorded replies and calls no model. For trying the panel out.            | `scripted`              |

`openai_compatible` needs **Base URL**, the address of the model server's API, and a model name; **API key** is sent if you enter one, and there is no environment variable for it. **Base URL** can also point `gemini` or `anthropic` at a proxy. Effort (`low` by default) is how hard the model thinks; low suits a chat panel.

The Gemini provider is the one this project runs every day, on the free tier. The Anthropic provider is wired in and unit tested but has not been run live in this project. On Gemini's unpaid tier Google may use prompts and responses to improve its products, and your users' questions carry your ERP data: use a paid tier, or another provider under a data processing agreement, for real data.

**The key.** Enter it in **API key**. Frappe stores it encrypted in the site's database, and every process reads it from there. You can instead leave the field blank and set `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` in the environment, but then the variable must reach the web server process and every worker that runs questions (section 6), and survive restarts and regenerated supervisor files. The checklist and the panel see only the web process: a key set for the web process alone passes the checklist, and questions then fail in the worker.

**Test the connection.** Save the form, then press **Test the connection** at the top. It makes one request to the provider with the saved settings and says what came back: the connection works, the key was not accepted, the model was not found, nothing was found at the base URL, the provider is limiting requests, or Dockethand couldn't reach it. The request asks the provider about the model and generates no text, so it uses no tokens. With `scripted`, or while replay mode is on, it makes no request and says that no model is called. It tests what is saved, not what is typed into the form; with unsaved changes it says so. The key and the provider's response are never shown; when the answer is that the provider could not be reached or answered in an unexpected way, the Error Log has an entry titled "Dockethand connection test" with the provider's explanation.

**Limits.** All are on the form; the two most worth knowing:

- **Seconds per answer**, 90 by default. The time limit for one answer, counted from when the question was accepted, so time spent waiting for a worker counts too.
- **Messages per user per hour**, 30 by default.

Changing the provider or model ends each open conversation at its next message, with "Dockethand's settings have changed since this conversation began. Start a new one to continue."

**Prices for cost estimates.** The usage workspace shows an estimated model cost worked out from the prices per million tokens on this form. They default to 0 in USD, so the estimate is 0 until you copy in your provider's published prices.

## 4. Who can use it

Give the **Dockethand User** role to each person who should use Dockethand, on their User record. They must be desk (System) users.

- The launcher appears only for holders of the role, and for Administrator, who holds every role. The checklist counts holders other than Administrator.
- Dockethand reads and writes as the signed-in user, through the Frappe ORM, with that user's own ERPNext permissions. The role adds no access to ERPNext data: a user who cannot open sales invoices cannot ask Dockethand about them.
- People need to reload Desk after the role is given, or after Enabled is changed, for the launcher to appear or go.

## 5. What it may read and prepare

The **What Dockethand may read and create** section of Dockethand Settings narrows what each user's permissions allow:

- **Record types.** Dockethand reads only the record types listed here. Install adds 27 that an ERP assistant commonly needs, among them Item, Bin, Warehouse, BOM, Work Order, Purchase Order, Sales Order, Sales Invoice, Customer, Supplier, Project and Task. Add a row to allow another record type, or delete a row to stop Dockethand reading it. Communication and Email Queue are never allowed, even if listed.
- **Reports.** Dockethand runs only the reports listed here. Install adds Accounts Receivable, Accounts Payable, Stock Balance, Stock Projected Qty, BOM Stock Analysis, Purchase Order Analysis and Sales Order Analysis.

Writes are off after install. To let Dockethand prepare a document of a type, tick **Allow create** on its row; to let it change a draft it prepared earlier, tick **Allow update** as well. There is no submit setting: Dockethand never submits or cancels a document, and it deletes only a record it created, when the user discards it in the panel before anyone has changed it.

Dockethand can prepare five types: Purchase Order, Quotation and Material Request, saved as drafts, and Task and Comment, saved as ordinary records. To let it add comments, add a row for Comment and tick Allow create; a Comment row lets Dockethand add comments but not read them. It can change only drafts of the first three that it prepared itself.

Nothing is written when Dockethand prepares a document. It shows a docket, validated by ERPNext, and the user signs it off in the panel; only then is the draft or record saved, as that user and with their permissions. A person submits the draft in ERPNext as usual. The **Proposals** section caps the lines, quantity, value and number of documents Dockethand may propose.

## 6. Background workers (optional: a queue of its own)

Most sites need do nothing here. Each question runs as a background job on the `long` queue, which every bench serves, and goes to the front of that queue.

On a busy site, a question can still wait: if a long job, such as a big report or an import, is running on every worker that serves `long`, the question waits for one to finish, and the wait counts against the answer's time limit. To avoid that, give Dockethand its own queue:

1. Declare the queue under `workers` in `sites/common_site_config.json`. Look at what is there first:

    ```bash
    grep -A 10 '"workers"' sites/common_site_config.json
    ```

    If nothing is printed, add the queue with:

    ```bash
    bench set-config -g workers '{"dockethand": {"timeout": 300}}' --parse
    ```

    This replaces the whole `workers` value. If your bench already declares other queues, include them in the value, for example `'{"reports": {"timeout": 1500}, "dockethand": {"timeout": 300}}'`, or edit the file by hand.

2. Run a worker for it.
    - **Development** (`bench start`): nothing is required. The Procfile's general `worker: bench worker` line names no queue, so after a restart it serves every declared queue, `dockethand` included. That one worker also runs the long jobs, though, so for a worker of Dockethand's own run `bench setup procfile`, which adds a `worker_dockethand: bench worker --queue dockethand …` line. It rewrites the whole `Procfile` (it asks first), so any hand edits there are lost.
    - **Production with supervisor**: run `bench setup supervisor`, which adds a program `<bench>-frappe-dockethand-worker` for each queue under `workers`, then `sudo supervisorctl reread` and `sudo supervisorctl update`. It rewrites `config/supervisor.conf` (it asks first), so any hand edits there are lost.
    - **Production with systemd**: bench's systemd files do not include queues from `workers`, and `bench setup systemd` rewrites the files in `config/systemd`. Write your own unit, `/etc/systemd/system/<bench>-frappe-dockethand-worker@.service`, modelled on the bench's `<bench>-frappe-long-worker@.service`: keep its `PartOf=<bench>-workers.target`, so `bench restart` stops and starts it with the other workers and it never keeps running old code; set `ExecStart=… worker --queue dockethand`; and add an `[Install]` section with `WantedBy=<bench>-workers.target`, so it starts with the other workers. Then run `sudo systemctl daemon-reload` and `sudo systemctl enable --now <bench>-frappe-dockethand-worker@1.service`.

3. Restart the web server and every worker. Each process reads the list of queues once, so until it restarts, questions keep going to `long`.

Under supervisor or systemd every worker names its queues, so declare the queue only together with its worker: once it is declared and the web server restarted, questions go to `dockethand` and wait there if no worker serves it. The 300-second timeout is the queue's default; each question's job carries its own, shorter timeout (the answer's time limit plus 45 seconds).

## 7. Check that it works

1. As a System Manager, open Dockethand Settings: the checklist at the top should be gone. Press **Test the connection**: it should say the connection works.
2. Sign in as a user who holds the Dockethand User role and the ERPNext roles for some of the record types on the allowlist, or reload Desk if they are already signed in.
3. Open the panel: **Dockethand** in the sidebar, beside Search, or the Dockethand button in the dock when the dock is pinned, or `Ctrl+J` on any page (`Cmd+J` on a Mac). `/desk/dockethand` opens a full page with the user's conversations.
4. Click one of the suggested questions in the empty panel, or ask one that works on any site, such as "Which work orders are in progress?", "Which purchase orders are late?" or "Which sales orders are still to be delivered?". The panel suggests only questions the user's permissions and the allowlists let Dockethand answer.

A good answer streams into the panel within a few seconds to half a minute, quotes figures from your own records, and has a trace you can open that names the record type, the filters and the row count, with a link to the same list in Desk.

Optionally, to confirm Dockethand's permission boundaries on your own site, run its security check. It makes no model call and costs nothing:

```bash
bench --site <site> execute dockethand.checks.security.run
```

- **What it does to the site.** It creates five users inside a transaction that it rolls back, so nothing is committed. Creating them runs the site's own User hooks at once, such as a Server Script or another app's `doc_events`, which could send mail or call other systems; webhooks, notifications and realtime updates wait for a commit and never fire. Run it on a copy of the site first. It prints this notice itself before it starts.
- **A good result** is exit code 0 and a last line like `96 of 96 checks passed, 54 skipped (they need the demo data)`. The skipped checks need the demo company's records, the whole prepare-and-sign-off path among them, so on your site they are not checked. More are skipped, each with its reason, if you have taken a record type such as Item off Dockethand's allowlist or the site lacks a role.
- **A bad result** has lines starting `FAIL`, a last line where the two numbers differ, and exit code 1. Two failures are not security problems in Dockethand: "setting up the checks" means the site's own rules for new users refused one of the stand-in users, and "Frappe's built-in MCP server is off" means someone switched Frappe's own MCP server back on ([section 2](#2-get-and-install-the-app) explains what that exposes).

System Managers can see the **Dockethand usage** workspace: search for "Dockethand usage", or find it in the Dockethand sidebar. It shows questions, people, answer times, tool calls, refusals, proposals, tokens and the estimated cost for today and the 29 days before it. No one else is offered it. If you delete it, the next `bench --site <site> migrate` creates it again.

## 8. Optional: MCP clients

Dockethand can serve its twelve read tools to other AI assistants over the Model Context Protocol, as the user whose API key the assistant signs in with, with that user's permissions and the same allowlists and log. It is off after install. To turn it on, tick **Allow MCP clients** on Dockethand Settings; the user needs the Dockethand User role and an API key and secret generated on their User record. Nothing reachable over MCP writes to ERPNext. [docs/mcp.md](mcp.md) covers the endpoint, client configuration and errors.

## 9. Troubleshooting

**No Dockethand launcher in Desk.** The user lacks the Dockethand User role, or Enabled is unticked on Dockethand Settings. Fix either, then reload Desk. In both cases the full page at `/desk/dockethand` says "Dockethand is turned off. Ask an administrator to turn it on in Dockethand Settings."

**The panel says "Dockethand isn't set up yet. An administrator needs to set the model key in Dockethand Settings."** The web process cannot see a key, a model or (for `openai_compatible`) a base URL. Open Dockethand Settings and follow the checklist. If the key is in an environment variable, check that the web process has it.

**A question never answers, or fails after a wait.** The panel shows "Working on your question", then "Still working" after a few seconds of silence. If no worker takes the job, about a minute after the answer's time limit the panel shows "Dockethand hit an unexpected error and stopped. Try again." If a worker picks the job up later and the user has sent nothing else in that conversation since, the stored answer then reads "Dockethand ran out of time before it finished. Try asking for less at once.", without the model having been called; if they have sent another message, that closed the stuck question and the late job ends without a word. Either way the question waited for a worker, not that it asked too much. Check that the workers are running (`bench doctor` prints how many are online and the jobs waiting on each queue), that a worker serves the queue questions go to (section 6), and whether a long job was holding the `long` workers. A clearer message for this case is planned.

**The model provider refuses.**

- "Dockethand can't use the model because it isn't set up. An administrator needs to set the model key in Dockethand Settings." Either no key is set, or the provider rejected the key or does not know the model name. Users see the same message for all of these. A System Manager who opens Dockethand Settings sees which it was: after a refusal the checklist has a line such as "The last question was refused by the provider: the key was not accepted." or "…: the model gemini-x was not found.", with a link to the field to fix. For an `openai_compatible` server it may say instead that nothing was found at the base URL for the model, which usually means the base URL is wrong (it should end where the server's `/chat/completions` and `/models` begin, often `/v1`). The line goes away once a later question is answered, or as soon as the provider, model, base URL or key is changed; press **Test the connection** to check the change at once. The Error Log has an entry titled "Dockethand could not use the model for turn …" with the provider's status and message (never the key). If the key is in an environment variable, check that the worker has it: the button and the checklist run in the web process, questions in the worker.
- "The model's usage limit was reached. Try again in a minute." or "Today's free usage limit for the model is used up. …" The provider's rate limit or daily quota. Wait, choose another model, or move to a paid tier.
- "Dockethand couldn't reach the model. Try again in a moment." The provider timed out or returned a server error, or the worker cannot reach it over the network.

**Answers arrive only after a long pause, or after a reload.** Dockethand streams answers over Frappe's realtime channel. The socketio process must be running (it is part of `bench start`, and of the supervisor or systemd setup in production), and the browser must reach the site at the site's own host name, or at `localhost` in development when it is the bench's default site. Frappe's realtime server refuses a connection whose origin does not match the host, which can happen behind a reverse proxy that rewrites one of them. Without realtime, the panel finds a finished answer only when it asks the server again after 45 seconds of silence.

## 10. Update and remove

**Update.** `bench update` skips Dockethand because it is excluded (section 2), so it stays at its release while the other apps update. To move to a newer release, check out its tag, then install its requirements, build and migrate:

```bash
cd apps/dockethand
git fetch --tags upstream
git checkout vX.Y.Z
cd ../..
bench setup requirements dockethand
bench build --app dockethand
bench --site <site> migrate
bench restart
```

Replace `vX.Y.Z` with the release you are moving to, and migrate every site that has Dockethand. The migrate syncs the Dockethand User role and the custom fields, runs Dockethand's patches, fills in any settings field that has never been stored (your own values are kept), and creates the usage workspace again if it was deleted. It does not switch Frappe's MCP server off again. Check the release notes before updating.

If you ever run `bench switch-to-branch`, name the apps, for example `bench switch-to-branch version-16 frappe erpnext`: with no apps named it tries every app in the bench, and it stops on Dockethand, which has no such branch.

**Remove.**

```bash
bench --site <site> uninstall-app dockethand
bench remove-app dockethand
```

`uninstall-app` asks for confirmation and takes a backup first (`--yes` skips the question, `--no-backup` the backup, and `--dry-run` lists what would go and changes nothing). Frappe then deletes everything that belongs to the Dockethand module: its doctypes and their data (settings with any stored API key, conversations and the audit log), the usage workspace with its number cards and charts, and the three D365 custom fields. Dockethand then clears the two things it wrote outside its module: the marker that the default allowlists were added, and the replay switch in site config. Drafts and records Dockethand saved belong to ERPNext and stay. `bench remove-app` then takes the app out of the bench, once no site uses it.

What uninstalling leaves behind, on purpose:

- the Dockethand User role and the users who hold it. Installing again gives the same people access. To remove the role, take it off each user and then delete it under Role;
- Frappe's own MCP server, still switched off (section 2). Turn it back on in System Settings if you want it;
- site config keys you set by hand (`dockethand_script`, `dockethand_replay_pause_ms`, `dockethand_mcp_allowed_origins`); remove them with `bench --site <site> set-config <key> None` if you no longer need them;
- Frappe's own records of what was deleted: entries in Deleted Documents and the version history of Dockethand Settings.
- on the demo stack only, the `dockethand_demo_site` key in site config, which the stack writes, and the demo data snapshot under the site's private files (`private/` in the site folder, written by `dockethand-seed`).

Installing again on the same site starts as a first install does: Dockethand Settings gets its defaults and the default allowlists again, with no API key, so the setup checklist (section 3) asks for the model key but not for record types to read.

CI proves all of this on every pull request: it installs with `bench get-app`, uninstalls, fails if anything but the role, its holders, the MCP setting and Frappe's own deletion records is left (including the apps screen tile and any sidebar rows), installs again, uninstalls, runs `bench remove-app`, then gets and installs the app once more. Upgrades are tested from v0.3.1: CI installs it on a new site, changes the provider, removes an allowlist row and gives a user the role, moves the app to the current commit with the update steps above, and checks that the migrate keeps those changes, adds the usage workspace, changes nothing when run a second time and passes the security check. It then removes another allowlist row and checks that `install-app --force` does not put it back.

Releases up to v0.4.0 do not clear the allowlists marker when uninstalled. Installing a later release recognises a marker left from before the uninstall and clears it before adding the defaults, so a site uninstalled on one of those releases also gets its allowlists back. `install-app --force` on a site that has the app keeps the marker, so allowlist rows you removed stay removed.
