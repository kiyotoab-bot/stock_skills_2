"""ダッシュボードの保有根拠・監視銘柄（KIK-791）."""

import json

import pytest

from src.data import dashboard as D
from src.data import dashboard_holdings as H


def _n(id_, type_, sym, date, content="見出し\n本文", **kw):
    return {"id": id_, "type": type_, "symbol": sym, "date": date, "content": content, **kw}


def _ctx(**over):
    ctx = {
        "generated_at": "2026-12-04T10:00",
        "history": [], "trades": [
            {"date": "2026-11-19", "action": "buy", "symbol": "1926.T", "shares": 100, "price": 976,
             "sleeve": "core", "memo": "11月 income 枠"},
            {"date": "2026-12-02", "action": "sell", "symbol": "1928.T", "shares": 200, "price": 3392,
             "sleeve": "core", "memo": "stop"}],
        "positions": [
            {"symbol": "1926.T", "shares": 100, "cost_price": 976.0, "cost_currency": "JPY", "role": "income",
             "memo": "ライト工業", "purchase_date": "2026-11-19", "price": 1057.0},
            {"symbol": "7453.T", "shares": 100, "cost_price": 1199.0, "cost_currency": "JPY", "role": "growth",
             "memo": "良品計画", "purchase_date": "2025-09-04", "price": 4712.0}],
        "cash": {"total_jpy": 5_000_000, "date": "2026-12-02"},
        "allocation": {"unconditional_hold": {"7453.T": "無条件保有（全株）"}},
        "checklists": {}, "lessons": [],
        "notes": [
            _n("t1", "thesis", "1926.T", "2026-11-21", "1926.T income 枠の根拠\n法面"),
            _n("t0", "thesis", "1926.T", "2026-08-01", "古いテーゼ"),
            _n("t2", "thesis", "7453.T", "2026-04-26", "株主優待で保有"),
            _n("t3", "thesis", "7453.T", "2026-08-03", "無条件conviction保有に変更"),
            _n("g1", "target", "7164.T", "2026-12-02", "【7164.T 発注方針】\n詳細", trigger="2026-12-11〜16"),
            _n("g0", "target", "7164.T", "2026-11-23", "古い方針"),
            _n("g2", "target", "4063.T", "2026-10-13", "信越化学", trigger="2026-12-03"),
            _n("o1", "observation", "4063.T", "2026-12-03", "見送り", resolves="g2"),
            _n("g3", "target", "1926.T", "2026-11-18", "保有中の指示書"),
            _n("g4", "target", None, "2026-12-01", "全体"),
        ],
        "watchlists": {"income_candidate": ["1926.T", "7164.T"], "ai_infra": ["4063.T"]},
        "stops": {"1926.T": {"stop": 944.0, "conviction": False, "closed": False},
                  "7453.T": {"stop": None, "conviction": True, "closed": False}},
    }
    ctx.update(over)
    return ctx


class TestPickBuyThesis:
    def test_nearest_within_grace(self):
        ns = _ctx()["notes"]
        theses = [n for n in ns if n["symbol"] == "1926.T" and n["type"] == "thesis"]
        assert H.pick_buy_thesis(theses, "2026-11-19")["id"] == "t1"   # 取得 +2日

    def test_after_grace_falls_back_to_earliest(self):
        ns = _ctx()["notes"]
        theses = [n for n in ns if n["symbol"] == "7453.T" and n["type"] == "thesis"]
        assert H.pick_buy_thesis(theses, "2025-09-04")["id"] == "t2"

    def test_beyond_grace_ignored(self):
        theses = [_n("a", "thesis", "X", "2026-01-01"), _n("b", "thesis", "X", "2026-01-20")]
        assert H.pick_buy_thesis(theses, "2026-01-10")["id"] == "a"   # 1/20 は +10日で対象外

    def test_none_and_bad_dates(self):
        assert H.pick_buy_thesis([], "2026-01-01") is None
        assert H.pick_buy_thesis([_n("a", "thesis", "X", "不明")], "2026-01-01") is None
        assert H.pick_buy_thesis([_n("a", "thesis", "X", "2026-01-01")], "")["id"] == "a"


class TestPlanNotes:
    def test_window_and_order(self):
        ts = [_n("a", "target", "X", "2026-09-01"), _n("b", "target", "X", "2026-10-20"),
              _n("c", "target", "X", "2026-11-10"), _n("d", "target", "X", "2026-11-20"), _n("e", "target", "X", "bad")]
        assert [n["id"] for n in H.plan_notes(ts, "2026-11-19")] == ["c", "b"]   # 取得後・45日より前は除く
        assert H.plan_notes(ts, "") == []

    def test_max(self):
        ts = [_n(str(i), "target", "X", f"2026-11-{i:02d}") for i in range(1, 11)]
        assert len(H.plan_notes(ts, "2026-11-10")) == H.PLAN_MAX


class TestViews:
    def test_holding_views(self):
        c = _ctx()
        v = {x["symbol"]: x for x in H.holding_views(c["positions"], c["notes"], c["trades"], c["watchlists"], c["stops"])}
        assert v["1926.T"]["buy_thesis"]["id"] == "t1"
        assert v["1926.T"]["latest_thesis"] is None          # 根拠と同じなら重ねない
        assert v["1926.T"]["sleeves"] == ["core"] and v["1926.T"]["stop"] == "¥944"
        assert v["1926.T"]["watchlists"] == ["income_candidate"]
        assert v["7453.T"]["buy_thesis"]["id"] == "t2" and v["7453.T"]["latest_thesis"]["id"] == "t3"
        assert v["7453.T"]["stop"] == "免除（無条件保有）"
        assert [n["id"] for n in v["1926.T"]["plans"]] == ["g3"]

    @pytest.mark.parametrize("st", [{}, {"stop": "abc"}, {"stop": 900.0, "closed": True}, {"stop": 0}])
    def test_stop_none(self, st):
        c = _ctx(stops={"1926.T": st})
        v = H.holding_views(c["positions"][:1], [], [], {}, c["stops"])
        assert v[0]["stop"] == "なし" and v[0]["buy_thesis"] is None

    def test_unparsed_stop_shown_raw(self):
        c = _ctx(stops={"1926.T": {"stop": None, "raw": "SMA200割れ", "closed": False}})
        assert H.holding_views(c["positions"][:1], [], [], {}, c["stops"])[0]["stop"] == "要確認（SMA200割れ）"

    def test_numeric_symbol_does_not_crash(self):
        c = _ctx()
        c["notes"].append(_n("z", "target", 7203, "2026-12-01", "数値の銘柄"))
        assert "7203" in D.render(c)

    def test_open_targets(self):
        c = _ctx()
        rows = H.open_targets(c["notes"], {"1926.T", "7453.T"}, c["watchlists"])
        assert [r["symbol"] for r in rows] == ["7164.T"]     # 4063 は閉じた・1926 は保有・None は除外
        assert rows[0]["note"]["id"] == "g1" and rows[0]["count"] == 2
        assert rows[0]["watchlists"] == ["income_candidate"]


class TestLoadWatchlists:
    def test_formats(self, tmp_path):
        (tmp_path / "a.json").write_text(json.dumps(["1926.T", " 7164.T ", "", 3]), encoding="utf-8")
        (tmp_path / "b.json").write_text(json.dumps({"symbols": [{"symbol": "4063.T"}, {"x": 1}]}), encoding="utf-8")
        (tmp_path / "c.json").write_text("{broken", encoding="utf-8")
        (tmp_path / "d.json").write_text(json.dumps({"symbols": "x"}), encoding="utf-8")
        assert H.load_watchlists(str(tmp_path)) == {"a": ["1926.T", "7164.T"], "b": ["4063.T"]}

    def test_missing_dir(self, tmp_path):
        assert H.load_watchlists(str(tmp_path / "none")) == {}


class TestRender:
    def test_sections_present(self):
        html = D.render(_ctx())
        for h in ("保有銘柄と買った根拠", "監視銘柄"):
            assert f"<h2>{h}</h2>" in html
        assert [f'id="s{i}"' in html for i in range(1, 8)] == [True] * 7
        assert "1926.T income 枠の根拠" in html and "【7164.T 発注方針】" in html
        assert "2026-12-11〜16" in html and "無条件保有（全株）" in html
        assert "買うまでの判断" in html and "保有中の指示書" in html
        assert "信越化学" not in html                         # 閉じた target は出さない
        assert "https://" not in html and "<script" not in html

    def test_missing_thesis_is_explicit(self):
        html = D.render(_ctx(notes=[]))
        assert "記録なし" in html and "未完了の target ノートがある監視銘柄はありません" in html

    def test_old_ctx_without_new_keys(self):
        c = _ctx()
        for k in ("notes", "watchlists", "stops"):
            c.pop(k)
        html = D.render(c)
        assert "<h2>監視銘柄</h2>" in html

    @pytest.mark.parametrize("mutate", [
        lambda c: c["notes"][0].update(content="<x>", date="<x>"),
        lambda c: c["notes"][4].update(content="<x>\n<x>", trigger="<x>", symbol="<x>"),
        lambda c: c["watchlists"].update({"<x>": ["<x>"]}),
        lambda c: c["trades"][0].update(memo="<x>", sleeve="<x>", date="<x>"),
        lambda c: c["positions"][0].update(memo="<x>", purchase_date="<x>", role="<x>"),
        lambda c: c["allocation"]["unconditional_hold"].update({"1926.T": "<x>"}),
    ])
    def test_every_field_escaped(self, mutate):
        c = _ctx()
        mutate(c)
        assert "<x>" not in D.render(c)

    def test_long_body_cut(self):
        c = _ctx()
        c["notes"][0]["content"] = "見出し\n" + "あ" * (H.BODY_LIMIT + 100)
        assert "（以下略）" in D.render(c)
