"""ダッシュボードの「長期戦略」ボード（KIK-792）.

2026-12-05 ユーザー依頼「長期の投資をする上でのアドバイスと銘柄選定を、ボードにまとめてほしい」。

中身（アドバイス・投入計画・候補銘柄・リスク）は strategist が書き、``save_strategy_board()`` で
``data/strategy/longterm.json`` に保存する（gitignore 済み・PC の外に出さない）。
ダッシュボードは最新の1件を描くだけで、判断も再計算もしない。

古いボードを最新と誤読しないよう、作成日と経過日数を必ず出し、
``STALE_DAYS`` を超えたら警告する（株価・需給の数字は作成日時点のもの）。
"""

from __future__ import annotations

import datetime
import json
import re
from html import escape
from pathlib import Path
from typing import Optional

DEFAULT_PATH = "data/strategy/longterm.json"
#: これより古いボードは「作り直しが要る」と出す
STALE_DAYS = 30

#: 候補表の列（キー, 見出し）。metrics は別枠で出す
_CAND_COLS = (("rank", "順位"), ("symbol", "銘柄"), ("name", "名前"), ("role", "枠"),
              ("strategy", "戦略"), ("why", "選ぶ理由"), ("condition", "買う条件"),
              ("risk", "リスク・反証"), ("status", "状態"))


def save_strategy_board(board: dict, path: str = DEFAULT_PATH) -> Path:
    """ボードを JSON で保存する。``date`` が無ければ今日を入れる。前の版は ``history/`` に残す."""
    if not isinstance(board, dict):
        raise TypeError("board は dict")
    board = {**board, "date": str(board.get("date") or datetime.date.today().isoformat())}
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.is_file():
        hist = p.parent / "history"
        hist.mkdir(exist_ok=True)
        raw = p.read_bytes()
        try:
            old_date = str(json.loads(raw.decode("utf-8")).get("date") or "unknown")
        except (ValueError, AttributeError):
            old_date = "unknown"
        # 手書きの date はファイル名に使えない文字（/ : ..）を含みうる。消してから使う
        old_date = re.sub(r"[^0-9A-Za-z_-]", "_", old_date)[:32] or "unknown"
        stem = f"longterm_{old_date}_{datetime.datetime.now():%H%M%S%f}"
        target, n = hist / f"{stem}.json", 1
        while target.exists():
            target, n = hist / f"{stem}_{n}.json", n + 1
        target.write_bytes(raw)   # 中身はそのまま退避する（UTF-8 でなくても失わない）
    p.write_text(json.dumps(board, ensure_ascii=False, indent=2), encoding="utf-8")
    return p.resolve()


def load_strategy_board(path: str = DEFAULT_PATH) -> Optional[dict]:
    """最新のボード。無い・壊れているときは None."""
    try:
        b = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return b if isinstance(b, dict) else None


# ---------------------------------------------------------------------------
# 描画
# ---------------------------------------------------------------------------
def _s(v) -> str:
    return escape("" if v is None else str(v))


def _list(items) -> list:
    return items if isinstance(items, list) else []


def _age_days(date_str, today: Optional[datetime.date] = None) -> Optional[int]:
    try:
        d = datetime.date.fromisoformat(str(date_str)[:10])
    except (TypeError, ValueError):
        return None
    return ((today or datetime.date.today()) - d).days


def _metrics(m) -> str:
    if not isinstance(m, dict) or not m:
        return ""
    return "<span class='metrics'>" + " / ".join(f"{_s(k)} {_s(v)}" for k, v in m.items()) + "</span>"


def section_strategy_board(ctx: dict, today: Optional[datetime.date] = None) -> str:
    b = ctx.get("strategy_board")
    if not isinstance(b, dict):
        return ("<section><h2>長期戦略</h2><p class='empty'>長期戦略のボードはまだありません"
                "（「長期の戦略をまとめて」と頼むと strategist が作ります）。</p></section>")
    age = _age_days(b.get("date"), today)
    stale = (f"<p class='warn'>⚠ 作成から {age} 日たっています。株価・需給の数字は古いので作り直してください。</p>"
             if age is not None and age > STALE_DAYS else "")
    head = (f"<p class='note'>作成 {_s(b.get('date'))}"
            + (f"（{age}日前）" if age is not None and age >= 0 else "")
            + (f"・データ基準 {_s(b.get('data_asof'))}" if b.get("data_asof") else "")
            + "・中身は strategist の提案で、承認したものだけがルールになる</p>")
    summary = f"<p class='kpi'>{_s(b.get('summary'))}</p>" if b.get("summary") else ""

    advice = "".join(
        f"<div class='advice'><h3>{i}. {_s(a.get('title'))}</h3><p>{_s(a.get('body'))}</p>"
        + (f"<p class='basis'>根拠: {_s(a.get('basis'))}</p>" if a.get("basis") else "")
        + (f"<p class='ask'>要承認: {_s(a.get('needs_approval'))}</p>" if a.get("needs_approval") else "")
        + "</div>"
        for i, a in enumerate((x for x in _list(b.get("advice")) if isinstance(x, dict)), 1))

    plan_rows = "".join(
        f"<tr><td class='n'>{_s(p.get('month'))}</td><td>{_s(p.get('role'))}</td><td class='id'>{_s(p.get('symbol'))}</td>"
        f"<td>{_s(p.get('status'))}</td><td class='why'>{_s(p.get('note'))}</td></tr>"
        for p in _list(b.get("plan")) if isinstance(p, dict))
    plan = ("<h3>投入計画（月1回の枠）</h3><table><thead><tr><th>月</th><th>枠</th><th>銘柄</th><th>状態</th>"
            f"<th>メモ</th></tr></thead><tbody>{plan_rows}</tbody></table>") if plan_rows else ""

    groups: dict[str, list[dict]] = {}
    for c in _list(b.get("candidates")):
        if isinstance(c, dict):
            groups.setdefault(str(c.get("group") or "候補"), []).append(c)
    cand = ""
    for g, cs in groups.items():
        rows = "".join(
            "<tr>" + "".join(
                f"<td class='{'id' if k in ('symbol', 'rank') else ('why' if k in ('why', 'condition', 'risk') else '')}'>"
                + _s(c.get(k)) + (_metrics(c.get("metrics")) if k == "name" else "") + "</td>"
                for k, _ in _CAND_COLS) + "</tr>"
            for c in cs)
        cand += (f"<h3>{_s(g)}</h3><div class='scroll'><table><thead><tr>"
                 + "".join(f"<th>{t}</th>" for _, t in _CAND_COLS)
                 + f"</tr></thead><tbody>{rows}</tbody></table></div>")

    def _ul(key, title):
        items = "".join(f"<li>{_s(x)}</li>" for x in _list(b.get(key)) if x)
        return f"<h3>{title}</h3><ul>{items}</ul>" if items else ""

    return ("<section><h2>長期戦略</h2>" + head + stale + summary
            + (f"<h3>アドバイス</h3>{advice}" if advice else "") + plan + cand
            + _ul("risks", "リスクと見直す条件") + _ul("not_doing", "やらないこと")
            + _ul("sources", "出典") + "</section>")


CSS = """
.advice{border-left:3px solid var(--c-line);padding:2px 10px;margin:8px 0}
.advice h3{margin:4px 0}.advice p{margin:4px 0}.basis{color:var(--muted);font-size:12px}
.ask{color:var(--c-req);font-size:12px;font-weight:600}.warn{color:var(--c-sell);font-weight:600}
.metrics{display:block;color:var(--muted);font-size:11px;font-weight:400}
.scroll{overflow-x:auto}
"""
