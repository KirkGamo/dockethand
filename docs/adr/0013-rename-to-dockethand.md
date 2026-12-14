# 0013. Renamed from Foreman to Dockethand

Status: accepted

## Context

The app was called Foreman from its first commit until v0.2.1. The name was chosen for a demo: a steel fabricator's assistant on the shop floor. The project is now meant to be installed on other ERPNext sites, and the name gets in the way of that.

- **It clashes.** The Foreman project (theforeman.org) is an established open-source tool for managing servers, and `foreman` is also the Ruby process manager that many developers have installed. A search, a package name or a bench app called `foreman` is ambiguous before anyone reads what it does.
- **It reads as trade-specific.** A foreman supervises a crew on a site or a shop floor. The assistant serves purchasing, projects, accounts and the shop floor alike, for any company on ERPNext.

Nobody outside the project has installed it, so a rename now costs no one an upgrade.

## Decision

**The app is Dockethand.** The name comes from the docket: every document the assistant prepares arrives as a docket that a person signs off before anything is saved. It is a hand that prepares the docket, not one that signs it.

The rename covers everything the app owns: the Python package and module, the doctypes, the role (Dockethand User), the Desk page and its route (`/desk/dockethand`), the usage workspace, the API and MCP method paths, the worker queue, the bench commands, the site config keys, the browser storage keys, the Compose project, site name and environment variables, the mark (a letter D built the same way as the letter F it replaces) and every user-facing string, including the assistant's own prompt.

**Considered.** Keeping Foreman avoids the work, but leaves the clash in every search and package index for as long as the app exists; it is cheapest to change before there are users. Deskhand was the first candidate and was rejected because the name is already taken on PyPI and npm by other AI-agent projects. Dockethand was free on both when it was chosen.

**No migration.** There is no patch that renames Foreman's doctypes, role, settings or logs on an existing site. The only sites that ran Foreman are the project's own demo sites, which are recreated.

## Consequences

- A site that ran 0.2.x cannot be upgraded to 0.3.0 in place; it is recreated, and its conversations and logs are not carried over.
- An existing `docker/.env` has to rename `FOREMAN_AUTO_SEED` to `DOCKETHAND_AUTO_SEED`, and the stack now serves http://dockethand.localhost:8080.
- Old releases (v0.1.0 to v0.2.1), their notes, the screenshots and videos made before the rename, and closed issues and pull requests still say Foreman. They are left as they were.
- The GitHub repository was renamed with the app, from `KirkGamo/erpnext-foreman` to `KirkGamo/dockethand`. GitHub redirects the old address, and the release tags, issues and pull requests carry over under the new one.
- The CSS class prefix `fm-`, an abbreviation of the old name that no user sees, is unchanged.
