#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dydl CLI wrapper with multi-connection Range download for larger videos.

The Douyin CDN sometimes throttles a single connection (we measured ~0.4 MB/s on
one 87 MB download and ~4 MB/s on others). For files >= 8 MB we split into 8
HTTP Range chunks and fetch them in parallel, then join into the final MP4.
Small files and any failure fall back to dydl's original single-stream download.
"""

from __future__ import annotations

import math
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

import dydl.cli as dc

_ORIGINAL_DOWNLOAD = dc.download
MIN_PARALLEL_BYTES = 8 * 1024 * 1024
MAX_WORKERS = 8
_local = threading.local()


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
        return total
    except Exception:
        try:
            part.unlink()
        except OSError:
            pass
        raise


def fast_download(sess, url, dest, verbose, referer=dc.REFERER):
    """Drop-in replacement for dydl.cli.download."""
    try:
        got = _parallel_download(url, dest, referer, verbose)
        if verbose:
            dc.log(f"  parallel x{MAX_WORKERS}: {dc.human_size(got)}", dc.C.DIM)
        return got
    except Exception as exc:
        if verbose:
            dc.log(f"  parallel failed ({exc}); falling back to single stream", dc.C.Y)
        return _ORIGINAL_DOWNLOAD(sess, url, dest, verbose, referer)


dc.download = fast_download


if __name__ == "__main__":
    try:
        sys.exit(dc.main())
    except KeyboardInterrupt:
        dc.log("Interrupted", dc.C.Y)
        sys.exit(130)
