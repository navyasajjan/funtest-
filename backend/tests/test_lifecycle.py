"""Case lifecycle rules (T-GEN-2/3/5/6/7), without a database."""
from app.engine.generate import CaseSpec
from app.testcases.lifecycle import flips, is_flaky, plan_sync

STEPS = [{"do": "goto", "url": "https://a.test/"}, {"do": "click", "target": {"role": "button", "name": "Go", "css": "#go"}}]


def spec(key="button:/:Go", steps=STEPS):
    return CaseSpec(key, "t", "button", "button_responds", steps, {"dom_changes": True})


def case(id=1, key="button:/:Go", status="active", source="rule", last_model=1, steps=STEPS):
    return {"id": id, "key": key, "status": status, "source": source, "last_model": last_model, "steps": steps,
            "expected": {"dom_changes": True}}


def test_first_discover_inserts_everything_as_new():
    p = plan_sync([], [spec("a"), spec("b")], 1)
    assert [s.key for s in p.inserts] == ["a", "b"] and p.counts["new"] == 2


def test_seen_again_unchanged_becomes_active():
    p = plan_sync([case(status="new")], [spec()], 2)
    assert p.updates[0][1]["status"] == "active" and "changed_at" not in p.updates[0][1]


def test_moved_locator_marks_changed_then_active_when_stable():
    moved = [STEPS[0], {"do": "click", "target": {"role": "button", "name": "Go", "css": "#go-btn"}}]
    p = plan_sync([case()], [spec(steps=moved)], 2)
    cols = p.updates[0][1]
    assert cols["status"] == "changed" and cols["steps"] == moved and cols["changed_at"] == "now"
    p2 = plan_sync([case(status="changed", steps=moved, last_model=2)], [spec(steps=moved)], 3)
    assert p2.updates[0][1]["status"] == "active"


def test_missing_once_is_kept_missing_twice_is_obsolete():
    assert plan_sync([case(last_model=1)], [], 2).updates == []
    assert plan_sync([case(last_model=1)], [], 2).counts["missing_once"] == 1
    p = plan_sync([case(last_model=1)], [], 3)
    assert p.updates == [(1, {"status": "obsolete"})]


def test_obsolete_case_that_comes_back_is_revived():
    p = plan_sync([case(status="obsolete", last_model=1)], [spec()], 4)
    assert p.updates[0][1]["status"] == "active"


def test_disabled_and_quarantined_are_never_switched_by_discover():
    for st in ("disabled", "quarantined"):
        p = plan_sync([case(status=st)], [spec()], 2)
        assert "status" not in p.updates[0][1]
    assert plan_sync([case(status="disabled", last_model=1)], [], 5).updates == []


def test_user_cases_are_never_rewritten_or_retired():
    mine = case(source="user", steps=[{"do": "goto", "url": "https://a.test/mine"}])
    p = plan_sync([mine], [spec(steps=STEPS)], 2)
    cols = p.updates[0][1]
    assert "steps" not in cols and "title" not in cols
    assert plan_sync([case(source="user", last_model=1)], [], 9).updates == []


def test_flips_and_flaky():
    assert flips(["PASS", "FAIL", "PASS", "FAIL"]) == 3
    assert flips(["PASS", "INCONCLUSIVE", "PASS", "BLOCKED"]) == 0      # only PASS/FAIL count
    assert is_flaky(["PASS", "FAIL", "PASS", "FAIL"])
    assert not is_flaky(["PASS", "PASS", "FAIL", "FAIL", "FAIL"])          # broke once and stayed broken: a real failure
    assert not is_flaky(["PASS", "FAIL", "PASS", "FAIL", "FAIL", "FAIL", "FAIL", "FAIL"])  # only the last 5 count
