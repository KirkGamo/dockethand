"""The "Test the connection" button on Dockethand Settings.

It makes one small request with the saved settings, chosen so the provider generates nothing (a model
lookup or a model list, see `check_connection` on each client), and says in words what came back. The
answer carries an outcome code and a sentence, never the key or the provider's reply; anything the
administrator may need beyond that goes to the Error Log.
"""

import frappe
from frappe.rate_limiter import rate_limit

from dockethand.access import sees_every_user
from dockethand.agent.llm import (
	ADDRESS_NOT_FOUND,
	KEY_REJECTED,
	MODEL_NOT_FOUND,
	NO_KEY,
	RATE_LIMITED,
	UNEXPECTED,
	UNREACHABLE,
	WORKS,
	ConnectionCheck,
	LLMNotConfigured,
)
from dockethand.clients import new_client
from dockethand.defaults import KEY_ENVIRONMENT, OPENAI_COMPATIBLE, SCRIPTED, resolve_model
from dockethand.readiness import PROVIDER_NAMES
from dockethand.settings import SETTINGS, Config, load_config, replay_on
from dockethand.translate import _

# What the button reports when no request is made.
SCRIPTED_PROVIDER = "scripted"
REPLAY = "replay"
NO_MODEL = "no_model"
NO_BASE_URL = "no_base_url"


def provider_name(provider: str) -> str:
	return PROVIDER_NAMES.get(provider, _("the model server"))


def _first(text: str) -> str:
	"""A name placed at the start of a sentence."""
	return text[:1].upper() + text[1:]


def outcome_message(outcome: str, provider: str, model: str, base_url: str) -> str:
	"""The sentence the administrator reads for an outcome."""
	name = provider_name(provider)
	if outcome == WORKS:
		return _("The connection works: {0} accepted the request for the model {1}.").format(name, model)
	if outcome == KEY_REJECTED:
		if provider in KEY_ENVIRONMENT:
			return _("{0} did not accept the key. Check API key, or the {1} environment variable.").format(
				_first(name), KEY_ENVIRONMENT[provider]
			)
		return _("{0} did not accept the key. Check API key.").format(_first(name))
	if outcome == MODEL_NOT_FOUND:
		return _("{0} did not find the model {1}. Check the model name.").format(_first(name), model)
	if outcome == ADDRESS_NOT_FOUND:
		return _("Nothing was found at {0} for the model {1}. Check Base URL.").format(
			base_url or _("the provider's address"), model
		)
	if outcome == UNREACHABLE:
		return _(
			"Dockethand couldn't reach {0}. Check that the server can reach it and that Base URL is "
			"right, then try again."
		).format(name)
	if outcome == RATE_LIMITED:
		return _("{0} accepted the key but is limiting requests just now. Try again in a minute.").format(
			_first(name)
		)
	if outcome == NO_KEY:
		return _("No API key is set for {0}, so there is nothing to test. Enter one in API key.").format(name)
	if outcome == NO_MODEL:
		return _("No model is chosen, so there is nothing to test. Enter one in Model.")
	if outcome == NO_BASE_URL:
		return _("No base URL is set, so there is nothing to test. Enter one in Base URL.")
	if outcome == SCRIPTED_PROVIDER:
		return _("The provider is scripted, so Dockethand calls no model and there is nothing to test.")
	if outcome == REPLAY:
		return _(
			"Replay mode is on, so Dockethand calls no model and there is nothing to test. "
			"Turn replay off to test {0}."
		).format(name)
	return _("{0} answered in a way Dockethand doesn't recognise. The Error Log has the details.").format(
		_first(name)
	)


def run_check(config: Config, model: str) -> ConnectionCheck:
	"""Check the settings' provider and model with one request, or say why no request is made."""
	provider = config.settings_provider or config.provider
	if replay_on():
		return ConnectionCheck(REPLAY)
	if provider == SCRIPTED:
		return ConnectionCheck(SCRIPTED_PROVIDER)
	if provider == OPENAI_COMPATIBLE and not config.base_url:
		return ConnectionCheck(NO_BASE_URL)
	if not model:
		return ConnectionCheck(NO_MODEL)
	if provider != OPENAI_COMPATIBLE and not config.api_key:
		return ConnectionCheck(NO_KEY)
	try:
		client = new_client(provider, model, config)
	except LLMNotConfigured as error:
		return ConnectionCheck(error.reason or UNEXPECTED, str(error))
	except (ImportError, ValueError) as error:
		return ConnectionCheck(UNEXPECTED, f"could not build the client: {type(error).__name__}")
	try:
		return client.check_connection()
	finally:
		close = getattr(client, "close", None)
		if close is not None:
			close()


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=60, ip_based=False, user_based=True)
def test_connection() -> dict:
	"""Test the saved provider settings. System Managers only; POST, because it calls the provider.

	Returns `{outcome, message}`. The outcome is `works`, one of the setup problems
	(`key_rejected`, `model_not_found`, `address_not_found`, `no_key`), `no_model`, `no_base_url`,
	`unreachable`, `rate_limited`, `unexpected`, or `scripted` or `replay` when no model is called.
	"""
	if not sees_every_user(frappe.session.user):
		raise frappe.PermissionError(_("Only a System Manager can test Dockethand's connection."))
	config = load_config()
	provider = config.settings_provider or config.provider
	model = resolve_model(provider, frappe.get_single(SETTINGS).model)
	result = run_check(config, model)
	if result.outcome in (UNEXPECTED, UNREACHABLE) and result.detail:
		# The detail never holds the key: each client replaces it, or leaves the provider's text out.
		frappe.log_error(title="Dockethand connection test", message=result.detail)
	return {
		"outcome": result.outcome,
		"message": outcome_message(result.outcome, provider, model, config.base_url),
	}
