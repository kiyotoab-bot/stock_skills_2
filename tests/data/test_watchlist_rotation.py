"""監視銘柄の入れ替え（KIK-793）."""

import datetime
import json

from src.data import watchlist_rotation as W
from src.data import dashboard_holdings as H

TODAY = datetime.date(2026, 12, 18)


def _write(d, name, syms):
    (d / f"{name}.json").write_text(json.dumps(syms), encoding="utf-8")


def _setup(tmp_path, prio=(), res=(), legacy=None):
    wl = tmp_path / "watchlists"
    wl.mkdir()
    if prio is not None:
        _write(wl, "priority", list(prio))
    if res is not None:
        _write(wl, "reserve", list(res))
    for k, v in (legacy or {}).items():
        _write(wl, k, v)
    return wl, tmp_path / "ledger.jsonl"


# --- 読む ------------------------------------------------------------------
def test_load_tiers_missing_files_are_empty(tmp_path):
    assert W.load_tiers(str(tmp_path)) == {"priority": [], "reserve": []}


def test_load_tiers_and_legacy_are_separate(tmp_path):
    wl, _ = _setup(tmp_path, ["A.T"], ["B.T"], {"ai_infra": ["C.T", "C.T"]})
    assert W.load_tiers(str(wl)) == {"priority": ["A.T"], "reserve": ["B.T"]}
    assert W.legacy_lists(str(wl)) == {"ai_infra": ["C.T"]}   # 重複は落とす


def test_entry_meta_keeps_first_added_on_through_moves():
    led = [{"date": "2026-10-01", "action": "add", "symbol": "A.T", "tier": "reserve", "reason": "r1", "source": "screen"},
           {"date": "2026-11-01", "action": "promote", "symbol": "A.T", "tier": "priority", "reason": "枠に紐づく"},
           {"date": "2026-10-05", "action": "add", "symbol": "B.T", "tier": "reserve", "reason": "x"},
           {"date": "2026-11-05", "action": "remove", "symbol": "B.T", "reason": "y"}]
    m = W.entry_meta(led)
    assert m["A.T"]["tier"] == "priority"
    assert m["A.T"]["added_on"] == "2026-10-01"
    assert m["A.T"]["moved_on"] == "2026-11-01"
    assert m["A.T"]["source"] == "screen"
    assert "B.T" not in m


def test_load_ledger_skips_broken_lines(tmp_path):
    p = tmp_path / "l.jsonl"
    p.write_text('{"symbol":"A.T","action":"add"}\nnot json\n{"x":1}\n', encoding="utf-8")
    assert [r["symbol"] for r in W.load_ledger(str(p))] == ["A.T"]
    assert W.load_ledger(str(tmp_path / "none.jsonl")) == []


# --- 点検の印 ---------------------------------------------------------------
def _ids(flags, sym):
    return {f["id"] for f in flags if f["symbol"] == sym}


def test_wr1_held_is_the_only_auto_remove():
    fl = W.review_flags({"priority": ["A.T"], "reserve": []}, held={"A.T"}, today=TODAY)
    assert _ids(fl, "A.T") == {"WR1"}
    assert fl[0]["propose_remove"] is True


def test_wr2_pressure_only_in_priority():
    dl = {"A.T": {"phase": "pressure", "label": "期日前"}, "B.T": {"phase": "pressure"}}
    notes = [{"symbol": s, "type": "observation", "date": "2026-12-10"} for s in ("A.T", "B.T")]
    fl = W.review_flags({"priority": ["A.T"], "reserve": ["B.T"]}, deadlines=dl, notes=notes, today=TODAY)
    assert _ids(fl, "A.T") == {"WR2"}
    assert _ids(fl, "B.T") == set()
    assert all(not f["propose_remove"] for f in fl)


def test_wr3_suspect_after_grace_or_unknown_date():
    led = [{"date": "2026-12-10", "action": "add", "symbol": "NEW.T", "tier": "reserve", "reason": "r"},
           {"date": "2026-11-01", "action": "add", "symbol": "OLD.T", "tier": "reserve", "reason": "r"}]
    infos = {s: {"forecast_suspect": True} for s in ("NEW.T", "OLD.T", "UNK.T")}
    fl = W.review_flags({"priority": [], "reserve": ["NEW.T", "OLD.T", "UNK.T"]},
                        infos=infos, ledger=led, today=TODAY)
    assert "WR3" not in _ids(fl, "NEW.T")
    assert "WR3" in _ids(fl, "OLD.T")
    assert "WR3" in _ids(fl, "UNK.T")


def test_wr4_stale_uses_latest_of_notes_screen_ledger():
    notes = [{"symbol": "A.T", "type": "observation", "date": "2026-08-01"}]
    fl = W.review_flags({"priority": ["A.T", "B.T", "C.T"], "reserve": []}, notes=notes,
                        screened={"B.T": "2026-12-14"}, today=TODAY)
    assert "WR4" in _ids(fl, "A.T")
    assert "WR4" not in _ids(fl, "B.T")
    assert "WR4" in _ids(fl, "C.T")          # 記録なし


def test_wr5_all_targets_resolved():
    notes = [{"id": "g1", "symbol": "A.T", "type": "target", "date": "2026-12-01"},
             {"id": "o1", "symbol": "A.T", "type": "observation", "date": "2026-12-05", "resolves": "g1"},
             {"id": "g2", "symbol": "B.T", "type": "target", "date": "2026-12-01"},
             {"id": "g3", "symbol": "B.T", "type": "target", "date": "2026-12-02"},
             {"id": "o2", "symbol": "B.T", "type": "observation", "date": "2026-12-05", "resolves": "g2"}]
    fl = W.review_flags({"priority": ["A.T", "B.T"], "reserve": []}, notes=notes, today=TODAY)
    assert "WR5" in _ids(fl, "A.T")
    assert "WR5" not in _ids(fl, "B.T")      # g3 が開いている


def test_check_watchlist_caps_and_flags():
    tiers = {"priority": [f"P{i}.T" for i in range(11)], "reserve": []}
    out = W.check_watchlist(tiers, [{"id": "WR4", "symbol": "P0.T"}])
    assert out[0]["id"] == "WR0" and out[0]["status"] == "WARN" and "11/10" in out[0]["detail"]
    assert out[1]["status"] == "WARN" and "P0.T" in out[1]["detail"]
    ok = W.check_watchlist({"priority": ["A.T"], "reserve": []})
    assert ok == [{"id": "WR0", "status": "PASS", "detail": "監視リスト 優先 1/10 / 控え 0/20"}]


# --- 検証 -------------------------------------------------------------------
def test_build_plan_cap_requires_pairing():
    tiers = {"priority": [f"P{i}.T" for i in range(10)], "reserve": []}
    bad = W.build_plan(tiers, [{"action": "add", "symbol": "N.T", "tier": "priority", "reason": "r"}])
    assert any("上限超過" in e for e in bad["errors"])
    ok = W.build_plan(tiers, [{"action": "add", "symbol": "N.T", "tier": "priority", "reason": "r"},
                              {"action": "demote", "symbol": "P0.T", "reason": "r"}])
    assert ok["errors"] == []
    assert "N.T" in ok["tiers"]["priority"] and ok["tiers"]["reserve"] == ["P0.T"]


def test_build_plan_rejects_inconsistent_changes():
    tiers = {"priority": ["A.T"], "reserve": ["B.T"]}
    errs = W.build_plan(tiers, [
        {"action": "add", "symbol": "A.T", "tier": "reserve", "reason": "r"},     # すでにいる
        {"action": "remove", "symbol": "Z.T", "reason": "r"},                     # いない
        {"action": "promote", "symbol": "A.T", "reason": "r"},                    # 2回目
        {"action": "demote", "symbol": "B.T", "reason": "r"},                     # 控えにいる
        {"action": "add", "symbol": "C.T", "reason": "r"},                        # tier なし
        {"action": "add", "symbol": "D.T", "tier": "reserve", "reason": " "},     # 理由なし
        {"action": "swap", "symbol": "E.T", "reason": "r"},
    ])["errors"]
    assert len(errs) == 7


# --- 反映 -------------------------------------------------------------------
def test_apply_requires_approval_and_valid_plan(tmp_path):
    wl, led = _setup(tmp_path, ["A.T"], [])
    ch = [{"action": "add", "symbol": "B.T", "tier": "reserve", "reason": "r"}]
    r = W.apply_plan(ch, str(wl), str(led), approved_by="", today=TODAY)
    assert r["applied"] is False and not led.exists()
    r = W.apply_plan([{"action": "remove", "symbol": "Z.T", "reason": "r"}], str(wl), str(led),
                     approved_by="推奨どおり", today=TODAY)
    assert r["applied"] is False and not led.exists()
    assert W.load_tiers(str(wl)) == {"priority": ["A.T"], "reserve": []}


def test_apply_writes_tiers_ledger_and_archives_legacy(tmp_path):
    wl, led = _setup(tmp_path, None, None, {"ai_infra": ["A.T", "C.T"], "default": ["B.T"]})
    ch = [{"action": "add", "symbol": "A.T", "tier": "priority", "reason": "枠", "source": "migration"},
          {"action": "add", "symbol": "B.T", "tier": "reserve", "reason": "控え", "source": "migration"}]
    r = W.apply_plan(ch, str(wl), str(led), approved_by="推奨どおり", today=TODAY, archive_legacy=True)
    assert r["applied"] and sorted(r["archived"]) == ["ai_infra", "default"]
    assert W.load_tiers(str(wl)) == {"priority": ["A.T"], "reserve": ["B.T"]}
    assert W.legacy_lists(str(wl)) == {}
    assert (wl / "archive" / "ai_infra.json").exists()            # 消さない
    recs = W.load_ledger(str(led))
    assert [(x["action"], x["symbol"], x["tier"]) for x in recs] == [("add", "A.T", "priority"), ("add", "B.T", "reserve")]
    assert recs[0]["approved_by"] == "推奨どおり" and recs[0]["date"] == "2026-12-18"
    # 2回目: 段の移動と外す
    r = W.apply_plan([{"action": "demote", "symbol": "A.T", "reason": "相場"},
                      {"action": "remove", "symbol": "B.T", "reason": "WR4"}],
                     str(wl), str(led), approved_by="推奨どおり", today=TODAY)
    assert W.load_tiers(str(wl)) == {"priority": [], "reserve": ["A.T"]}
    meta = W.entry_meta(W.load_ledger(str(led)))
    assert meta["A.T"]["tier"] == "reserve" and "B.T" not in meta


# --- ダッシュボード ----------------------------------------------------------
def test_dashboard_tiers_section():
    wls = {"priority": ["A.T"], "reserve": [], "legacy": ["Z.T"]}
    html = H.section_tiers(wls, {"A.T": {"added_on": "2026-12-18", "reason": "枠に紐づく", "source": "screen"}})
    assert "優先（1/10）" in html and "枠に紐づく" in html and "控え（0/20）" in html
    assert H.section_tiers({"legacy": ["Z.T"]}, {}) == ""


def test_section_watch_shows_tiers_then_other_lists():
    ctx = {"positions": [], "notes": [],
           "watchlists": {"priority": ["A.T"], "reserve": ["B.T"], "legacy": ["Z.T"]},
           "watchlist_meta": {}}
    html = H.section_watch(ctx)
    assert "優先（1/10）" in html and "その他のウォッチリスト（1本）" in html
    # 2段が無ければ従来どおり
    html = H.section_watch({"positions": [], "notes": [], "watchlists": {"legacy": ["Z.T"]}})
    assert "ウォッチリスト（1本）" in html and "優先" not in html


# --- 境界・追加（テストレビューの指摘） ----------------------------------------
def test_wr3_boundary_and_negative():
    led = [{"date": "2026-11-21", "action": "add", "symbol": "D27.T", "tier": "reserve", "reason": "r"},
           {"date": "2026-11-20", "action": "add", "symbol": "D28.T", "tier": "reserve", "reason": "r"},
           {"date": "2026-11-01", "action": "add", "symbol": "OK.T", "tier": "reserve", "reason": "r"}]
    infos = {"D27.T": {"forecast_suspect": True}, "D28.T": {"forecast_suspect": True},
             "OK.T": {"forecast_suspect": False}}
    fl = W.review_flags({"priority": [], "reserve": ["D27.T", "D28.T", "OK.T"]}, infos=infos, ledger=led, today=TODAY)
    assert "WR3" not in _ids(fl, "D27.T")
    assert "WR3" in _ids(fl, "D28.T")
    assert "WR3" not in _ids(fl, "OK.T")


def test_wr4_boundary_and_ledger_dates_count():
    notes = [{"symbol": "D90.T", "type": "observation", "date": "2026-09-19"},
             {"symbol": "D89.T", "type": "observation", "date": "2026-09-20"}]
    led = [{"date": "2026-12-01", "action": "add", "symbol": "L.T", "tier": "reserve", "reason": "r"}]
    fl = W.review_flags({"priority": ["D90.T", "D89.T"], "reserve": ["L.T"]}, notes=notes, ledger=led, today=TODAY)
    assert "WR4" in _ids(fl, "D90.T")
    assert "WR4" not in _ids(fl, "D89.T")
    assert "WR4" not in _ids(fl, "L.T")


def test_wr1_in_reserve_suppresses_other_flags():
    fl = W.review_flags({"priority": [], "reserve": ["A.T"]}, held={"A.T"},
                        infos={"A.T": {"forecast_suspect": True}}, today=TODAY)
    assert [f["id"] for f in fl] == ["WR1"]


def test_check_watchlist_exact_caps():
    full = {"priority": [f"P{i}.T" for i in range(10)], "reserve": [f"R{i}.T" for i in range(20)]}
    assert W.check_watchlist(full)[0]["status"] == "PASS"
    over = {"priority": [], "reserve": [f"R{i}.T" for i in range(21)]}
    r = W.check_watchlist(over)[0]
    assert r["status"] == "WARN" and "21/20" in r["detail"]


def test_build_plan_promote_into_full_priority_and_valid_promote():
    full = {"priority": [f"P{i}.T" for i in range(10)], "reserve": ["X.T"]}
    bad = W.build_plan(full, [{"action": "promote", "symbol": "X.T", "reason": "r"}])
    assert any("優先が上限超過" in e for e in bad["errors"])
    ok = W.build_plan({"priority": [], "reserve": ["X.T"]}, [{"action": "promote", "symbol": "X.T", "reason": "r"}])
    assert ok["errors"] == [] and ok["tiers"] == {"priority": ["X.T"], "reserve": []}
    res = W.build_plan({"priority": [], "reserve": [f"R{i}.T" for i in range(20)]},
                       [{"action": "add", "symbol": "N.T", "tier": "reserve", "reason": "r"}])
    assert any("控えが上限超過" in e for e in res["errors"])


def test_entry_meta_readd_after_remove_resets():
    led = [{"date": "2026-10-01", "action": "add", "symbol": "A.T", "tier": "reserve", "reason": "old", "source": "s1"},
           {"date": "2026-11-01", "action": "remove", "symbol": "A.T", "reason": "x"},
           {"date": "2026-12-01", "action": "add", "symbol": "A.T", "tier": "priority", "reason": "new"}]
    m = W.entry_meta(led)["A.T"]
    assert m["added_on"] == "2026-12-01" and m["reason"] == "new" and m["source"] == ""


def test_apply_archive_name_clash_gets_suffix(tmp_path):
    wl, led = _setup(tmp_path, None, None, {"ai_infra": ["A.T"]})
    (wl / "archive").mkdir()
    (wl / "archive" / "ai_infra.json").write_text("[]", encoding="utf-8")
    r = W.apply_plan([{"action": "add", "symbol": "A.T", "tier": "priority", "reason": "r"}],
                     str(wl), str(led), approved_by="ok", today=TODAY, archive_legacy=True)
    assert r["applied"] and (wl / "archive" / "ai_infra_20261218.json").exists()


def test_section_tiers_over_cap_marker_and_no_other_lists():
    html = H.section_tiers({"priority": [f"P{i}.T" for i in range(11)]}, {})
    assert "上限超過" in html
    html = H.section_watch({"positions": [], "notes": [], "watchlists": {"priority": ["A.T"], "reserve": []}})
    assert "その他のウォッチリスト" not in html


def test_tools_facade_roundtrip(tmp_path, monkeypatch):
    import tools.watchlist as T
    wl = tmp_path / "watchlists"
    wl.mkdir()
    monkeypatch.setattr(T, "_WATCHLISTS_DIR", str(wl))
    monkeypatch.setattr(T, "_LEDGER_PATH", str(tmp_path / "ledger.jsonl"))
    ch = [{"action": "add", "symbol": "A.T", "tier": "priority", "reason": "相場", "source": "screen"}]
    assert T.build_rotation_plan(ch)["errors"] == []
    assert T.apply_rotation(ch, approved_by="")["applied"] is False
    assert T.apply_rotation(ch, approved_by="推奨どおり")["applied"] is True
    assert T.load_tiers() == {"priority": ["A.T"], "reserve": []}
    assert T.watchlist_meta()["A.T"]["reason"] == "相場"
    assert T.check_watchlist()[0]["status"] == "PASS"
    assert [f["id"] for f in T.review_watchlist(held={"A.T"})] == ["WR1"]


def test_dashboard_collect_reads_ledger(tmp_path):
    from src.data import dashboard as D
    data = tmp_path / "data"
    wl = data / "watchlists"
    wl.mkdir(parents=True)
    _write(wl, "priority", ["A.T"])
    (data / "watchlist_ledger.jsonl").write_text(json.dumps(
        {"date": "2026-12-18", "action": "add", "symbol": "A.T", "tier": "priority", "reason": "枠に紐づく理由"},
        ensure_ascii=False) + "\n", encoding="utf-8")
    ctx = D.collect(base_dir=str(tmp_path))
    assert ctx["watchlist_meta"]["A.T"]["reason"] == "枠に紐づく理由"
    assert "枠に紐づく理由" in H.section_watch(ctx)


# --- ロジックレビューの指摘 ---------------------------------------------------
def test_build_plan_symbol_in_both_tiers_is_error():
    r = W.build_plan({"priority": ["X.T"], "reserve": ["X.T"]}, [{"action": "remove", "symbol": "X.T", "reason": "r"}])
    assert any("両方" in e for e in r["errors"])


def test_build_plan_normalizes_and_rejects_bad_input():
    r = W.build_plan({"priority": ["7203.T"], "reserve": []},
                     [{"action": "add", "symbol": " 7203.t", "tier": "reserve", "reason": "r"}])
    assert any("すでに" in e for e in r["errors"])
    r = W.build_plan({"priority": [], "reserve": []},
                     [None, "x", {"action": "add", "symbol": 7203, "tier": "reserve", "reason": "r"},
                      {"action": "add", "symbol": "A.T", "tier": "reserve", "reason": True}])
    assert len(r["errors"]) == 4


def test_wr4_future_dates_ignored():
    notes = [{"symbol": "A.T", "type": "observation", "date": "2027-06-01"}]
    fl = W.review_flags({"priority": ["A.T"], "reserve": []}, notes=notes, today=TODAY)
    assert "WR4" in _ids(fl, "A.T")


def test_apply_archive_double_clash_uses_counter(tmp_path):
    wl, led = _setup(tmp_path, None, None, {"ai_infra": ["A.T"]})
    ad = wl / "archive"
    ad.mkdir()
    (ad / "ai_infra.json").write_text("[]", encoding="utf-8")
    (ad / "ai_infra_20261218.json").write_text("[]", encoding="utf-8")
    r = W.apply_plan([{"action": "add", "symbol": "A.T", "tier": "priority", "reason": "r"}],
                     str(wl), str(led), approved_by="ok", today=TODAY, archive_legacy=True)
    assert r["applied"] and (ad / "ai_infra_20261218_2.json").exists()
    assert not list(wl.glob("*.tmp"))


def test_save_watchlist_refuses_tier_files(tmp_path, monkeypatch):
    import pytest
    import tools.watchlist as T
    monkeypatch.setattr(T, "_WATCHLISTS_DIR", str(tmp_path))
    for fn in (lambda: T.save_watchlist("priority", ["A.T"]),
               lambda: T.add_to_watchlist("reserve", "A.T"),
               lambda: T.remove_from_watchlist("priority", "A.T")):
        with pytest.raises(ValueError):
            fn()
    T.save_watchlist("theme", ["A.T"])          # 他の名前は従来どおり
    assert T.load_watchlist("theme") == ["A.T"]


def test_facade_degrades_without_rotation(monkeypatch):
    import tools.watchlist as T
    monkeypatch.setattr(T, "HAS_ROTATION", False)
    assert T.load_tiers() == {"priority": [], "reserve": []}
    assert T.review_watchlist() == [] and T.watchlist_meta() == {}
    assert T.check_watchlist()[0]["status"] == "WARN"
    assert T.apply_rotation([], approved_by="ok")["applied"] is False


def test_build_plan_handles_lowercase_tier_entries_and_does_not_mutate():
    ch = [{"action": "remove", "symbol": "7203.T", "reason": "r"}]
    r = W.build_plan({"priority": ["7203.t"], "reserve": []}, ch)
    assert r["errors"] == [] and r["tiers"]["priority"] == []
    ch2 = [{"action": "add", "symbol": " a.t", "tier": "reserve", "reason": "r"}]
    W.build_plan({"priority": [], "reserve": []}, ch2)
    assert ch2[0]["symbol"] == " a.t"
