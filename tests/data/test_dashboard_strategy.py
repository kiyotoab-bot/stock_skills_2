"""長期戦略ボード（KIK-792）."""

import datetime
import json

import pytest

from src.data import dashboard as D
from src.data import dashboard_strategy as S


def _board(**over):
    b = {
        "date": "2026-12-05", "data_asof": "2026-12-04 終値", "summary": "投入ペースが最大の課題",
        "advice": [{"title": "投入を急ぐ", "body": "1枠あたりの金額を上げる", "basis": "必要年率 11.2% vs 6.0%",
                    "needs_approval": "1枠 ¥60万まで"},
                   {"title": "growth を埋める", "body": "AI 大型株"}],
        "plan": [{"month": "2026-12", "role": "income", "symbol": "7164.T", "status": "承認済み", "note": "12/11〜16"}],
        "candidates": [
            {"group": "growth", "rank": 1, "symbol": "5333.T", "name": "日本ガイシ", "role": "growth",
             "strategy": "AI インフラ", "why": "高値 -40%", "condition": "期日通過", "risk": "信用倍率 15",
             "status": "2027-01 枠", "metrics": {"PER": 13.7, "信用倍率": 15.29}},
            {"group": "income", "rank": 1, "symbol": "7164.T", "name": "全国保証"}],
        "risks": ["FOMC で利上げ"], "not_doing": ["ETF は使わない"], "sources": ["monthly_20261202"],
    }
    b.update(over)
    return b


def _ctx(board):
    return {"generated_at": "x", "history": [], "trades": [], "positions": [], "cash": {}, "allocation": {},
            "checklists": {}, "lessons": [], "strategy_board": board}


class TestSaveLoad:
    def test_roundtrip_and_history(self, tmp_path):
        p = tmp_path / "s" / "longterm.json"
        S.save_strategy_board(_board(), str(p))
        assert S.load_strategy_board(str(p))["summary"] == "投入ペースが最大の課題"
        S.save_strategy_board(_board(summary="v2"), str(p))
        assert S.load_strategy_board(str(p))["summary"] == "v2"
        hist = list((p.parent / "history").glob("longterm_2026-12-05_*.json"))
        assert len(hist) == 1 and json.loads(hist[0].read_text(encoding="utf-8"))["summary"] == "投入ペースが最大の課題"

    @pytest.mark.parametrize("old", ['{"date": "2026/12/01"}', '{"date": "2026-12-01T09:00"}',
                                     '{"date": "../../x"}', "ÿþ broken", '{"date": ""}'])
    def test_archive_survives_odd_old_file(self, tmp_path, old):
        p = tmp_path / "longterm.json"
        p.write_bytes(old.encode("latin-1") if "ÿ" in old else old.encode("utf-8"))
        S.save_strategy_board(_board(), str(p))
        S.save_strategy_board(_board(summary="v3"), str(p))
        files = list((tmp_path / "history").iterdir())
        assert len(files) == 2 and all(f.parent == tmp_path / "history" for f in files)
        assert S.load_strategy_board(str(p))["summary"] == "v3"

    def test_default_date(self, tmp_path):
        p = tmp_path / "b.json"
        S.save_strategy_board({"summary": "x"}, str(p))
        assert S.load_strategy_board(str(p))["date"] == datetime.date.today().isoformat()

    def test_reject_non_dict(self, tmp_path):
        with pytest.raises(TypeError):
            S.save_strategy_board(["x"], str(tmp_path / "b.json"))

    @pytest.mark.parametrize("text", ["{broken", "[1, 2]"])
    def test_load_bad(self, tmp_path, text):
        p = tmp_path / "b.json"
        p.write_text(text, encoding="utf-8")
        assert S.load_strategy_board(str(p)) is None

    def test_load_missing(self, tmp_path):
        assert S.load_strategy_board(str(tmp_path / "none.json")) is None


class TestRender:
    def test_full(self):
        html = S.section_strategy_board(_ctx(_board()), today=datetime.date(2026, 12, 6))
        for t in ("<h2>長期戦略</h2>", "投入を急ぐ", "要承認: 1枠 ¥60万まで", "根拠: 必要年率", "7164.T",
                  "<h3>growth</h3>", "<h3>income</h3>", "信用倍率 15.29", "FOMC で利上げ", "ETF は使わない",
                  "（1日前）", "2026-12-04 終値"):
            assert t in html
        assert "作り直して" not in html

    def test_stale_warning(self):
        html = S.section_strategy_board(_ctx(_board()), today=datetime.date(2027, 2, 1))
        assert "作り直して" in html

    def test_missing_board(self):
        assert "まだありません" in S.section_strategy_board(_ctx(None))

    def test_tolerates_bad_shapes(self):
        b = _board(advice="x", plan=[1, None], candidates={"a": 1}, risks=None, date="不明")
        html = S.section_strategy_board(_ctx(b))
        assert "<h2>長期戦略</h2>" in html and "日前" not in html

    @pytest.mark.parametrize("mutate", [
        lambda b: b.update(summary="<x>", date="<x>", data_asof="<x>"),
        lambda b: b["advice"][0].update(title="<x>", body="<x>", basis="<x>", needs_approval="<x>"),
        lambda b: b["plan"][0].update(month="<x>", role="<x>", symbol="<x>", status="<x>", note="<x>"),
        lambda b: b["candidates"][0].update({k: "<x>" for k in ("group", "rank", "symbol", "name", "role", "strategy",
                                                                "why", "condition", "risk", "status")}),
        lambda b: b["candidates"][0].update(metrics={"<x>": "<x>"}),
        lambda b: b.update(risks=["<x>"], not_doing=["<x>"], sources=["<x>"]),
    ])
    def test_escaped(self, mutate):
        b = _board()
        mutate(b)
        assert "<x>" not in S.section_strategy_board(_ctx(b))

    def test_in_dashboard(self):
        html = D.render(_ctx(_board()))
        assert [f'id="s{i}"' in html for i in range(1, 9)] == [True] * 8
        assert "<h2>長期戦略</h2>" in html and "https://" not in html and "<script" not in html
