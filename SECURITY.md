# Security policy

## Supported versions

Only the latest release line receives security fixes. At the time of writing that is 0.4.x. Releases before 0.3.0 were published as Foreman and have no upgrade path; recreate the site on a current release.

## Reporting a vulnerability

Report it privately. Do not open a public issue or pull request, and do not post details in a discussion.

Use GitHub's private vulnerability reporting: open the repository's Security tab, choose "Report a vulnerability" and fill in the form. Only the maintainer sees the report until a fix is out. If the Security tab has no "Report a vulnerability" button, open an issue titled "Security report" that says only that you have a report and asks for private reporting to be switched on. Do not include any details.

Please include:

- the Dockethand version (see `dockethand/__init__.py` or the release tag), and the ERPNext and Frappe versions;
- what you did, step by step, and what you expected against what happened;
- the user and role you acted as, since Dockethand works within the signed-in user's permissions;
- what an attacker could read or change, and any proof of concept;
- whether the problem needs a particular setting, such as the MCP endpoint being on.

Do not include real customer data or live keys. Use the demo site where you can.

## What to expect

This is a small project with one maintainer. Reports are read and answered as time allows; there is no fixed response time. A confirmed problem is fixed in the latest release line and, where it helps users, published as an advisory, crediting you if you want credit. Please allow reasonable time for a fix before you disclose it elsewhere.

## The security boundary

Dockethand is an assistant panel inside ERPNext Desk. What it is meant to guarantee:

- **It acts as the signed-in user.** Reads and writes go through ERPNext's own permission checks, and are narrowed further by allowlists of record types and reports on Dockethand Settings. It should never show a user a record they could not open themselves.
- **It prepares drafts only.** A write tool stores a proposal. A person signs it off in the panel, and the server then rebuilds the document from current data. Nothing Dockethand does submits, cancels, deletes, pays or sends email.
- **Its log is append-only.** Tool calls, proposals, decisions and drafts are kept in doctypes that cannot be edited or deleted through Desk or the API.
- **Frappe's own MCP server is switched off at install.** Frappe 16 ships a generic MCP server that can create, update and delete documents outside Dockethand's allowlists and log. Dockethand turns it off once, when the app is installed. Dockethand's own MCP endpoint is off by default, offers read tools only, and signs in as the user whose API key is used. See [docs/mcp.md](docs/mcp.md).
- **Records are data, not instructions.** Text in a record cannot act on its own, because every write needs a person's sign-off.

Things that are outside the boundary: a user who already holds a permission in ERPNext, an administrator who turns on settings that widen access, the model provider's own handling of the text sent to it, and the security of the host, Docker or bench the site runs on.

## Checking a site

The security check exercises these guarantees. Run it after installing or changing anything that touches tools, the API or permissions:

```
bench --site <site> execute dockethand.checks.security.run
```

It commits nothing and exits 0 when every check passes. On a site without the demo data it acts as stand-in users that it creates and rolls back, and skips the checks that need the demo data. It also fails if Frappe's own MCP server is on.
