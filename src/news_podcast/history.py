"""Simple history store for deduplication across runs.

We store one JSON object per line (JSONL) with URLs and titles used in a run.
On the next run, we load the last N days and filter out stories we've already
covered.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def normalize_url(url: str) -> str:
    """Normalize URL for dedupe.

    Default: lowercase host, drop fragment, and drop most query params.
    Exception: keep identity-defining query params for sites like Hacker News
    where the story ID is in the query string.
    """
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower() or "https"
    netloc = parts.netloc.lower()
    path = parts.path.rstrip("/") or "/"

    query = ""
    if netloc.endswith("news.ycombinator.com") and path == "/item":
        params = dict(parse_qsl(parts.query, keep_blank_values=True))
        if "id" in params:
            query = urlencode({"id": params["id"]})

    return urlunsplit((scheme, netloc, path, query, ""))


def normalize_title(title: str) -> str:
    return " ".join(title.lower().strip().split())


@dataclass(frozen=True)
class SeenIndex:
    urls: set[str]
    titles: set[str]


def load_seen(history_file: str, *, days: int) -> SeenIndex:
    path = Path(history_file)
    if not path.exists():
        return SeenIndex(urls=set(), titles=set())

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    urls: set[str] = set()
    titles: set[str] = set()

    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue

        ts_raw = obj.get("ts")
        try:
            ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
        except Exception:
            ts = None
        if ts is not None and ts < cutoff:
            continue

        for it in obj.get("items", []) or []:
            u = it.get("url")
            t = it.get("title")
            if u:
                urls.add(normalize_url(str(u)))
            if t:
                titles.add(normalize_title(str(t)))

    return SeenIndex(urls=urls, titles=titles)


def append_run(
    history_file: str,
    *,
    run_id: str,
    items: Iterable[dict],
) -> None:
    path = Path(history_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    obj = {
        "ts": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "run_id": run_id,
        "items": list(items),
    }
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")

