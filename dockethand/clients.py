"""Builds the LLM client a session uses, from the provider and model it pinned and the settings.

One client owns one HTTP connection pool, so a worker process builds each client once and reuses
it for every turn. The provider modules are imported only when their client is first built, so a
missing SDK or adapter fails that provider alone.
"""

import hashlib
import json
import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import frappe

from dockethand.agent.llm import (
	NO_KEY,
	AssistantTurn,
	LLMClient,
	LLMNotConfigured,
	ScriptedClient,
)
from dockethand.agent.replay import ReplayClient, ReplayScript
from dockethand.defaults import ANTHROPIC, GEMINI, OPENAI_COMPATIBLE, REPLAY_MODEL, SCRIPTED
from dockethand.settings import Config

# Replies for the scripted provider when the site config names no script: one tool round for a
# reorder question, and a plain answer for anything else. They name no record, so they fit any site.
DEFAULT_SCRIPT: dict[str, Any] = {
	"pause_ms": 120,
	"scripts": [
		{
			"match": "reorder",
			"turns": [
				{
					"chunks": ["Checking reorder levels now."],
					"tool_calls": [{"id": "call_reorder_1", "name": "get_reorder_status", "input": {}}],
				},
				{
					"chunks": [
						"That is what the reorder levels show. ",
						"This answer is scripted: Dockethand is in scripted mode and called no model.",
					]
				},
			],
		},
		{
			"turns": [
				{
					"chunks": [
						"Dockethand is in scripted mode, ",
						"so it plays recorded replies and calls no model. ",
						"Ask what needs reordering to see a tool call.",
					]
				}
			]
		},
	],
}

_cache: dict[tuple, LLMClient] = {}


class UnavailableClient:
	"""Stands in for a client that could not be built, so the turn fails the usual way."""

	def __init__(self, reason: str, problem: str | None = None) -> None:
		self.reason = reason
		# One of `llm.SETUP_PROBLEMS`, recorded on the turn, when the cause is one of them.
		self.problem = problem

	def stream_turn(self, **_: Any) -> AssistantTurn:
		raise LLMNotConfigured(self.reason, reason=self.problem)


class PacedClient:
	"""Plays a client's text at a readable pace; used with the scripted client so a scripted turn
	streams like a real one and can be stopped part way."""

	def __init__(self, inner: LLMClient, pause_seconds: float) -> None:
		self.inner = inner
		self.pause_seconds = pause_seconds

	def stream_turn(self, *, on_text: Callable[[str], None], **kwargs: Any) -> AssistantTurn:
		def paced(chunk: str) -> None:
			time.sleep(self.pause_seconds)
			on_text(chunk)

		return self.inner.stream_turn(on_text=paced, **kwargs)


# The demo's replay script, played when the site config key `dockethand_replay` is set
# (`bench dockethand-replay on`).
REPLAY_SCRIPT = Path(__file__).resolve().parent / "demo" / "data" / "replay.json"


def replay_client() -> LLMClient:
	"""A fresh replay client. Each question it answers is logged to logs/dockethand.log, which the
	operator can follow; nothing in the panel says the answer was replayed."""
	from frappe.config import get_site_config

	from dockethand.boot import is_demo_site
	from dockethand.starter_prompts import role_prompts

	script = ReplayScript.from_data(json.loads(REPLAY_SCRIPT.read_text(encoding="utf-8")))
	# For rehearsing Stop: a slower pace, set in site config and never in the committed script.
	pause_ms = int(get_site_config().get("dockethand_replay_pause_ms") or script.pause_ms)
	logger = frappe.logger("dockethand", allow_site=True)
	# Frappe's loggers keep only errors outside developer mode; this line is for the operator.
	logger.setLevel(logging.INFO)

	def log(asked: str, key: str | None) -> None:
		logger.info(f"replay: {key or 'fallback'} for {frappe.session.user}: {asked[:120]!r}")

	# The script answers only the demo's questions, so off the demo site the fallback suggests none.
	suggestions = (
		tuple(role_prompts(frappe.get_roles(), demo=True, can_answer=lambda needs: True))
		if is_demo_site()
		else ()
	)
	client = ReplayClient(script, on_play=log, suggestions=suggestions)
	return PacedClient(client, pause_ms / 1000) if pause_ms > 0 else client


def scripted_client(model: str = "") -> LLMClient:
	"""A fresh scripted client. A turn accepted for the replay model gets the replay client: whether
	replay was on was decided when the message was accepted. Otherwise the script comes from the site
	config key `dockethand_script`: an object, or the path of a JSON file relative to the site folder.
	Without it the default runs."""
	if model == REPLAY_MODEL:
		return replay_client()
	script = frappe.conf.get("dockethand_script") or DEFAULT_SCRIPT
	if isinstance(script, str):
		with open(frappe.get_site_path(script), encoding="utf-8") as handle:
			script = json.load(handle)
	client = ScriptedClient.from_data({"scripts": script["scripts"]})
	pause = float(script.get("pause_ms") or 0) / 1000
	return PacedClient(client, pause) if pause > 0 else client


def build_client(provider: str, model: str, config: Config) -> LLMClient:
	"""The client for a session's pinned provider and model, built once per worker process.

	The provider and model were decided when the message was accepted; this only builds them, so a
	worker never second-guesses that decision with its own reading of the settings. The scripted
	client keeps state per turn, so it is built fresh each time.
	"""
	if provider == SCRIPTED:
		return scripted_client(model)
	if not config.can_run(provider, model):
		return UnavailableClient(f"provider {provider} is not configured", _missing(provider, model, config))
	key_hash = hashlib.sha256(config.api_key.encode("utf-8")).hexdigest()
	cache_key = (provider, model, config.effort, config.base_url, config.anthropic_fallbacks, key_hash)
	client = _cache.get(cache_key)
	if client is None:
		try:
			client = new_client(provider, model, config)
		except LLMNotConfigured as error:
			return UnavailableClient(str(error), error.reason)
		except (ImportError, ValueError) as error:
			return UnavailableClient(f"could not build the {provider} client: {type(error).__name__}")
		_cache[cache_key] = client
	return client


def _missing(provider: str, model: str, config: Config) -> str | None:
	"""`NO_KEY` when the settings name this provider and model and lack only its key."""
	same = provider == (config.settings_provider or config.provider)
	needs_key = provider not in (OPENAI_COMPATIBLE, SCRIPTED)
	return NO_KEY if same and needs_key and model and not config.api_key else None


def new_client(provider: str, model: str, config: Config) -> LLMClient:
	"""A new client for a provider that calls a model. Raises `LLMNotConfigured` for a key that cannot
	be sent, and `ImportError` or `ValueError` for a client that cannot be built."""
	if provider == ANTHROPIC:
		from dockethand.agent.anthropic_client import AnthropicClient

		return AnthropicClient(
			api_key=config.api_key,
			model=model,
			effort=config.effort,
			base_url=config.base_url or None,
			fallbacks=config.anthropic_fallbacks,
		)
	if provider in (GEMINI, OPENAI_COMPATIBLE):
		# Not yet on every branch; imported here so its absence only fails these providers.
		from dockethand.agent import openai_client

		return openai_client.OpenAICompatibleClient(
			api_key=config.api_key,
			model=model,
			base_url=config.base_url or None,
			effort=config.effort,
			provider=openai_client.GEMINI if provider == GEMINI else openai_client.GENERIC,
		)
	raise ValueError(f"unknown provider {provider}")
