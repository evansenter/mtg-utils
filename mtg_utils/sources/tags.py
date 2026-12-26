"""Scryfall's oracle tags, reduced to the categories `pass` counts.

One 6 MB file holds every tag for every card, so it is read whole and kept as
lists of oracle ids. Asking the search endpoint instead means 30 or more
queries a deck, because it cuts a query off at 1,000 characters.
"""
import gzip
import json
import subprocess
import time
import zlib

from mtg_utils.categories import CATEGORIES, category_ids
from mtg_utils.sources import UA_TOOL

INDEX = "https://api.scryfall.com/bulk-data/oracle-tags"

# People tag new cards after they come out, so an old copy goes stale.
MAX_AGE_DAYS = 30


def _get(url):
    for attempt in range(3):
        r = subprocess.run(["curl", "-sfL", "-H", f"User-Agent: {UA_TOOL}",
                            "-H", "Accept: */*", url], capture_output=True)
        if r.returncode == 0 and r.stdout:
            return r.stdout
        time.sleep(0.5 + attempt)
    raise SystemExit("Scryfall's tag file did not download")


def _download():
    try:
        index = json.loads(_get(INDEX))
        text = gzip.decompress(_get(index["jsonl_download_uri"])).decode("utf-8")
        tags = [json.loads(l) for l in text.splitlines() if l.strip()]
        return index["updated_at"][:10], category_ids(tags)
    except (ValueError, KeyError, TypeError, OSError, EOFError,
            zlib.error) as e:
        raise SystemExit(f"Scryfall's tag file could not be read: {e!r}")


def _saved(cache_path, spec):
    """The saved copy, or None when it is missing, damaged or for other
    CATEGORIES. It is only a copy, so nothing wrong with it may stop a run."""
    try:
        with open(cache_path, encoding="utf-8") as f:
            d = json.load(f)
        if d["spec"] == spec and d["ids"].keys() == spec.keys():
            return {"asked": float(d["asked"]), "date": str(d["date"]),
                    "ids": {k: set(v) for k, v in d["ids"].items()}}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def tag_fetch(cache_path=None, now=None):
    """(date of the tags, {label: set of oracle ids}, problem or None).

    NETWORK when the cache is missing, over MAX_AGE_DAYS old, or built from other
    CATEGORIES. An old copy is still used when a fresh one cannot be had, and
    tags that cannot be saved are still returned. `problem` says so: a tag
    Scryfall renamed would otherwise go unreported for as long as a cache exists.
    """
    now = time.time() if now is None else now
    spec = json.loads(json.dumps(CATEGORIES))
    old = _saved(cache_path, spec)
    problem = None
    if old is None or now - old["asked"] > MAX_AGE_DAYS * 86400:
        try:
            date, ids = _download()
        except SystemExit as e:
            if old is None:
                raise
            problem = f"using the tags of {old['date']}: {e}"
        else:
            try:
                if cache_path:
                    with open(cache_path, "w", encoding="utf-8") as f:
                        json.dump({"asked": now, "date": date, "spec": spec,
                                   "ids": {k: sorted(v)
                                           for k, v in ids.items()}}, f)
            except OSError as e:
                problem = f"could not save the tags: {e}"
            return date, ids, problem
    return old["date"], old["ids"], problem
