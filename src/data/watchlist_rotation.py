"""監視銘柄の入れ替え（KIK-793）.

2026-12-18 ユーザー依頼「週次チェックや月次チェックにて監視銘柄の入れ替えを柔軟にしたい」
→ 承認制・上限 優先10 / 控え20・2段に整理。「銘柄選定は、その時の相場を見て柔軟に」。

それまでの監視リストは 9本・延べ約160銘柄で、入れる経路も外す基準も無く増える一方だった。
いつ・なぜ入れたかも残っていなかった。

役割の分担:

- **選ぶのはエージェント**（strategist がリスク判定・sector_signal を見て決める）。
  このモジュールは銘柄の良し悪しを判断しない
- このモジュールは (1) 点検が要る銘柄に印を付ける（WR1-WR5）、(2) 入れ替え案が上限・重複に
  反していないかを検証する、(3) **承認後に**ファイルと台帳へ書く、の3つだけ
- 自動で外す案にするのは WR1（保有した）だけ。WR2-WR5 は「点検が要る」の印で、
  外すかどうかは相場に照らして決める

置き場所:

- ``data/watchlists/priority.json`` / ``reserve.json`` — 銘柄コードの並び（従来の形式のまま。
  ダッシュボード・health-checker・fallback_context はそのまま読める）
- ``data/watchlists/archive/`` — 移行前のテーマ別リスト（消さない。glob が直下しか見ないので監視対象外になる）
- ``data/watchlist_ledger.jsonl`` — 入れる／外す／上げる／下げるの履歴（日付・理由・出どころ）
"""

from __future__ import annotations

import datetime
import json
import os
import shutil
from pathlib import Path
from typing import Iterable, Optional

TIERS = ("priority", "reserve")
TIER_CAPS = {"priority": 10, "reserve": 20}
TIER_LABELS = {"priority": "優先", "reserve": "控え"}
ARCHIVE_DIR = "archive"
#: 予定ノート・観察ノート・スクリーニングへの登場がこの日数ない銘柄に WR4 を付ける
STALE_DAYS = 90
#: 会社予想が suspect のまま、登録からこの日数たった銘柄に WR3 を付ける
SUSPECT_DAYS = 28
ACTIONS = ("add", "remove", "promote", "demote")


# ---------------------------------------------------------------------------
# 読む
# ---------------------------------------------------------------------------
def _read_list(path: Path) -> list[str]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    items = raw.get("symbols", []) if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        return []
    out = []
    for it in items:
        s = it.get("symbol") if isinstance(it, dict) else it
        if isinstance(s, str) and s.strip() and s.strip() not in out:
            out.append(s.strip())
    return out


def load_tiers(directory: str) -> dict[str, list[str]]:
    """優先・控えの2段を返す。ファイルが無ければ空リスト."""
    d = Path(directory)
    return {t: _read_list(d / f"{t}.json") for t in TIERS}


def legacy_lists(directory: str) -> dict[str, list[str]]:
    """2段以外の直下のリスト（移行前のテーマ別リスト）."""
    d = Path(directory)
    if not d.is_dir():
        return {}
    return {f.stem: _read_list(f) for f in sorted(d.glob("*.json")) if f.stem not in TIERS}


def load_ledger(path: str) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and rec.get("symbol"):
            out.append(rec)
    return out


def entry_meta(ledger: list[dict]) -> dict[str, dict]:
    """銘柄ごとに、今の段に入った日・理由・出どころ（最後の add / promote / demote）.

    remove の後は消える（外した銘柄のメタは持たない）。
    """
    meta: dict[str, dict] = {}
    for rec in sorted(ledger, key=lambda r: str(r.get("date") or "")):
        sym, act = rec.get("symbol"), rec.get("action")
        if not sym:
            continue
        if act == "remove":
            meta.pop(sym, None)
        elif act in ("add", "promote", "demote"):
            prev = meta.get(sym, {})
            meta[sym] = {
                "tier": rec.get("tier"),
                # 段の移動では最初の登録日を保つ（WR3 の経過日数が段の移動でリセットされないように）
                "added_on": prev.get("added_on") if act != "add" and prev else rec.get("date"),
                "moved_on": rec.get("date"),
                "reason": rec.get("reason") or prev.get("reason") or "",
                "source": rec.get("source") or prev.get("source") or "",
            }
    return meta


# ---------------------------------------------------------------------------
# 点検の印（WR1-WR5）
# ---------------------------------------------------------------------------
def _date(v) -> Optional[datetime.date]:
    try:
        return datetime.date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def _flag(sym, tier, wid, detail, propose_remove=False) -> dict:
    return {"symbol": sym, "tier": tier, "id": wid, "detail": detail, "propose_remove": propose_remove}


def review_flags(tiers: dict[str, list[str]], *, held: Iterable[str] = (),
                 notes: Iterable[dict] = (), deadlines: Optional[dict] = None,
                 infos: Optional[dict] = None, screened: Optional[dict] = None,
                 ledger: Optional[list[dict]] = None,
                 today: Optional[datetime.date] = None) -> list[dict]:
    """点検が要る銘柄に印を付ける。銘柄の良し悪しは判断しない.

    - WR1 保有した → 外す案（保有の管理に移る）。唯一の自動の外す案
    - WR2 半年期日が pressure（優先にいる銘柄のみ）→ 控えに下げるか点検
    - WR3 会社予想が suspect のまま登録から ``SUSPECT_DAYS`` 日以上（登録日不明も含む）
    - WR4 ``STALE_DAYS`` 日、ノートもスクリーニングへの登場も登録・移動もない
    - WR5 target ノートがあったが全部 resolves で閉じ、開いた target が無い

    ``screened`` は {銘柄: 最後にスクリーニングに出た日}。``deadlines`` は
    check_margin_deadline の戻り値、``infos`` は get_stock_info の戻り値。
    """
    today = today or datetime.date.today()
    held = set(held)
    deadlines, infos, screened = deadlines or {}, infos or {}, screened or {}
    notes = list(notes)
    meta = entry_meta(ledger or [])
    resolved = {str(n.get("resolves")) for n in notes if n.get("resolves")}
    last_note: dict[str, datetime.date] = {}
    targets: dict[str, list[dict]] = {}
    for n in notes:
        sym, d = n.get("symbol"), _date(n.get("date"))
        if not sym:
            continue
        if d and d <= today and (sym not in last_note or d > last_note[sym]):
            last_note[sym] = d
        if n.get("type") == "target":
            targets.setdefault(sym, []).append(n)

    flags = []
    for tier in TIERS:
        for sym in tiers.get(tier, []):
            m = meta.get(sym, {})
            if sym in held:
                flags.append(_flag(sym, tier, "WR1", "保有した → 監視から外し保有の管理に移す", True))
                continue
            dl = deadlines.get(sym) or {}
            if tier == "priority" and dl.get("phase") == "pressure":
                flags.append(_flag(sym, tier, "WR2",
                                   f"半年期日 pressure（{dl.get('label') or ''}）→ 控えに下げるか点検"))
            if (infos.get(sym) or {}).get("forecast_suspect") is True:
                added = _date(m.get("added_on"))
                if added is None or (today - added).days >= SUSPECT_DAYS:
                    age = f"登録から{(today - added).days}日" if added else "登録日不明"
                    flags.append(_flag(sym, tier, "WR3", f"会社予想が未確認のまま（{age}）"))
            # 未来日付は数えない（入力ミスの日付で WR4 が永久に黙るのを防ぐ）
            seen = [d for d in (last_note.get(sym), _date(screened.get(sym)),
                                _date(m.get("moved_on")), _date(m.get("added_on"))) if d and d <= today]
            if not seen or (today - max(seen)).days >= STALE_DAYS:
                last = max(seen).isoformat() if seen else "記録なし"
                flags.append(_flag(sym, tier, "WR4", f"{STALE_DAYS}日以上動きがない（最後: {last}）"))
            ts = targets.get(sym, [])
            if ts and all(str(t.get("id")) in resolved for t in ts):
                flags.append(_flag(sym, tier, "WR5", f"target {len(ts)}件がすべて閉じ、次の予定が無い"))
    return flags


def check_watchlist(tiers: dict[str, list[str]], flags: Optional[list[dict]] = None) -> list[dict]:
    """日次用の機械チェック（checklist_review と同じ形）。WR0 = 上限、WR1-WR5 = 印の件数."""
    out = []
    over = [f"{TIER_LABELS[t]} {len(tiers.get(t, []))}/{TIER_CAPS[t]}" for t in TIERS
            if len(tiers.get(t, [])) > TIER_CAPS[t]]
    sizes = " / ".join(f"{TIER_LABELS[t]} {len(tiers.get(t, []))}/{TIER_CAPS[t]}" for t in TIERS)
    out.append({"id": "WR0", "status": "WARN" if over else "PASS",
                "detail": ("上限超過: " + "・".join(over)) if over else f"監視リスト {sizes}"})
    flags = flags or []
    if flags:
        txt = " / ".join(f"{f['id']} {f['symbol']}" for f in flags)
        out.append({"id": "WR", "status": "WARN",
                    "detail": f"点検が要る監視銘柄 {len(flags)}件: {txt}（週次・月次で入れ替えを検討）"})
    return out


# ---------------------------------------------------------------------------
# 入れ替え案の検証と反映
# ---------------------------------------------------------------------------
def normalize_symbol(sym) -> Optional[str]:
    """銘柄コードを揃える（前後の空白を除き大文字に）。文字列でなければ None."""
    if not isinstance(sym, str) or not sym.strip():
        return None
    return sym.strip().upper()


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _archive_target(ad: Path, name: str, today: datetime.date) -> Path:
    dst = ad / f"{name}.json"
    n = 1
    stem = f"{name}_{today.strftime('%Y%m%d')}"
    while dst.exists():
        dst = ad / (f"{stem}.json" if n == 1 else f"{stem}_{n}.json")
        n += 1
    return dst


def build_plan(tiers: dict[str, list[str]], changes: list[dict]) -> dict:
    """入れ替え案を当てた後の2段を作り、上限・重複・矛盾を検証する（書かない）.

    changes の各要素: ``{"action": add|remove|promote|demote, "symbol", "tier"(add のみ),
    "reason", "source"}``。戻り値 ``{"tiers", "errors", "changes"}``。errors が空でなければ反映しない。
    """
    # 既存の段も同じ規則で揃える（手書きの小文字コードも動かせるように）。呼び出し側の dict は書き換えない
    new = {t: [normalize_symbol(x) or x for x in tiers.get(t, [])] for t in TIERS}
    changes = [dict(c) if isinstance(c, dict) else c for c in changes]
    errors = []
    where: dict[str, str] = {}
    for t in TIERS:
        for s_ in new[t]:
            if s_ in where:
                # 手で編集して両方の段に入った銘柄。どちらから動かすか決められないので先に直させる
                errors.append(f"{s_}: 優先と控えの両方にいる（ファイルを直してから入れ替える）")
            where[s_] = t
    seen = set()
    for c in changes:
        if not isinstance(c, dict):
            errors.append(f"不正な変更: {c!r}")
            continue
        act, sym = c.get("action"), normalize_symbol(c.get("symbol"))
        if act not in ACTIONS or not sym:
            errors.append(f"不正な変更: {c}")
            continue
        c["symbol"] = sym
        if sym in seen:
            errors.append(f"{sym}: 同じ案に2回出ている")
            continue
        seen.add(sym)
        if not isinstance(c.get("reason"), str) or not c["reason"].strip():
            errors.append(f"{sym}: 理由が空（理由のない入れ替えは記録できない）")
        cur = where.get(sym)
        if act == "add":
            tier = c.get("tier")
            if tier not in TIERS:
                errors.append(f"{sym}: add には tier（priority / reserve）が要る")
            elif cur:
                errors.append(f"{sym}: すでに{TIER_LABELS[cur]}にいる（段の移動は promote / demote）")
            else:
                new[tier].append(sym)
                where[sym] = tier
        elif act == "remove":
            if not cur:
                errors.append(f"{sym}: 監視リストにいない")
            else:
                new[cur].remove(sym)
                where.pop(sym)
        else:
            src, dst = ("reserve", "priority") if act == "promote" else ("priority", "reserve")
            if cur != src:
                errors.append(f"{sym}: {act} は{TIER_LABELS[src]}にいる銘柄だけ（今: {TIER_LABELS.get(cur, 'なし')}）")
            else:
                new[src].remove(sym)
                new[dst].append(sym)
                where[sym] = dst
    for t in TIERS:
        if len(new[t]) > TIER_CAPS[t]:
            errors.append(f"{TIER_LABELS[t]}が上限超過 {len(new[t])}/{TIER_CAPS[t]}（入れるなら外す案と組にする）")
    return {"tiers": new, "errors": errors, "changes": changes}


def apply_plan(changes: list[dict], directory: str, ledger_path: str, *,
               approved_by: str, today: Optional[datetime.date] = None,
               archive_legacy: bool = False) -> dict:
    """**ユーザー承認後に**入れ替えを反映する。検証に通らなければ何も書かない.

    ``approved_by`` には承認の文言（例:「推奨どおり」）を入れる。空なら反映しない
    （承認制なので、承認の記録が無い書き込みを作らない）。
    ``archive_legacy=True`` なら、2段以外の直下のリストを ``archive/`` に移す（初回の移行用）。
    """
    if not isinstance(approved_by, str) or not approved_by.strip():
        return {"applied": False, "errors": ["承認の記録（approved_by）が空なので反映しない"]}
    d = Path(directory)
    plan = build_plan(load_tiers(directory), changes)
    if plan["errors"]:
        return {"applied": False, "errors": plan["errors"]}
    today = today or datetime.date.today()
    # 書く前に全部決める（途中で失敗して段と台帳が食い違う時間を短くする）。
    # 台帳は履歴、2段のファイルは今の状態。食い違ったら2段のファイルを正とし、台帳に追記で直す
    moves = []
    if archive_legacy:
        ad = d / ARCHIVE_DIR
        ad.mkdir(parents=True, exist_ok=True)
        for name in legacy_lists(directory):
            dst = _archive_target(ad, name, today)
            moves.append((d / f"{name}.json", dst))
    lines = []
    for c in plan["changes"]:
        tier = c.get("tier") if c["action"] == "add" else (
            "priority" if c["action"] == "promote" else "reserve" if c["action"] == "demote" else None)
        lines.append(json.dumps({"date": today.isoformat(), "action": c["action"], "symbol": c["symbol"],
                                 "tier": tier, "reason": c["reason"].strip(),
                                 "source": str(c.get("source") or ""), "approved_by": approved_by.strip()},
                                ensure_ascii=False))
    d.mkdir(parents=True, exist_ok=True)
    lp = Path(ledger_path)
    lp.parent.mkdir(parents=True, exist_ok=True)
    with lp.open("a", encoding="utf-8") as f:     # 台帳を先に（段だけ変わって記録が無い、を作らない）
        f.write("".join(x + "\n" for x in lines))
    for t in TIERS:
        _atomic_write(d / f"{t}.json", json.dumps(plan["tiers"][t], ensure_ascii=False, indent=2))
    moved = []
    for src, dst in moves:
        shutil.move(str(src), str(dst))
        moved.append(src.stem)
    return {"applied": True, "errors": [], "tiers": plan["tiers"], "archived": moved}


__all__ = [
    "TIERS", "TIER_CAPS", "TIER_LABELS", "STALE_DAYS", "SUSPECT_DAYS",
    "load_tiers", "legacy_lists", "load_ledger", "entry_meta", "normalize_symbol",
    "review_flags", "check_watchlist", "build_plan", "apply_plan",
]
