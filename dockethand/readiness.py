"""What is still needed before people can use Dockethand, for the checklist on Dockethand Settings.

The checks mirror what `send_message` refuses before any model is called (`disabled`,
`not_configured`), what leaves it nothing to read, and what keeps the panel from everyone but
Administrator, who holds every role and so always has it. It also says when the provider refused the
last question that reached it because of the key, the model or the base URL. `missing` is the
decision and needs no database; `missing_pieces` gathers the facts and is for System Managers only,
because it describes the site's set-up. A key is only ever reported as present or absent.
"""

from dataclasses import dataclass

import frappe

from dockethand.access import DOCKETHAND_USER_ROLE, sees_every_user
from dockethand.agent.llm import ADDRESS_NOT_FOUND, KEY_REJECTED, MODEL_NOT_FOUND, PROVIDER_REFUSALS
from dockethand.defaults import (
	ANTHROPIC,
	GEMINI,
	KEY_ENVIRONMENT,
	OPENAI_COMPATIBLE,
	SCRIPTED,
	WRITE_ONLY,
	resolve_model,
)
from dockethand.settings import SETTINGS, load_config, replay_on, setup_fingerprint
from dockethand.translate import _

PROVIDER_NAMES = {GEMINI: "Gemini", ANTHROPIC: "Anthropic"}
TURN = "Dockethand Chat Turn"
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
	# `run_report` checks only the report allowlist, so reports are something to read on their own.
	allowed_reports: int
	users: int
	base_url: str = ""
	# The setup problem (`llm.PROVIDER_REFUSALS`) the provider refused the last question that reached it
	# with, while the settings are still the ones it refused and no question has been answered since.
	refusal: str | None = None


def _piece(code: str, message: str, label: str, field: str | None = None, doctype: str | None = None) -> dict:
	fix = {"label": label}
	if field:
		fix["field"] = field
	if doctype:
		fix["doctype"] = doctype
	return {"code": code, "message": message, "fix": fix}


def missing(facts: Facts) -> list[dict]:
	"""Each piece still missing, in the order to fix them; empty once people can use Dockethand.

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
							"No base URL is set for the OpenAI-compatible provider. "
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
		if facts.refusal:
			pieces.append(_refusal_piece(facts))
	if not facts.readable_doctypes and not facts.allowed_reports:
		pieces.append(
			_piece(
				"nothing_readable",
				_(
					"Dockethand may not read any records or reports. "
					"Add what it may read under Record types or Reports below."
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
					"Only Administrator can use Dockethand so far. "
					"Give the Dockethand User role to the people who should use it."
				),
				_("Open the user list"),
				doctype="User",
			)
		)
	return pieces


def _refusal_piece(facts: Facts) -> dict:
	if facts.refusal == MODEL_NOT_FOUND:
		message = _("The last question was refused by the provider: the model {0} was not found.").format(
			facts.model
		)
		return _piece(MODEL_NOT_FOUND, message, _("Go to Model"), field="model")
	if facts.refusal == ADDRESS_NOT_FOUND:
		message = _(
			"The last question was refused by the provider: nothing was found at {0} for the model {1}."
		).format(facts.base_url or _("the provider's address"), facts.model)
		return _piece(ADDRESS_NOT_FOUND, message, _("Go to Base URL"), field="base_url")
	message = _("The last question was refused by the provider: the key was not accepted.")
	return _piece(KEY_REJECTED, message, _("Go to API key"), field="api_key")


def gather() -> Facts:
	"""The facts `missing` decides on, read as `send_message` and the panel's boot data read them."""
	config = load_config()
	doc = frappe.get_single(SETTINGS)
	model = resolve_model(config.settings_provider, doc.model)
	return Facts(
		enabled=config.enabled,
		provider=config.settings_provider,
		model=model,
		has_key=bool(config.api_key),
		has_base_url=bool(config.base_url),
		replay=replay_on(),
		readable_doctypes=sum(1 for doctype in config.allowed_doctypes if doctype not in WRITE_ONLY),
		allowed_reports=len(config.allowed_reports),
		users=_users_with_role(),
		base_url=config.base_url,
		refusal=_standing_refusal(
			setup_fingerprint(config.settings_provider, model, config.base_url, config.api_key)
		),
	)


def _standing_refusal(fingerprint: str) -> str | None:
	"""The setup problem of the latest turn the provider refused, unless the provider, model, base URL
	or key has changed since (its fingerprint differs) or a model has answered a question since."""
	latest = frappe.get_all(
		TURN,
		filters={"setup_problem": ["in", sorted(PROVIDER_REFUSALS)]},
		fields=["setup_problem", "setup_fingerprint", "ended_at"],
		order_by="ended_at desc",
		limit=1,
	)
	if not latest or latest[0].setup_fingerprint != fingerprint:
		return None
	answered = frappe.get_all(
		TURN,
		filters={"status": "Completed", "answered_by": "Model", "ended_at": [">", latest[0].ended_at]},
		pluck="name",
		limit=1,
	)
	return None if answered else latest[0].setup_problem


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
