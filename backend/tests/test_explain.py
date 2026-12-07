from backend.app.fusion import explain as ex

ZERO = {"instruments": 0, "seismoscopes": 0, "citizens": 0, "coherence": 0}


def test_roman():
    assert ex.roman(6) == "VI" and ex.roman(1) == "I" and ex.roman(12) == "XII"


def test_history_entries_one_per_changed_component_with_running_score():
    new = {"instruments": 39, "seismoscopes": 7, "citizens": 0, "coherence": 0}
    reasons = {"instruments": "6 stations agree", "seismoscopes": "SC-02 Molyko matches"}
    out = ex.history_entries(ZERO, new, reasons, ms=1000)
    assert out == [
        {"ms": 1000, "score": 39, "delta": 39, "component": "instruments", "reason": "6 stations agree"},
        {"ms": 1000, "score": 46, "delta": 7, "component": "seismoscopes", "reason": "SC-02 Molyko matches"},
    ]


def test_history_entries_ignore_unchanged_and_handle_missing_old():
    assert ex.history_entries(ZERO, ZERO, {}, ms=1) == []
    out = ex.history_entries(None, {**ZERO, "citizens": 3}, {"citizens": "x"}, ms=1)
    assert out[0]["delta"] == 3


def test_append_history_merges_same_component_within_window():
    h = [{"ms": 0, "score": 10, "delta": 4, "component": "citizens", "reason": "a"}]
    h = ex.append_history(h, [{"ms": 5_000, "score": 12, "delta": 2, "component": "citizens", "reason": "b"}])
    assert h == [{"ms": 5_000, "score": 6, "delta": 6, "component": "citizens", "reason": "b"}]
    h = ex.append_history(h, [{"ms": 60_000, "score": 13, "delta": 1, "component": "citizens", "reason": "c"}])
    assert len(h) == 2


def test_append_history_score_is_running_total_in_timeline_order():
    h = []
    for ms, comp, d in [(0, "instruments", 39), (1, "citizens", 5), (2, "coherence", 7), (3, "citizens", 4)]:
        h = ex.append_history(h, [{"ms": ms, "score": 0, "delta": d, "component": comp, "reason": "r"}])
    assert [(x["component"], x["delta"], x["score"]) for x in h] == [
        ("instruments", 39, 39), ("citizens", 9, 48), ("coherence", 7, 55)]


def test_append_history_never_merges_offline_but_folds_citizen_summaries():
    h = [{"ms": 0, "score": 40, "delta": 40, "component": "instruments", "reason": "a"}]
    h = ex.append_history(h, [{"ms": 1_000, "score": 38, "delta": -2, "component": "instruments",
                               "reason": "Station BAK went offline; location uncertainty grew to 7 km"}])
    h = ex.append_history(h, [{"ms": 2_000, "score": 39, "delta": 1, "component": "instruments", "reason": "b"}])
    assert [x["delta"] for x in h] == [40, -2, 1]
    c = [{"ms": 0, "score": 20, "delta": 20, "component": "citizens", "reason": "20 consistent reports from 4 quarters"}]
    c = ex.append_history(c, [{"ms": 1_000, "score": 29, "delta": 9, "component": "citizens",
                               "reason": "41 consistent reports from 6 quarters · 1 prank rejected"}])
    assert len(c) == 1 and c[0]["delta"] == 29 and c[0]["reason"].endswith("1 prank rejected")


def test_append_history_folds_interleaved_wobbles_and_drops_zero():
    h = [{"ms": 0, "score": 60, "delta": 1, "component": "coherence", "reason": "a"}]
    h = ex.append_history(h, [{"ms": 1_000, "score": 61, "delta": 1, "component": "citizens", "reason": "c"}])
    h = ex.append_history(h, [{"ms": 2_000, "score": 60, "delta": -1, "component": "coherence", "reason": "a2"}])
    assert [x["component"] for x in h] == ["citizens"]


def test_reason_texts_are_plain_english():
    assert ex.instruments_reason(3, 0.18, 2.1, []) == "3 stations agree on the location (RMS 0.18 s)"
    assert ex.instruments_reason(5, 0.1, 6.2, ["BAK"]) == "Station BAK went offline; location uncertainty grew to 6 km"
    assert ex.scopes_reason(["Bokwango", "Molyko", "Ekona", "Muea", "Tiko"], 5) ==         "5 of 5 nearby seismoscopes agree (Bokwango, Molyko, Ekona, Muea, Tiko)"
    assert ex.scopes_reason(["Bokwango"], 3) == "1 of 3 nearby seismoscopes agrees (Bokwango)"
    assert ex.scopes_reason([], 2) == "No nearby seismoscope reading matches the predicted intensity"
    assert ex.citizens_reason(21, 4) == "21 consistent reports from 4 quarters"
    assert ex.citizens_reason(41, 6, 1) == "41 consistent reports from 6 quarters · 1 prank rejected"
    assert ex.citizens_reason(41, 6, 2, 2) == "41 consistent reports from 6 quarters · 2 pranks rejected · 2 duplicates merged"
    assert ex.citizens_reason(1, 1) == "1 consistent report from 1 quarter"
    assert ex.coherence_reason(0.62) == "Felt reports fit the expected fall-off with distance (average miss 0.6 MMI)"


def base_facts(**kw):
    facts = dict(crowd_only=False, scopes_triggered_near=2, n_online_stations=6, silent_quarters=[],
                 offline_stations=[], crowd_median_residual=0.2, scope_conflicts=[], unsupported_signs={},
                 too_early_ids=[])
    facts.update(kw)
    return facts


def test_no_issues_when_all_good():
    assert ex.evidence_issues(**base_facts()) == []


def test_each_rule_produces_its_issue():
    issues = ex.evidence_issues(**base_facts(
        scopes_triggered_near=0, n_online_stations=2, silent_quarters=["Great Soppo"],
        offline_stations=[("BAK", 47)], crowd_median_residual=2.1,
        scope_conflicts=[("SC-03", "Limbe")], unsupported_signs={"ash": 3}, too_early_ids=[4, 9],
    ))
    texts = {i["text"]: (i["kind"], i["severity"]) for i in issues}
    assert texts == {
        "No seismoscope confirmation near the epicenter": ("missing", "low"),
        "Location from 2 stations only, low accuracy": ("missing", "high"),
        "No reports yet from Great Soppo": ("missing", "low"),
        "BAK offline for 47 min": ("missing", "low"),
        "People report stronger shaking than instruments suggest": ("conflict", "high"),
        "SC-03 Limbe reading inconsistent with location": ("conflict", "low"),
        "3 people report ash; no instrument signal": ("conflict", "high"),
        "2 reports timed before the event started": ("conflict", "low"),
    }
    assert next(i for i in issues if i["text"].startswith("2 reports"))["refs"] == [4, 9]


def test_silent_scope_is_a_low_missing_issue():
    issues = ex.evidence_issues(**base_facts(silent_scopes=[("SC-03", "Limbe", 3)]))
    assert issues == [{"kind": "missing", "severity": "low", "text": "SC-03 Limbe did not trigger (expected MMI III)",
                       "refs": ["SC-03"]}]


def test_has_high_issue():
    assert ex.has_high_issue([{"severity": "low"}, {"severity": "high"}])
    assert not ex.has_high_issue([{"severity": "low"}])
