"""The site security check's grouping, summary line and exit code (dockethand/checks/report.py), and a
static guard that a check run on any site never acts as one of the demo's users."""

import ast
from pathlib import Path

import pytest

from dockethand.checks import report
from dockethand.checks.report import DEMO, FAIL, NEEDS_DEMO, PASS, SKIP, Check, GhostUser, Outcome, Skipped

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


def test_a_check_can_find_its_premise_unmet_and_skip() -> None:
	def premise_unmet() -> str:
		raise Skipped("need Sales Invoice on Dockethand's allowlist")

	lines: list[str] = []
	outcomes = report.run_checks(
		[Check("refused", premise_unmet), Check("other", passes())], {}, emit=lines.append
	)
	assert lines[0] == "SKIP  refused: need Sales Invoice on Dockethand's allowlist"
	assert (
		report.summary(outcomes)
		== "1 of 1 checks passed, 1 skipped (they need Sales Invoice on Dockethand's allowlist)"
	)
	assert report.exit_code(outcomes) == 0


def test_nothing_able_to_run_is_not_a_clean_result() -> None:
	outcomes = [Outcome("a", SKIP, NEEDS_DEMO), Outcome("b", SKIP, NEEDS_DEMO)]
	assert report.summary(outcomes) == (
		"No check could run on this site, so nothing was checked, 2 skipped (they need the demo data)"
	)
	assert report.exit_code(outcomes) == 1
	assert report.exit_code([]) == 1


def test_acting_as_a_user_who_does_not_exist_fails() -> None:
	known = {"kiri.hemara@tasmanridge.example.com"}
	assert report.require_user("kiri.hemara@tasmanridge.example.com", known.__contains__)
	for built_in in ("Administrator", "Guest"):
		assert report.require_user(built_in, lambda user: False) == built_in
	with pytest.raises(GhostUser, match="does not exist on this site"):
		report.require_user("sione.tupou@tasmanridge.example.com", known.__contains__)


def test_a_ghost_user_fails_the_check_instead_of_passing_a_refusal() -> None:
	def refusal_as_ghost() -> str:
		report.require_user("nobody@example.com", lambda user: False)
		return "PermissionError"

	outcomes = report.run_checks([Check("ghost", refusal_as_ghost)], {}, emit=lambda line: None)
	assert outcomes[0].status == FAIL
	assert "nobody@example.com does not exist" in outcomes[0].detail


def test_a_config_value_is_set_for_the_run_and_put_back() -> None:
	conf = {"disable_global_search": 0}
	with report.config_value(conf, "disable_global_search", 1):
		assert conf["disable_global_search"] == 1
	assert conf == {"disable_global_search": 0}

	absent: dict = {}
	with report.config_value(absent, "disable_global_search", 1):
		assert absent["disable_global_search"] == 1
	assert absent == {}


def test_a_config_value_is_put_back_when_the_run_fails() -> None:
	conf: dict = {}
	with pytest.raises(RuntimeError), report.config_value(conf, "disable_global_search", 1):
		raise RuntimeError("setting up failed")
	assert conf == {}


def test_global_search_is_off_around_set_up_and_clean_up() -> None:
	"""`run()` must switch indexing off before it builds the checks and keep it off until the rollback,
	so no record the checks make is queued for search."""
	tree = ast.parse(SECURITY.read_text(encoding="utf-8"))
	run = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run")
	withs = [n for n in ast.walk(run) if isinstance(n, ast.With)]
	guarded = [
		w
		for w in withs
		if any(
			isinstance(item.context_expr, ast.Call)
			and getattr(item.context_expr.func, "id", None) == "config_value"
			and any(
				isinstance(a, ast.Constant) and a.value == "disable_global_search"
				for a in item.context_expr.args
			)
			for item in w.items
		)
	]
	assert guarded, "run() does not switch global search off"
	inside = {
		n.func.id
		for w in guarded
		for n in ast.walk(w)
		if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
	}
	assert {"_set_up", "run_checks", "_clean_up"} <= inside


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
