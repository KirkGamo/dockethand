# Install Dockethand on an existing ERPNext site

This guide takes an ERPNext 16 site you already run on a bench, in development with `bench start` or in production under supervisor or systemd, to a first answered question in the Dockethand panel. It does not use the Docker demo stack or the Tasman Ridge demo data; for those, see [the Quick start in the README](../README.md#quick-start) and [docker/README.md](../docker/README.md).

**What has been tested.** Dockethand runs on ERPNext v16.63.0 with Frappe 16 in this project's own Docker image, both on the demo site and on a second site with no demo data. That image installs the app with `uv pip install -e` and `bench build`, not with `bench get-app`, and nobody has yet followed these steps on a standard bench. Upgrading and uninstalling have not been tested either. Please report anything that differs from what is written here.

In the commands below, replace `<site>` with your site's name and run them from your bench folder (`frappe-bench`).

## Contents

1. [Requirements](#1-requirements)
2. [Get and install the app](#2-get-and-install-the-app)
3. [First setup](#3-first-setup)
4. [Who can use it](#4-who-can-use-it)
5. [What it may read and prepare](#5-what-it-may-read-and-prepare)
6. [Background workers](#6-background-workers)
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

Fetch the app at a release tag, install it on your site, then restart:

```bash
bench get-app --branch <tag> https://github.com/KirkGamo/dockethand
bench --site <site> install-app dockethand
bench restart
```

<!-- RELEASE: replace vX.Y.Z below with the first release that includes #101, #102 and #103. -->

`<tag>` is a release tag such as `vX.Y.Z`. This guide needs **vX.Y.Z or later**: in v0.3.1 and earlier, questions only run on a bench that has a `dockethand` queue (section 6), and the setup checklist and the usage workspace on a site without the demo data are missing.

- `bench get-app` clones the repository, installs its Python dependencies (the Anthropic SDK, httpx, Pydantic and tzdata), runs `yarn install` for the panel's one browser dependency and builds the app's assets. If you passed `--skip-assets`, run `bench build --app dockethand` before you restart.
- If you run the bench with `bench start`, stop it and start it again instead of `bench restart`.
- `install-app` installs ERPNext first if the site does not have it, because Dockethand declares it as a required app.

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

Writes are off after install. To let Dockethand prepare a document of a type, tick **Allow create** on its row; to let it change a draft it prepared earlier, tick **Allow update** as well. **Allow submit** has no effect: Dockethand never submits, cancels or deletes anything.

Dockethand can prepare five types: Purchase Order, Quotation and Material Request, saved as drafts, and Task and Comment, saved as ordinary records. To let it add comments, add a row for Comment and tick Allow create; a Comment row lets Dockethand add comments but not read them. It can change only drafts of the first three that it prepared itself.

Nothing is written when Dockethand prepares a document. It shows a docket, validated by ERPNext, and the user signs it off in the panel; only then is the draft or record saved, as that user and with their permissions. A person submits the draft in ERPNext as usual. The **Proposals** section caps the lines, quantity, value and number of documents Dockethand may propose.

## 6. Background workers

Each question runs as a background job. By default it goes on the `long` queue, which every bench serves, at the front of that queue. If a long job, such as a big report or an import, is already running on every `long` worker, the question waits for one to finish, and the wait counts against the answer's time limit. On a busy site, give Dockethand its own queue:

1. Declare the queue in `sites/common_site_config.json`:

    ```json
    "workers": {
        "dockethand": {
            "timeout": 300
        }
    }
    ```

    If the file has no `workers` key yet, this command adds it (it replaces any existing `workers` value, so edit the file by hand if you already have one):

    ```bash
    bench set-config -g workers '{"dockethand": {"timeout": 300}}' --parse
    ```

2. Run a worker for it.
    - **Development** (`bench start`): run `bench setup procfile`, which adds a `worker_dockethand` line to the Procfile for each queue under `workers`, or add this line to the Procfile yourself:

        ```
        worker_dockethand: bench worker --queue dockethand 1>> logs/worker.log 2>> logs/worker.error.log
        ```

    - **Production with supervisor**: run `bench setup supervisor`, which adds a program `<bench>-frappe-dockethand-worker` for each queue under `workers`, then `sudo supervisorctl reread` and `sudo supervisorctl update`.
    - **Production with systemd**: bench's systemd files do not include queues from `workers`. Add a unit like the long worker's that runs `bench worker --queue dockethand`.

3. Restart the web server and every worker. Each process reads the list of queues once, so until it restarts, questions keep going to `long`.

Declare the queue only together with its worker: once it is declared, questions go to `dockethand` and wait there for a worker that never comes if none runs. The 300-second timeout is the queue's default; each question's job carries its own, shorter timeout (the answer's time limit plus 45 seconds).

## 7. Check that it works

1. Reload Desk as a user with the Dockethand User role and the ERPNext roles for some of the record types on the allowlist. The settings checklist should be gone.
2. Open the panel: **Dockethand** in the sidebar, beside Search, or the Dockethand button in the dock when the dock is pinned, or `Ctrl+J` on any page (`Cmd+J` on a Mac). `/desk/dockethand` opens a full page with the user's conversations.
3. Click one of the suggested questions in the empty panel, or ask one that works on any site, such as "Which work orders are in progress?", "Which purchase orders are late?" or "Which sales orders are still to be delivered?". The panel suggests only questions the user's permissions and the allowlists let Dockethand answer.

A good answer streams into the panel within a few seconds to half a minute, quotes figures from your own records, and has a trace you can open that names the record type, the filters and the row count, with a link to the same list in Desk.

Then run Dockethand's own checks:

```bash
bench --site <site> execute dockethand.checks.security.run
```

<!-- Depends on issue #76; confirm the wording before merge. -->

It checks Dockethand's permissions, endpoints and write path, prints one line per check, and rolls everything back, so the site is left as it was. On a site without the demo data it runs the checks that need only the app, prints how many passed and how many were skipped because they need the demo data, and exits 0 when none failed.

System Managers can see the **Dockethand usage** workspace: search for "Dockethand usage", or find it in the Dockethand sidebar. It shows questions, people, answer times, tool calls, refusals, proposals, tokens and the estimated cost for today and the 29 days before it. No one else is offered it. If you delete it, the next `bench --site <site> migrate` creates it again.

## 8. Optional: MCP clients

Dockethand can serve its twelve read tools to other AI assistants over the Model Context Protocol, as the user whose API key the assistant signs in with, with that user's permissions and the same allowlists and log. It is off after install. To turn it on, tick **Allow MCP clients** on Dockethand Settings; the user needs the Dockethand User role and an API key and secret generated on their User record. Nothing reachable over MCP writes to ERPNext. [docs/mcp.md](mcp.md) covers the endpoint, client configuration and errors.

## 9. Troubleshooting

**No Dockethand launcher in Desk.** The user lacks the Dockethand User role, or Enabled is unticked on Dockethand Settings. Fix either, then reload Desk. With Enabled unticked, the full page at `/desk/dockethand` says "Dockethand is turned off. Ask an administrator to turn it on in Dockethand Settings."

**The panel says "Dockethand isn't set up yet. An administrator needs to set the model key in Dockethand Settings."** The web process cannot see a key, a model or (for `openai_compatible`) a base URL. Open Dockethand Settings and follow the checklist. If the key is in an environment variable, check that the web process has it.

**A question never answers, or fails after a wait.** The panel shows "Working on your question", then "Still working" after a few seconds of silence. If no worker takes the job, about a minute after the answer's time limit the panel shows "Dockethand hit an unexpected error and stopped. Try again." If a worker picks the job up later, the stored answer reads "Dockethand ran out of time before it finished. Try asking for less at once.", without the model having been called. Both mean the question waited for a worker, not that it asked too much. Check that the workers are running (`bench doctor` prints how many are online and the jobs waiting on each queue), that a worker serves the queue questions go to (section 6), and whether a long job was holding the `long` workers. A clearer message for this case is planned ([issue #105](https://github.com/KirkGamo/dockethand/issues/105)).

**The model provider refuses.**

- "Dockethand can't use the model because it isn't set up. An administrator needs to set the model key in Dockethand Settings." The provider rejected the key, or does not know the model name. The Error Log has an entry titled "Dockethand could not use the model for turn …" with the provider's status and message (never the key). Check the key, the model name, and for an environment variable that the worker has it.
- "The model's usage limit was reached. Try again in a minute." or "Today's free usage limit for the model is used up. …" The provider's rate limit or daily quota. Wait, choose another model, or move to a paid tier.
- "Dockethand couldn't reach the model. Try again in a moment." The provider timed out or returned a server error, or the worker cannot reach it over the network.

**Answers arrive only after a long pause, or after a reload.** Dockethand streams answers over Frappe's realtime channel. The socketio process must be running (it is part of `bench start`, and of the supervisor or systemd setup in production), and the browser must reach the site at the site's own host name, or at `localhost` in development when it is the bench's default site. Frappe's realtime server refuses a connection whose origin does not match the host, which can happen behind a reverse proxy that rewrites one of them. Without realtime, the panel finds a finished answer only when it asks the server again after 45 seconds of silence.

## 10. Update and remove

**Update.** `bench update` pulls each app's current branch, and an app fetched at a tag is not on a branch, so move Dockethand to the new release tag yourself and then migrate:

```bash
cd apps/dockethand
git fetch --tags upstream
git checkout <new tag>
cd ../..
bench setup requirements dockethand
bench build --app dockethand
bench --site <site> migrate
bench restart
```

The migrate syncs the Dockethand User role and the custom fields, runs Dockethand's patches, fills in any settings field that has never been stored (your own values are kept), and creates the usage workspace again if it was deleted. It does not switch Frappe's MCP server off again. Check the release notes before updating: v0.3.0 has no upgrade path from 0.2.x, when the app was called Foreman.

**Remove.**

```bash
bench --site <site> uninstall-app dockethand
bench remove-app dockethand
```

`uninstall-app` asks for confirmation and takes a backup first. Frappe then deletes everything that belongs to the Dockethand module: its doctypes and their data (settings, conversations and the audit log), the usage workspace with its number cards and charts, and the three D365 custom fields. The Dockethand User role has no module, so expect it to stay. Drafts and records Dockethand saved belong to ERPNext and stay. `bench remove-app` then takes the app out of the bench, once no site uses it. Uninstalling has not been tested yet ([issue #79](https://github.com/KirkGamo/dockethand/issues/79)).
