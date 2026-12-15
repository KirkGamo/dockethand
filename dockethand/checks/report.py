"""Running the site checks and reporting on them, apart from Frappe so it can be tested on its own.

A check names what it needs beyond the app (`Check.needs`). The caller says which of those needs this
site does not meet and why; a check with an unmet need is skipped, never run. A check can also find,
once it runs, that the site does not give it what its meaning rests on (a record type off Dockethand's
allowlist, a permission ERPNext no longer ships), and raise `Skipped` with the reason. Either way it
cannot pass or fail for a reason that is only about what the site has been given.
"""

from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, MutableMapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

PASS = "PASS"
FAIL = "FAIL"
SKIP = "SKIP"
# What the demo seed gives a site: its users, items, suppliers, projects, prices and heats.
DEMO = "demo"
NEEDS_DEMO = "need the demo data"
NOTHING_RAN = "No check could run on this site, so nothing was checked"
# Users every site has; any other user a check acts as must exist.
BUILT_IN_USERS = ("Administrator", "Guest")


class Skipped(Exception):
	"""Raised by a check whose premise this site does not meet. The message is the reason, written to
	follow a count ("need Sales Invoice on Dockethand's allowlist")."""


class GhostUser(AssertionError):
	"""A check tried to act as a user that does not exist, who would hold no roles and be refused
	everything, so any refusal it saw would prove nothing."""


def require_user(user: str, exists: Callable[[str], bool]) -> str:
	if user not in BUILT_IN_USERS and not exists(user):
		raise GhostUser(f"{user} does not exist on this site, so acting as them proves nothing")
	return user


@dataclass(frozen=True)
class Check:
	label: str
	run: Callable[[], str]
	needs: tuple[str, ...] = ()


@dataclass(frozen=True)
class Outcome:
	label: str
	status: str
	# What the check found, why it failed, or, when skipped, the unmet need's reason.
	detail: str

	@property
	def line(self) -> str:
		return f"{self.status}  {self.label}: {self.detail}"


def skip_reason(check: Check, unmet: Mapping[str, str]) -> str | None:
	"""The reason for the first need of the check this site does not meet, or None to run it."""
	for need in check.needs:
		if need in unmet:
			return unmet[need]
	return None


def run_checks(
	checks: Iterable[Check],
	unmet: Mapping[str, str],
	*,
	after_failure: Callable[[], None] = lambda: None,
	emit: Callable[[str], None] = print,
) -> list[Outcome]:
	"""Run each check whose needs are met, in order, printing one line per check as it ends."""
	outcomes = []
	for check in checks:
		reason = skip_reason(check, unmet)
		if reason is not None:
			outcome = Outcome(check.label, SKIP, reason)
		else:
			try:
				outcome = Outcome(check.label, PASS, check.run())
			except Skipped as skipped:
				outcome = Outcome(check.label, SKIP, str(skipped))
				after_failure()
			except Exception as error:
				outcome = Outcome(check.label, FAIL, f"{type(error).__name__}: {error}")
				after_failure()
		emit(outcome.line)
		outcomes.append(outcome)
	return outcomes


def failed(outcomes: Iterable[Outcome]) -> list[str]:
	return [outcome.label for outcome in outcomes if outcome.status == FAIL]


def ran(outcomes: Iterable[Outcome]) -> int:
	return sum(outcome.status != SKIP for outcome in outcomes)


def summary(outcomes: Iterable[Outcome]) -> str:
	"""The last line: how many of the checks that ran passed, and how many were skipped and why.

	With nothing skipped it is exactly "N of N checks passed", as it has always been on the demo site.
	"""
	outcomes = list(outcomes)
	passed = sum(outcome.status == PASS for outcome in outcomes)
	reasons = Counter(outcome.detail for outcome in outcomes if outcome.status == SKIP)
	line = f"{passed} of {ran(outcomes)} checks passed" if ran(outcomes) else NOTHING_RAN
	if not reasons:
		return line
	skipped = sum(reasons.values())
	if len(reasons) == 1:
		return f"{line}, {skipped} skipped (they {next(iter(reasons))})"
	parts = ", ".join(f"{count} {reason}" for reason, count in reasons.most_common())
	return f"{line}, {skipped} skipped ({parts})"


def exit_code(outcomes: Iterable[Outcome]) -> int:
	"""1 if any check failed, or if none could run: a run that checked nothing must not look clean."""
	outcomes = list(outcomes)
	return 1 if failed(outcomes) or not ran(outcomes) else 0


@contextmanager
def config_value(conf: MutableMapping[str, Any], key: str, value: Any) -> Iterator[None]:
	"""Set `conf[key]` for the duration, then put back what was there, including no key at all."""
	had, previous = key in conf, conf.get(key)
	conf[key] = value
	try:
		yield
	finally:
		if had:
			conf[key] = previous
		else:
			conf.pop(key, None)
