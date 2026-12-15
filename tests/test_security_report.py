"""The site security check's grouping, summary line and exit code (dockethand/checks/report.py), and a
static guard that a check run on any site never acts as one of the demo's users."""

import ast
from pathlib import Path

from dockethand.checks import report
from dockethand.checks.report import DEMO, FAIL, NEEDS_DEMO, PASS, SKIP, Check, Outcome

SECURITY = Path(__file__).resolve().parents[1] / "dockethand" / "checks" / "security.py"
# The module constants naming demo users. Only checks marked as needing the demo data may use them.
DEMO_USERS = {"SUPERVISOR", "OWNER", "PROJECT_MANAGER", "PURCHASING", "MANAGING_DIRECTOR", "DOMAIN_CASES"}


def passes(detail: str = "ok"):
	return lambda: detail


def fails():
	def check() -> str:
		raise AssertionError("the supervisor saw a sales invoice")

	return check


def test_all_passed_is_the_demo_line() -> None:
	outcomes = [Outcome(f"check {n}", PASS, "ok") for n in range(143)]
	assert report.summary(outcomes) == "143 of 143 checks passed"
	assert report.exit_code(outcomes) == 0


def test_skipped_checks_are_counted_apart_with_their_reason() -> None:
	outcomes = [Outcome("a", PASS, "ok")] * 61 + [Outcome("b", SKIP, NEEDS_DEMO)] * 82
	assert report.summary(outcomes) == "61 of 61 checks passed, 82 skipped (they need the demo data)"
	assert report.exit_code(outcomes) == 0


def test_several_skip_reasons_are_each_counted() -> None:
	outcomes = [
		Outcome("a", PASS, "ok"),
		Outcome("b", SKIP, NEEDS_DEMO),
		Outcome("c", SKIP, NEEDS_DEMO),
		Outcome("d", SKIP, "need a company"),
	]
	assert report.summary(outcomes) == (
		"1 of 1 checks passed, 3 skipped (2 need the demo data, 1 need a company)"
	)


def test_a_failure_exits_1_and_is_named() -> None:
	outcomes = [Outcome("a", PASS, "ok"), Outcome("b", FAIL, "AssertionError: x"), Outcome("c", SKIP, "r")]
	assert report.summary(outcomes).startswith("1 of 2 checks passed")
	assert report.failed(outcomes) == ["b"]
	assert report.exit_code(outcomes) == 1


def test_a_check_with_an_unmet_need_never_runs() -> None:
	ran: list[str] = []

	def demo_only() -> str:
		ran.append("demo")
		return "ok"

	lines: list[str] = []
	outcomes = report.run_checks(
		[Check("anywhere", passes("fine")), Check("demo only", demo_only, (DEMO,))],
		{DEMO: NEEDS_DEMO},
		emit=lines.append,
	)
	assert ran == []
	assert [outcome.status for outcome in outcomes] == [PASS, SKIP]
	assert lines == ["PASS  anywhere: fine", "SKIP  demo only: need the demo data"]


def test_every_check_runs_when_every_need_is_met() -> None:
	outcomes = report.run_checks(
		[Check("anywhere", passes()), Check("demo only", passes(), (DEMO,))], {}, emit=lambda line: None
	)
	assert [outcome.status for outcome in outcomes] == [PASS, PASS]


def test_a_failing_check_is_reported_and_the_rest_still_run() -> None:
	cleared: list[int] = []
	lines: list[str] = []
	outcomes = report.run_checks(
		[Check("first", fails()), Check("second", passes())],
		{},
		after_failure=lambda: cleared.append(1),
		emit=lines.append,
	)
	assert lines == ["FAIL  first: AssertionError: the supervisor saw a sales invoice", "PASS  second: ok"]
	assert cleared == [1]
	assert report.exit_code(outcomes) == 1


def _names(node: ast.AST) -> set[str]:
	return {child.id for child in ast.walk(node) if isinstance(child, ast.Name)}


def test_checks_for_any_site_never_act_as_a_demo_user() -> None:
	"""Each `Check(...)` in security.py, unlike `_demo(...)`, must not reach a demo user constant,
	directly or through the module's functions it calls, or it would fail on a site without the demo."""
	tree = ast.parse(SECURITY.read_text(encoding="utf-8"))
	functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}

	def reaches_demo_user(names: set[str], seen: set[str]) -> bool:
		if names & DEMO_USERS:
			return True
		for name in names & set(functions) - seen:
			seen.add(name)
			if reaches_demo_user(_names(functions[name]), seen):
				return True
		return False

	generic = [
		node
		for node in ast.walk(tree)
		if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Check"
	]
	assert len(generic) > 20
	offenders = [
		ast.unparse(node.args[0])
		for node in generic
		if reaches_demo_user(_names(node.args[1]), {"_demo", "checks", "write_checks"})
	]
	assert offenders == []
