"""Running the site checks and reporting on them, apart from Frappe so it can be tested on its own.

A check names what it needs beyond the app (`Check.needs`). The caller says which of those needs this
site does not meet and why; a check with an unmet need is skipped, never run, so it cannot fail for a
reason that is only about what the site has been given.
"""

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

PASS = "PASS"
FAIL = "FAIL"
SKIP = "SKIP"
# What the demo seed gives a site: its users, items, suppliers, projects, prices and heats.
DEMO = "demo"
NEEDS_DEMO = "need the demo data"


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
			except Exception as error:
				outcome = Outcome(check.label, FAIL, f"{type(error).__name__}: {error}")
				after_failure()
		emit(outcome.line)
		outcomes.append(outcome)
	return outcomes


def failed(outcomes: Iterable[Outcome]) -> list[str]:
	return [outcome.label for outcome in outcomes if outcome.status == FAIL]


def summary(outcomes: Iterable[Outcome]) -> str:
	"""The last line: how many of the checks that ran passed, and how many were skipped and why.

	With nothing skipped it is exactly "N of N checks passed", as it has always been on the demo site.
	"""
	outcomes = list(outcomes)
	ran = [outcome for outcome in outcomes if outcome.status != SKIP]
	passed = sum(outcome.status == PASS for outcome in ran)
	line = f"{passed} of {len(ran)} checks passed"
	reasons = Counter(outcome.detail for outcome in outcomes if outcome.status == SKIP)
	if not reasons:
		return line
	skipped = sum(reasons.values())
	if len(reasons) == 1:
		return f"{line}, {skipped} skipped (they {next(iter(reasons))})"
	parts = ", ".join(f"{count} {reason}" for reason, count in reasons.most_common())
	return f"{line}, {skipped} skipped ({parts})"


def exit_code(outcomes: Iterable[Outcome]) -> int:
	return 1 if failed(outcomes) else 0
