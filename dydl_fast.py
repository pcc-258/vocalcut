#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dydl CLI wrapper with fast multi-connection Range download for larger videos.

The Douyin CDN sometimes throttles a single connection and one CDN line can be
much slower than another (measured 0.6 MB/s on line 0 vs 6.5 MB/s on line 3 for
the same 1080p file). For files >= 8 MB we:
  * probe line=0..4 with a small Range request and use the fastest CDN line;
  * split the file into 8 HTTP Range chunks and fetch them in parallel;
  * optionally report byte progress to the parent through
    VOCALCUT_DL_PROGRESS (so the local UI does not sit at 2% for minutes).

Small files and any failure fall back to dydl's original single-stream download.
"""

from __future__ import annotations

import math
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

import dydl.cli as dc

_ORIGINAL_DOWNLOAD = dc.download
MIN_PARALLEL_BYTES = 8 * 1024 * 1024
MAX_WORKERS = 8
_PROBE_BYTES = 256 * 1024
_LINE_RE = re.compile(r"(?i)([?&]line=)\d+")

_local = threading.local()

# Progress is shared by the parallel threads and written atomically because
# the parent reads it while the download is still running.
_PROGRESS_PATH = os.environ.get("VOCALCUT_DL_PROGRESS", "")
_progress_lock = threading.Lock()
_progress = {"got": 0, "total": 0, "last": 0.0}


def _emit_progress(force: bool = False) -> None:
    path = _PROGRESS_PATH
    if not path:
        return
    now = time.monotonic()
    with _progress_lock:
        if not force and now - _progress["last"] < 0.4:
            return
        _progress["last"] = now
        got, total = _progress["got"], _progress["total"]
    try:
        tmp = Path(path + ".tmp")
        tmp.write_text(f"{got} {total}", encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def _reset_progress(total: int = 0) -> None:
    with _progress_lock:
        _progress["got"] = 0
        _progress["total"] = max(0, int(total))
        _progress["last"] = 0.0
    _emit_progress(force=True)


def _add_progress(n: int) -> None:
    with _progress_lock:
        _progress["got"] += max(0, int(n))
    _emit_progress()


def _headers(referer):
    h = {"User-Agent": dc.UA_MOBILE, "Accept": "*/*"}
    if referer:
        h["Referer"] = referer
    return h


def _session():
    sess = getattr(_local, "sess", None)
    if sess is None:
        sess = requests.Session()
        _local.sess = sess
    return sess


def _probe_line(url: str, headers: dict) -> float:
    """Download a small Range sample and return bytes/second (0 on failure)."""
    t0 = time.perf_counter()
    try:
        with requests.get(
            url, headers={**headers, "Range": f"bytes=0-{_PROBE_BYTES - 1}"},
            stream=True, timeout=(8, 20), allow_redirects=True,
        ) as r:
            if r.status_code != 206:
                return 0.0
            got = 0
            for chunk in r.iter_content(64 * 1024):
                if chunk:
                    got += len(chunk)
                if got >= _PROBE_BYTES:
                    break
        dt = max(time.perf_counter() - t0, 0.001)
        return got / dt if got else 0.0
    except Exception:
        return 0.0


def _choose_fast_line(url: str, headers: dict, verbose: bool = False) -> str:
    """Pick the fastest CDN line by probing line=0..4 with a 256 KB Range."""
    if not _LINE_RE.search(url):
        return url
    variants = []
    for i in range(5):
        cand = _LINE_RE.sub(lambda m: m.group(1) + str(i), url, count=1)
        if cand not in variants:
            variants.append(cand)
    best_url, best_rate = url, 0.0
    for cand in variants:
        rate = _probe_line(cand, headers)
        if rate > best_rate:
            best_url, best_rate = cand, rate
    if verbose and best_rate:
        dc.log(f"  fast CDN line: {best_rate / 1048576:.2f} MB/s", dc.C.DIM)
    return best_url if best_rate > 0 else url


def _parallel_download(url: str, dest, referer, verbose: bool = False) -> int:
    headers = _headers(referer)
    # Probe: a one-byte Range request tells us total size and Range support.
    probe = requests.get(
        url, headers={**headers, "Range": "bytes=0-0"},
        stream=True, timeout=(15, 60), allow_redirects=True,
    )
    try:
        if probe.status_code != 206:
            raise RuntimeError(f"server ignored Range (HTTP {probe.status_code})")
        m = re.match(r"bytes\s+0-0/(\d+)", probe.headers.get("Content-Range", ""))
        if not m:
            raise RuntimeError("no usable Content-Range")
        total = int(m.group(1))
    finally:
        probe.close()
    if total < MIN_PARALLEL_BYTES:
        raise RuntimeError("small file")

    workers = min(MAX_WORKERS, max(2, math.ceil(total / (2 * 1024 * 1024))))
    base = total // workers
    ranges = []
    for i in range(workers):
        start = i * base
        end = (i + 1) * base - 1 if i < workers - 1 else total - 1
        ranges.append((start, end))

    part = dest.with_suffix(dest.suffix + ".part")
    _reset_progress(total)
    with open(part, "wb") as fh:
        fh.truncate(total)

    def fetch(bounds):
        start, end = bounds
        expected = end - start + 1
        got = 0
        with _session().get(
            url, headers={**headers, "Range": f"bytes={start}-{end}"},
            stream=True, timeout=(15, 120), allow_redirects=True,
        ) as resp:
            if resp.status_code != 206:
                raise RuntimeError(f"chunk {start}-{end}: HTTP {resp.status_code}")
            with open(part, "r+b") as fh:
                fh.seek(start)
                for chunk in resp.iter_content(256 * 1024):
                    if not chunk:
                        continue
                    got += len(chunk)
                    if got > expected:
                        raise RuntimeError(f"chunk {start}-{end}: too many bytes")
                    fh.write(chunk)
                    _add_progress(len(chunk))
        if got != expected:
            raise RuntimeError(f"chunk {start}-{end}: got {got}/{expected}")
        return got

    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(fetch, bounds) for bounds in ranges]
            for fut in as_completed(futs):
                fut.result()
        if part.stat().st_size != total:
            raise RuntimeError("final size mismatch")
        part.replace(dest)
        _emit_progress(force=True)
        return total
    except Exception:
        _reset_progress(0)
        try:
            part.unlink()
        except OSError:
            pass
        raise


def fast_download(sess, url, dest, verbose, referer=dc.REFERER):
    """Drop-in replacement for dydl.cli.download."""
    try:
        chosen = _choose_fast_line(url, _headers(referer), verbose)
        got = _parallel_download(chosen, dest, referer, verbose)
        if verbose:
            dc.log(f"  parallel x{MAX_WORKERS}: {dc.human_size(got)}", dc.C.DIM)
        return got
    except Exception as exc:
        if verbose:
            dc.log(f"  parallel failed ({exc}); falling back to single stream", dc.C.Y)
        _reset_progress(0)
        return _ORIGINAL_DOWNLOAD(sess, url, dest, verbose, referer)


dc.download = fast_download


if __name__ == "__main__":
    try:
        sys.exit(dc.main())
    except KeyboardInterrupt:
        dc.log("Interrupted", dc.C.Y)
        sys.exit(130)
