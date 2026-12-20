#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rolling media-cache storage, retention settings and cleanup.

Only media caches are managed here: the processed folders under ``out/`` and the
downloaded source videos under ``downloads/``. Program files, model weights,
tools and the Python environments are never touched.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parent
OUT_ROOT = ROOT / "out"
DOWNLOADS = ROOT / "downloads"
SETTINGS_PATH = ROOT / "settings.json"
INDEX_NAME = ".dydl-index.json"

DEFAULT_SETTINGS: dict[str, int] = {"max_items": 100, "max_total_mb": 20480}
MAX_ITEMS = 500
MAX_TOTAL_MB = 1024 * 1024  # 1 TB, effectively unlimited


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _coerce_int(value: Any, default: int, lo: int, hi: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def normalize_settings(data: Any) -> dict[str, int]:
    if not isinstance(data, dict):
        data = {}
    return {
        "max_items": _coerce_int(data.get("max_items"), DEFAULT_SETTINGS["max_items"], 0, MAX_ITEMS),
        "max_total_mb": _coerce_int(data.get("max_total_mb"), DEFAULT_SETTINGS["max_total_mb"], 0, MAX_TOTAL_MB),
    }


def load_settings() -> dict[str, int]:
    data = _read_json(SETTINGS_PATH)
    if data is None:
        return dict(DEFAULT_SETTINGS)
    return normalize_settings(data)


def save_settings(payload: dict[str, Any]) -> dict[str, int]:
    """Validate and persist settings. Raises ValueError on invalid input."""
    raw_items = payload.get("max_items", load_settings()["max_items"])
    raw_total = payload.get("max_total_mb", load_settings()["max_total_mb"])
    try:
        max_items = int(raw_items)
        max_total_mb = int(raw_total)
    except (TypeError, ValueError) as exc:
        raise ValueError("保留数量和总大小上限必须是整数。") from exc
    if not (0 <= max_items <= MAX_ITEMS):
        raise ValueError(f"保留数量要在 0–{MAX_ITEMS} 之间（0 = 不限）。")
    if not (0 <= max_total_mb <= MAX_TOTAL_MB):
        raise ValueError(f"总大小上限要在 0–{MAX_TOTAL_MB} MB 之间（0 = 不限）。")
    settings = {"max_items": max_items, "max_total_mb": max_total_mb}
    tmp = SETTINGS_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, SETTINGS_PATH)
    return settings


def _dir_bytes(path: Path) -> int:
    total = 0
    try:
        for p in path.rglob("*"):
            if p.is_file():
                try:
                    total += p.stat().st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


def _download_files() -> list[Path]:
    if not DOWNLOADS.is_dir():
        return []
    result: list[Path] = []
    for p in DOWNLOADS.iterdir():
        if p.is_file() and p.name != INDEX_NAME and not p.name.endswith(".part"):
            result.append(p)
    return result


def _load_index() -> dict[str, Any]:
    data = _read_json(DOWNLOADS / INDEX_NAME)
    return data if isinstance(data, dict) else {}


def _resolve_source(meta: dict[str, Any], downloads: list[Path], index: dict[str, Any]) -> Path | None:
    """Find the downloaded original belonging to an output item, never a user's local file."""
    downloads_real = DOWNLOADS.resolve()
    raw = meta.get("source_file")
    if raw:
        p = Path(str(raw))
        try:
            if p.is_file() and p.resolve().parent == downloads_real:
                return p
        except OSError:
            pass
    aid = str(meta.get("aweme_id") or "")
    if aid:
        entry = index.get(aid)
        if isinstance(entry, dict) and entry.get("file"):
            p = DOWNLOADS / str(entry["file"])
            if p.is_file():
                return p
        # dydl names files with a "_<aweme_id>.mp4" suffix.
        for p in downloads:
            if p.name.endswith(f"_{aid}.mp4"):
                return p
    return None


def list_items() -> list[dict[str, Any]]:
    """Completed processed items, newest first."""
    if not OUT_ROOT.is_dir():
        return []
    downloads = _download_files()
    index = _load_index()
    items: list[dict[str, Any]] = []
    for d in OUT_ROOT.iterdir():
        if not d.is_dir() or d.is_symlink():
            continue
        meta = _read_json(d / "meta.json")
        if not isinstance(meta, dict):
            continue
        source = _resolve_source(meta, downloads, index)
        dbytes = _dir_bytes(d)
        srcbytes = source.stat().st_size if source else 0
        try:
            created = float(meta.get("created") or d.stat().st_mtime)
        except (TypeError, ValueError):
            created = d.stat().st_mtime
        items.append({
            "name": d.name,
            "path": d,
            "title": str(meta.get("title") or d.name),
            "created": created,
            "model": str(meta.get("model") or ""),
            "duration": meta.get("duration"),
            "bytes": dbytes,
            "source_file": str(source) if source else None,
            "download_bytes": srcbytes,
            "total_bytes": dbytes + srcbytes,
        })
    items.sort(key=lambda i: (i["created"], i["name"]), reverse=True)
    return items


def get_stats() -> dict[str, Any]:
    items = list_items()
    downloads = _download_files()
    outputs_bytes = sum(int(i["bytes"]) for i in items)
    downloads_bytes = sum(p.stat().st_size for p in downloads if p.is_file())
    complete_names = {i["name"] for i in items}
    pending_bytes = 0
    if OUT_ROOT.is_dir():
        for d in OUT_ROOT.iterdir():
            if d.is_dir() and d.name not in complete_names:
                pending_bytes += _dir_bytes(d)
    public_items = [{
        "name": i["name"],
        "title": i["title"],
        "created": i["created"],
        "model": i["model"],
        "duration": i["duration"],
        "bytes": i["bytes"],
        "download_bytes": i["download_bytes"],
        "total_bytes": i["total_bytes"],
    } for i in items]
    return {
        "item_count": len(items),
        "downloads_count": len(downloads),
        "outputs_bytes": outputs_bytes,
        "downloads_bytes": downloads_bytes,
        "pending_bytes": pending_bytes,
        "total_bytes": outputs_bytes + downloads_bytes + pending_bytes,
        "items": public_items,
        "out_dir": str(OUT_ROOT),
        "downloads_dir": str(DOWNLOADS),
        "settings_path": str(SETTINGS_PATH),
    }


def cleanup() -> dict[str, Any]:
    """Apply the current settings, deleting oldest complete items (and their source downloads)."""
    settings = load_settings()
    max_items = settings["max_items"]
    cap_bytes = settings["max_total_mb"] * 1024 * 1024
    items = list_items()
    downloads = _download_files()
    index = _load_index()

    kept: list[dict[str, Any]] = []
    kept_bytes = 0
    removed_items: list[dict[str, Any]] = []
    removed_downloads: list[str] = []
    failures: list[str] = []
    freed = 0

    for position, item in enumerate(items):
        footprint = int(item["total_bytes"])
        keep = True
        if position > 0:
            if max_items > 0 and len(kept) >= max_items:
                keep = False
            elif cap_bytes > 0 and kept_bytes + footprint > cap_bytes:
                keep = False
        if not keep:
            try:
                shutil.rmtree(item["path"])
                freed += int(item["bytes"])
                removed_items.append({
                    "name": item["name"],
                    "title": item["title"],
                    "bytes": item["bytes"],
                    "reason": "count" if (max_items > 0 and len(kept) >= max_items) else "size",
                })
                continue
            except OSError as exc:
                failures.append(f"{item['name']}: {exc}")
        kept.append(item)
        kept_bytes += footprint

    referenced: set[Path] = set()
    for item in kept:
        if item.get("source_file"):
            try:
                referenced.add(Path(item["source_file"]).resolve())
            except OSError:
                pass

    for p in downloads:
        try:
            if p.resolve() in referenced:
                continue
            size = p.stat().st_size
            p.unlink()
            freed += size
            removed_downloads.append(p.name)
        except OSError:
            pass

    # Drop stale dydl index entries whose files were removed.
    if index:
        kept_index = {}
        for key, entry in index.items():
            if not isinstance(entry, dict):
                continue
            file_name = entry.get("file")
            if file_name and (DOWNLOADS / str(file_name)).is_file():
                kept_index[key] = entry
        if kept_index != index:
            try:
                (DOWNLOADS / INDEX_NAME).write_text(
                    json.dumps(kept_index, ensure_ascii=False, indent=1), encoding="utf-8"
                )
            except OSError:
                pass

    stats = get_stats()
    return {
        "removed_items": removed_items,
        "removed_downloads": removed_downloads,
        "removed_items_count": len(removed_items),
        "removed_downloads_count": len(removed_downloads),
        "freed_bytes": freed,
        "kept_items": len(kept),
        "failures": failures,
        "settings": settings,
        "stats": stats,
    }
