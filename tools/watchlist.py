"""Watchlist Tool — ウォッチリスト読み書きファサード.

tools/ 層は保存・取得のみを担う。判断ロジックは含めない。
data/watchlists/ の JSON ファイルを直接読み書きする。
"""

import json
import os
from pathlib import Path

_WATCHLISTS_DIR = os.path.join(
    os.path.dirname(__file__), "..", "data", "watchlists"
)


def _ensure_dir() -> Path:
    d = Path(_WATCHLISTS_DIR)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _list_path(list_name: str) -> Path:
    return _ensure_dir() / f"{list_name}.json"


def list_watchlists() -> list[str]:
    """利用可能なウォッチリスト名を返す."""
    d = _ensure_dir()
    return [p.stem for p in sorted(d.glob("*.json"))]


def load_watchlist(list_name: str = "default") -> list[str]:
    """ウォッチリストのシンボル一覧を読み込む."""
    path = _list_path(list_name)
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


#: KIK-793 の2段。上限・台帳・承認を通すため apply_rotation 以外では書かせない
_TIER_FILES = ("priority", "reserve")


def save_watchlist(list_name: str, symbols: list[str]) -> None:
    """ウォッチリストを保存する.

    KIK-793: priority / reserve は apply_rotation() でしか書かない（上限・台帳・承認を通すため）。
    """
    if list_name in _TIER_FILES:
        raise ValueError(f"{list_name} は apply_rotation() で更新する（上限・理由・承認を台帳に残すため）")
    path = _list_path(list_name)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(sorted(set(symbols)), f, indent=2, ensure_ascii=False)


def add_to_watchlist(list_name: str, *symbols: str) -> list[str]:
    """ウォッチリストにシンボルを追加し、更新後のリストを返す."""
    current = load_watchlist(list_name)
    updated = sorted(set(current) | set(symbols))
    save_watchlist(list_name, updated)
    return updated


def remove_from_watchlist(list_name: str, *symbols: str) -> list[str]:
    """ウォッチリストからシンボルを削除し、更新後のリストを返す."""
    current = load_watchlist(list_name)
    updated = sorted(set(current) - set(symbols))
    save_watchlist(list_name, updated)
    return updated


# --- KIK-793: 監視銘柄の入れ替え（優先10 / 控え20・承認制） -----------------
_LEDGER_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "watchlist_ledger.jsonl")

try:
    from src.data import watchlist_rotation as _wr
    HAS_ROTATION = True
except ImportError:  # pragma: no cover
    _wr = None
    HAS_ROTATION = False

_UNAVAILABLE = "watchlist_rotation が読み込めない"


def load_tiers() -> dict:
    """優先・控えの2段 {"priority": [...], "reserve": [...]}."""
    if not HAS_ROTATION:
        return {"priority": [], "reserve": []}
    return _wr.load_tiers(_WATCHLISTS_DIR)


def legacy_lists() -> dict:
    """2段以外の直下のリスト（移行前のテーマ別リスト）."""
    if not HAS_ROTATION:
        return {}
    return _wr.legacy_lists(_WATCHLISTS_DIR)


def load_watchlist_ledger() -> list:
    """入れ替えの履歴（data/watchlist_ledger.jsonl）."""
    if not HAS_ROTATION:
        return []
    return _wr.load_ledger(_LEDGER_PATH)


def watchlist_meta() -> dict:
    """銘柄ごとの登録日・理由・出どころ."""
    if not HAS_ROTATION:
        return {}
    return _wr.entry_meta(_wr.load_ledger(_LEDGER_PATH))


def review_watchlist(**kwargs) -> list:
    """点検の印 WR1-WR5（判断はしない）。kwargs は watchlist_rotation.review_flags と同じ."""
    if not HAS_ROTATION:
        return []
    kwargs.setdefault("ledger", _wr.load_ledger(_LEDGER_PATH))
    return _wr.review_flags(load_tiers(), **kwargs)


def check_watchlist(flags=None) -> list:
    """日次用の機械チェック WR0（上限）/ WR（印の件数）."""
    if not HAS_ROTATION:
        return [{"id": "WR0", "status": "WARN", "detail": _UNAVAILABLE}]
    return _wr.check_watchlist(load_tiers(), flags)


def build_rotation_plan(changes: list) -> dict:
    """入れ替え案を検証する（書かない）."""
    if not HAS_ROTATION:
        return {"tiers": {}, "errors": [_UNAVAILABLE], "changes": changes}
    return _wr.build_plan(load_tiers(), changes)


def apply_rotation(changes: list, approved_by: str, archive_legacy: bool = False) -> dict:
    """**ユーザー承認後に**入れ替えを反映する。approved_by に承認の文言を入れる."""
    if not HAS_ROTATION:
        return {"applied": False, "errors": [_UNAVAILABLE]}
    return _wr.apply_plan(changes, _WATCHLISTS_DIR, _LEDGER_PATH,
                          approved_by=approved_by, archive_legacy=archive_legacy)


__all__ = [
    "HAS_ROTATION",
    "load_tiers",
    "legacy_lists",
    "load_watchlist_ledger",
    "watchlist_meta",
    "review_watchlist",
    "check_watchlist",
    "build_rotation_plan",
    "apply_rotation",
    "list_watchlists",
    "load_watchlist",
    "save_watchlist",
    "add_to_watchlist",
    "remove_from_watchlist",
]
