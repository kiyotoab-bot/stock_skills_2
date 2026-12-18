"""ダッシュボードの「保有銘柄と買った根拠」「監視銘柄」（KIK-791）.

2026-12-04 ユーザー依頼「現在のポートフォリオと監視銘柄を入れて。どの戦略で買うことになったかの根拠も」。

判断はしない。ノート・取引履歴・ウォッチリストにすでに書いてあることを、銘柄ごとに並べ直すだけ。

- 買った根拠: 取得日に最も近い ``thesis`` ノート（取得日 +7日まで。取得後すぐに書いた
  テーゼも拾うため）。無ければ最も古い thesis。どちらも無ければ「記録なし」と出す
  （黙って空欄にすると、根拠が無いのか表示漏れなのか区別がつかない）
- 買うまでの判断: 取得日までの45日間に書いた ``target`` ノート（発注方針・指示書・枠の決定）。
  thesis は「何を期待して持つか」、target は「どの枠・どの条件で買うと決めたか」を書いている
- 監視銘柄: 未保有の銘柄で、``resolves`` で閉じられていない ``target`` ノートがあるもの。
  FT1（``check_followthrough``）と同じ「閉じた」の定義を使う
"""

from __future__ import annotations

import datetime
import json
from collections import defaultdict
from html import escape
from pathlib import Path
from typing import Optional

from src.data.watchlist_rotation import TIER_CAPS, TIER_LABELS, TIERS

#: KIK-793 の2段 {名前: (表示名, 上限)}
_TIER_NAMES = {t: (TIER_LABELS[t], TIER_CAPS[t]) for t in TIERS}

#: 取得日より後に書いた thesis を「買った根拠」として拾う猶予
THESIS_GRACE_DAYS = 7
#: 「買うまでの判断」に出す target ノートの範囲（取得日の何日前から）と件数
PLAN_WINDOW_DAYS = 45
PLAN_MAX = 5
#: 折りたたみの中に出すノート本文の上限（文字）
BODY_LIMIT = 1500


# ---------------------------------------------------------------------------
# 材料
# ---------------------------------------------------------------------------
def load_watchlists(directory: str) -> dict[str, list[str]]:
    """``data/watchlists/*.json`` を {リスト名: [銘柄]} で返す。壊れたファイルは飛ばす."""
    out: dict[str, list[str]] = {}
    d = Path(directory)
    if not d.is_dir():
        return out
    for f in sorted(d.glob("*.json")):
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        items = raw.get("symbols", []) if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            continue
        syms = []
        for it in items:
            s = it.get("symbol") if isinstance(it, dict) else it
            if isinstance(s, str) and s.strip():
                syms.append(s.strip())
        out[f.stem] = syms
    return out


def _date(v) -> Optional[datetime.date]:
    try:
        return datetime.date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def pick_buy_thesis(theses: list[dict], purchase_date) -> Optional[dict]:
    """取得日に最も近い thesis（取得日 + 猶予まで）。無ければ最も古い thesis."""
    dated = sorted((n for n in theses if _date(n.get("date"))), key=lambda n: str(n.get("date")))
    if not dated:
        return None
    pd = _date(purchase_date)
    if pd:
        limit = pd + datetime.timedelta(days=THESIS_GRACE_DAYS)
        cands = [n for n in dated if _date(n["date"]) <= limit]
        if cands:
            return min(cands, key=lambda n: abs((_date(n["date"]) - pd).days))
    return dated[0]


def plan_notes(targets: list[dict], purchase_date) -> list[dict]:
    """取得日までの ``PLAN_WINDOW_DAYS`` 日に書いた target（新しい順・最大 ``PLAN_MAX`` 件）."""
    pd = _date(purchase_date)
    if not pd:
        return []
    start = pd - datetime.timedelta(days=PLAN_WINDOW_DAYS)
    hits = [n for n in targets if (d := _date(n.get("date"))) and start <= d <= pd]
    hits.sort(key=lambda n: str(n.get("date")), reverse=True)
    return hits[:PLAN_MAX]


def _member_of(symbol: str, watchlists: dict[str, list[str]]) -> list[str]:
    return [name for name, syms in watchlists.items() if symbol in syms]


def holding_views(positions: list[dict], notes: list[dict], trades: list[dict],
                  watchlists: dict[str, list[str]], stops: dict[str, dict]) -> list[dict]:
    """保有銘柄ごとに、枠・買った根拠・今の扱いを集める."""
    by_sym: dict[str, list[dict]] = defaultdict(list)
    tg_sym: dict[str, list[dict]] = defaultdict(list)
    for n in notes:
        if n.get("type") == "thesis" and n.get("symbol"):
            by_sym[n["symbol"]].append(n)
        elif n.get("type") == "target" and n.get("symbol"):
            tg_sym[n["symbol"]].append(n)
    out = []
    for p in positions:
        sym = p.get("symbol")
        theses = by_sym.get(sym, [])
        buy = pick_buy_thesis(theses, p.get("purchase_date"))
        latest = max(theses, key=lambda n: str(n.get("date") or ""), default=None)
        buys = [t for t in trades if t.get("symbol") == sym and t.get("action") == "buy"]
        st = stops.get(sym) or {}
        if st.get("conviction"):
            stop_txt = "免除（無条件保有）"
        elif isinstance(st.get("stop"), (int, float)) and st["stop"] > 0 and not st.get("closed"):
            stop_txt = f"¥{st['stop']:,.0f}"
        elif st and not st.get("closed") and st.get("raw"):
            # 数値として読めない stop_loss（自由文）は「なし」と出さない。ストップが無いと誤読させない
            stop_txt = f"要確認（{st['raw']}）"
        else:
            stop_txt = "なし"
        out.append({
            "symbol": sym, "memo": p.get("memo") or "", "role": p.get("role") or "未分類",
            "purchase_date": p.get("purchase_date") or "-",
            "sleeves": sorted({str(t.get("sleeve")) for t in buys if t.get("sleeve")}),
            "buy_thesis": buy,
            "latest_thesis": latest if latest is not None and latest is not buy else None,
            "plans": plan_notes(tg_sym.get(sym, []), p.get("purchase_date")),
            "buy_memos": [(str(t.get("date") or ""), str(t.get("memo") or "")) for t in buys if t.get("memo")],
            "watchlists": _member_of(sym, watchlists),
            "stop": stop_txt,
        })
    return out


def open_targets(notes: list[dict], held: set[str], watchlists: dict[str, list[str]]) -> list[dict]:
    """未保有・未完了の target ノートを銘柄ごとに束ねる（新しい順）."""
    resolved = {str(n.get("resolves")) for n in notes if n.get("resolves")}
    groups: dict[str, list[dict]] = defaultdict(list)
    for n in notes:
        sym = str(n["symbol"]) if n.get("symbol") else None
        if n.get("type") != "target" or not sym or sym in held or str(n.get("id")) in resolved:
            continue
        groups[sym].append(n)
    rows = []
    for sym, ns in groups.items():
        ns.sort(key=lambda n: str(n.get("date") or ""))
        last = ns[-1]
        rows.append({"symbol": sym, "date": str(last.get("date") or ""), "trigger": str(last.get("trigger") or ""),
                     "note": last, "count": len(ns), "watchlists": _member_of(sym, watchlists)})
    rows.sort(key=lambda r: r["date"], reverse=True)
    return rows


# ---------------------------------------------------------------------------
# 描画
# ---------------------------------------------------------------------------
def _headline(text: str, n: int = 110) -> str:
    for line in (text or "").splitlines():
        if line.strip():
            line = line.strip()
            return line if len(line) <= n else line[:n] + "…"
    return ""


def _body(note: dict) -> str:
    text = str(note.get("content") or "")
    cut = text if len(text) <= BODY_LIMIT else text[:BODY_LIMIT] + "…（以下略）"
    return f"<div class='body'>{escape(cut)}</div>"


def _note_block(label: str, note: Optional[dict]) -> str:
    if not note:
        return f"<p class='empty'>{escape(label)}: 記録なし（thesis ノートが無い）</p>"
    return (f"<details><summary>{escape(label)}（{escape(str(note.get('date', '')))}）"
            f"<span class='head'>{escape(_headline(str(note.get('content') or '')))}</span></summary>"
            f"{_body(note)}</details>")


def section_holdings(ctx: dict) -> str:
    views = holding_views(ctx.get("positions", []), ctx.get("notes", []), ctx.get("trades", []),
                          ctx.get("watchlists", {}), ctx.get("stops", {}))
    uh = (ctx.get("allocation") or {}).get("unconditional_hold") or {}
    cards = []
    for v in views:
        tag = str(uh.get(v["symbol"], "")) if isinstance(uh, dict) else ""
        facts = [f"枠 {v['role']}", f"区分 {'・'.join(v['sleeves']) or '-'}", f"取得 {v['purchase_date']}",
                 f"逆指値 {v['stop']}"]
        if v["watchlists"]:
            facts.append("WL " + "・".join(v["watchlists"]))
        if tag:
            facts.append(tag)
        plans = "".join(
            f"<details><summary><span class='date'>{escape(str(n.get('date', '')))}</span>"
            f"{escape(_headline(str(n.get('content') or '')))}</summary>{_body(n)}</details>"
            for n in v["plans"])
        memos = "".join(f"<li><span class='date'>{escape(d)}</span> {escape(m)}</li>" for d, m in v["buy_memos"])
        cards.append(
            f"<div class='card'><h3>{escape(str(v['symbol']))} <span class='name'>{escape(str(v['memo'])[:40])}</span></h3>"
            f"<p class='facts'>{escape(' / '.join(facts))}</p>"
            + _note_block("買った根拠", v["buy_thesis"])
            + (_note_block("その後の扱い", v["latest_thesis"]) if v["latest_thesis"] else "")
            + (f"<h4>買うまでの判断（取得前{PLAN_WINDOW_DAYS}日の target）</h4>{plans}" if plans else "")
            + (f"<details><summary>約定メモ</summary><ul class='memos'>{memos}</ul></details>" if memos else "")
            + "</div>")
    body = "".join(cards) or '<p class="empty">保有なし</p>'
    return ("<section><h2>保有銘柄と買った根拠</h2>"
            "<p class='note'>買った根拠 = 取得日に最も近い thesis ノート（取得後7日以内に書いたものを含む）。"
            f"無ければ最も古い thesis。買うまでの判断 = 取得日までの{PLAN_WINDOW_DAYS}日に書いた target ノート（最大{PLAN_MAX}件）。</p>" + body + "</section>")


def section_watch(ctx: dict) -> str:
    held = {p.get("symbol") for p in ctx.get("positions", [])}
    wls = ctx.get("watchlists", {})
    rows = open_targets(ctx.get("notes", []), held, wls)
    trs = "".join(
        f"<tr><td class='id'>{escape(r['symbol'])}</td><td class='n'>{escape(r['date'])}</td>"
        f"<td>{escape(r['trigger'] or '-')}</td><td>{escape('・'.join(r['watchlists']) or '-')}</td>"
        f"<td><details><summary>{escape(_headline(str(r['note'].get('content') or '')))}</summary>"
        f"{_body(r['note'])}</details>"
        + (f"<span class='note'>未完了の target {r['count']}件・最新を表示</span>" if r["count"] > 1 else "")
        + "</td></tr>"
        for r in rows)
    table = ("<table><thead><tr><th>銘柄</th><th>更新</th><th>次に見る時期・条件</th><th>WL</th>"
             f"<th>エントリー条件・戦略</th></tr></thead><tbody>{trs}</tbody></table>") if rows else \
        '<p class="empty">未完了の target ノートがある監視銘柄はありません。</p>'
    tiers_html = section_tiers(wls, ctx.get("watchlist_meta") or {})
    others = {k: v for k, v in wls.items() if k not in _TIER_NAMES} if tiers_html else wls
    lists = "".join(
        f"<details><summary>{escape(name)}（{len(syms)}銘柄）</summary>"
        f"<p class='syms'>{escape(' '.join(syms))}</p></details>"
        for name, syms in sorted(others.items()))
    if tiers_html:
        # 2段があるときは、残っているテーマ別リストだけを「その他」として出す（無ければ出さない）
        rest = f"<h3>その他のウォッチリスト（{len(others)}本）</h3>{lists}" if lists else ""
    else:
        rest = f"<h3>ウォッチリスト（{len(wls)}本）</h3>" + (lists or '<p class="empty">なし</p>')
    return ("<section><h2>監視銘柄</h2>"
            f"<p class='note'>未保有で、resolves で閉じていない target ノートがある銘柄（{len(rows)}銘柄）。"
            "FT1 と同じ判定です。</p>" + table + tiers_html + rest + "</section>")


def section_tiers(wls: dict[str, list[str]], meta: dict[str, dict]) -> str:
    """優先・控えの2段を、登録日と理由つきで出す（KIK-793）。2段が無ければ空文字."""
    if not any(name in wls for name in _TIER_NAMES):
        return ""
    parts = []
    for name, (label, cap) in _TIER_NAMES.items():
        syms = wls.get(name, [])
        trs = "".join(
            f"<tr><td class='id'>{escape(s)}</td>"
            f"<td class='n'>{escape(str((meta.get(s) or {}).get('added_on') or '-'))}</td>"
            f"<td>{escape(str((meta.get(s) or {}).get('source') or '-'))}</td>"
            f"<td>{escape(str((meta.get(s) or {}).get('reason') or '記録なし'))}</td></tr>"
            for s in syms)
        over = " ⚠ 上限超過" if len(syms) > cap else ""
        parts.append(
            f"<h3>{label}（{len(syms)}/{cap}）{over}</h3>"
            + (("<table><thead><tr><th>銘柄</th><th>登録日</th><th>出どころ</th><th>理由</th></tr></thead>"
                f"<tbody>{trs}</tbody></table>") if syms else '<p class="empty">なし</p>'))
    return "".join(parts)


CSS = """
.card{border:1px solid var(--line);border-radius:6px;padding:6px 12px;margin:10px 0}
.card h3{margin:6px 0 2px}.card .name{color:var(--muted);font-weight:400;font-size:13px}
.facts{color:var(--muted);font-size:12px;margin:2px 0 6px}
.head{font-weight:400;margin-left:8px}.body{white-space:pre-wrap;font-size:12px;margin:6px 0;overflow-wrap:anywhere}
.memos{padding-left:18px;font-size:12px}.memos .date{color:var(--muted);margin-right:6px}
.syms{font-size:12px;overflow-wrap:anywhere}
.card h4{font-size:12px;color:var(--muted);margin:8px 0 2px}.card summary .date{color:var(--muted);font-weight:400;margin-right:6px}
"""
