"""What still stops anyone asking Dockethand a question, for the checklist on Dockethand Settings.

The checks mirror what `send_message` refuses before any model is called (`disabled`,
`not_configured`) and what keeps the panel from anyone or leaves it nothing to read. `missing` is the
decision and needs no database; `missing_pieces` gathers the facts and is for System Managers only,
because it describes the site's set-up. A key is only ever reported as present or absent.
"""

from dataclasses import dataclass

import frappe

from dockethand.access import DOCKETHAND_USER_ROLE, sees_every_user
from dockethand.defaults import (
	ANTHROPIC,
	GEMINI,
	KEY_ENVIRONMENT,
	OPENAI_COMPATIBLE,
	SCRIPTED,
	WRITE_ONLY,
	resolve_model,
)
from dockethand.settings import SETTINGS, load_config, replay_on
from dockethand.translate import _

PROVIDER_NAMES = {GEMINI: "Gemini", ANTHROPIC: "Anthropic"}
# Users who hold every role without a Has Role row, or who cannot sign in to Desk.
NOT_COUNTED = ("Administrator", "Guest")


@dataclass(frozen=True)
class Facts:
	enabled: bool
	# The provider Dockethand Settings names, not the one replay stands in with.
	provider: str
	# The model a new conversation would pin: the setting, or the provider's default.
	model: str
	has_key: bool
	has_base_url: bool
	# Replay answers every new message without a model, whatever the provider settings say.
	replay: bool
	readable_doctypes: int
	users: int


def _piece(code: str, message: str, label: str, field: str | None = None, doctype: str | None = None) -> dict:
	fix = {"label": label}
	if field:
		fix["field"] = field
	if doctype:
		fix["doctype"] = doctype
	return {"code": code, "message": message, "fix": fix}


def missing(facts: Facts) -> list[dict]:
	"""Each piece still missing, in the order to fix them; empty once a question can be answered.

	A piece is `{code, message, fix}`: `fix` names the settings field to go to (`field`) or the
	record type whose list to open (`doctype`), with the link's text (`label`).
	"""
	pieces = []
	if not facts.enabled:
		pieces.append(
			_piece(
				"disabled",
				_("Dockethand is switched off. Tick Enabled below to turn it on."),
				_("Go to Enabled"),
				field="enabled",
			)
		)
	if not facts.replay and facts.provider != SCRIPTED:
		if not facts.model:
			pieces.append(
				_piece(
					"no_model",
					_("No model is chosen. Pick a provider and enter a model below."),
					_("Go to Model"),
					field="model",
				)
			)
		if facts.provider == OPENAI_COMPATIBLE:
			if not facts.has_base_url:
				pieces.append(
					_piece(
						"no_base_url",
						_(
							"No base URL is set for the openai_compatible provider. "
							"Enter the address of the model server in Base URL below."
						),
						_("Go to Base URL"),
						field="base_url",
					)
				)
		elif not facts.has_key:
			pieces.append(
				_piece(
					"no_key",
					_(
						"No API key is set for {0}. Enter one in API key below, or set the {1} "
						"environment variable for the server's web and background worker processes."
					).format(
						PROVIDER_NAMES.get(facts.provider, facts.provider),
						KEY_ENVIRONMENT.get(facts.provider, ""),
					),
					_("Go to API key"),
					field="api_key",
				)
			)
	if not facts.readable_doctypes:
		pieces.append(
			_piece(
				"nothing_readable",
				_(
					"Dockethand may not read any record types. "
					"Add the ones it may read under Record types below."
				),
				_("Go to Record types"),
				field="allowed_doctypes",
			)
		)
	if not facts.users:
		pieces.append(
			_piece(
				"no_users",
				_(
					"No one can use Dockethand yet. "
					"Give the Dockethand User role to the people who should use it."
				),
				_("Open the user list"),
				doctype="User",
			)
		)
	return pieces


def gather() -> Facts:
	"""The facts `missing` decides on, read as `send_message` and the panel's boot data read them."""
	config = load_config()
	doc = frappe.get_single(SETTINGS)
	return Facts(
		enabled=config.enabled,
		provider=config.settings_provider,
		model=resolve_model(config.settings_provider, doc.model),
		has_key=bool(config.api_key),
		has_base_url=bool(config.base_url),
		replay=replay_on(),
		readable_doctypes=sum(1 for doctype in config.allowed_doctypes if doctype not in WRITE_ONLY),
		users=_users_with_role(),
	)


def _users_with_role() -> int:
	"""Enabled Desk users, other than Administrator, who hold the Dockethand User role."""
	holders = frappe.get_all(
		"Has Role",
		filters={"role": DOCKETHAND_USER_ROLE, "parenttype": "User", "parent": ["not in", NOT_COUNTED]},
		pluck="parent",
		distinct=True,
	)
	if not holders:
		return 0
	return frappe.db.count(
		"User", filters={"name": ["in", holders], "enabled": 1, "user_type": "System User"}
	)


@frappe.whitelist()
def missing_pieces() -> list[dict]:
	"""What the Dockethand Settings form lists at the top. System Managers only: anyone else gets a
	permission error, never an empty list that would read as "all set"."""
	if not sees_every_user(frappe.session.user):
		raise frappe.PermissionError(_("Only a System Manager can see what Dockethand still needs."))
	return missing(gather())
