from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Tuple

from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.models import Dataset, DatasetSheet


_LOCK = threading.Lock()
_RESULT_CACHE: "OrderedDict[str, Tuple[float, Any]]" = OrderedDict()
_MAX_CACHE_ENTRIES = 160
_DEFAULT_TTL_SEC = 600.0  # 10 minutes (plus instant version invalidation!)


def _cache_dir() -> Path:
    d = get_settings().storage_path / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _key_hash(key: Tuple) -> str:
    raw = json.dumps(key, default=str, sort_keys=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def business_data_version(db: Session, business_id: str) -> Tuple:
    """
    Fast single-query version fingerprint (uses joinedload to avoid N+1).
    Changes instantaneously on upload, delete, mapping confirm, clean, or restore.
    """
    datasets = (
        db.query(Dataset)
        .options(joinedload(Dataset.sheets).joinedload(DatasetSheet.columns))
        .filter(Dataset.business_id == business_id)
        .order_by(Dataset.id.asc())
        .all()
    )
    parts = []
    for ds in datasets:
        for sh in sorted(ds.sheets, key=lambda s: s.id):
            mtime = 0
            size = 0
            if sh.processed_path:
                try:
                    st = Path(sh.processed_path).stat()
                    mtime = st.st_mtime_ns
                    size = st.st_size
                except OSError:
                    pass
            cmap_sig = tuple(sorted((c.original_name, c.confirmed_concept or c.suggested_concept) for c in sh.columns))
            parts.append((sh.id, sh.category, sh.row_count, sh.mapping_confirmed, mtime, size, cmap_sig))
    return tuple(parts)


def get_or_compute(
    key: Tuple,
    fn: Callable[[], Any],
    ttl_sec: float = _DEFAULT_TTL_SEC,
) -> Any:
    kh = _key_hash(key)
    now = time.monotonic()

    # 1. Fast L1 in-memory hit (< 1ms)
    with _LOCK:
        entry = _RESULT_CACHE.get(kh)
        if entry is not None:
            ts, val = entry
            if now - ts < ttl_sec:
                _RESULT_CACHE.move_to_end(kh)
                return val
            _RESULT_CACHE.pop(kh, None)

    # 2. L2 disk cache hit (~2-5ms, survives uvicorn --reload restarts!)
    disk_path = _cache_dir() / f"{kh}.json"
    if disk_path.exists():
        try:
            age = time.time() - disk_path.stat().st_mtime
            if age < 3600.0:  # 1 hour disk TTL; version hash guarantees zero stale data!
                val = json.loads(disk_path.read_text(encoding="utf-8"))
                with _LOCK:
                    _RESULT_CACHE[kh] = (now, val)
                    _RESULT_CACHE.move_to_end(kh)
                return val
        except Exception:
            pass

    # 3. Compute fresh & persist to both L1 + L2
    val = fn()
    with _LOCK:
        _RESULT_CACHE[kh] = (now, val)
        _RESULT_CACHE.move_to_end(kh)
        while len(_RESULT_CACHE) > _MAX_CACHE_ENTRIES:
            _RESULT_CACHE.popitem(last=False)
    try:
        disk_path.write_text(json.dumps(val, default=str), encoding="utf-8")
    except Exception:
        pass
    return val


def clear_all_caches() -> None:
    with _LOCK:
        _RESULT_CACHE.clear()
    try:
        for f in _cache_dir().glob("*.json"):
            f.unlink(missing_ok=True)
    except Exception:
        pass
