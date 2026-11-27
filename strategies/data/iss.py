"""Minimal MOEX ISS client: retries with backoff, paging, one request at a time.

ISS drops connections now and then and often rejects foreign IPs, so every request is retried
with exponential backoff, and a final failure raises ISSUnavailable with a VPN hint.
Requests are sequential on purpose: ISS dislikes parallel bulk downloads.
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

import pandas as pd

from .. import tls
from .frames import concat

ISS = "https://iss.moex.com/iss"
VPN_HINT = ("MOEX ISS is not responding. It often rejects foreign IPs: turn off the VPN "
            "(or exclude iss.moex.com from it) and run the command again.")


class ISSUnavailable(RuntimeError):
    pass


def get(path, params=None, tries=5, timeout=30):
    """GET an ISS JSON endpoint. `path` is relative to /iss, without the .json suffix handling."""
    q = {"iss.meta": "off", **(params or {})}
    url = f"{ISS}/{path}?{urllib.parse.urlencode(q)}"
    last = None
    for i in range(tries):
        try:
            with tls.urlopen(url, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8-sig"))
        except urllib.error.HTTPError as e:
            if 400 <= e.code < 500 and e.code != 429:
                raise                                   # a bad request will not get better
            last = e
        except (urllib.error.URLError, OSError, ValueError) as e:   # timeouts, resets, HTML instead of JSON
            last = e
        if i < tries - 1:
            time.sleep(min(2 ** i, 20))
    raise ISSUnavailable(f"{url}\n  last error: {last!r}\n{VPN_HINT}")


def ping():
    """Fail fast with a clear message before a long download."""
    get("index.json", {"iss.only": "engines"}, tries=2, timeout=15)


def table(block):
    return pd.DataFrame(block["data"], columns=block["columns"])


def paged(path, block, params=None):
    """All rows of a paged ISS block. Uses `<block>.cursor` when present, otherwise reads until empty."""
    params = dict(params or {})
    frames, start = [], 0
    while True:
        d = get(path, {**params, "start": start})
        part = table(d[block])
        if part.empty:
            break
        frames.append(part)
        start += len(part)
        cur = d.get(f"{block}.cursor")
        if cur and cur["data"]:
            c = dict(zip(cur["columns"], cur["data"][0]))
            if start >= c["TOTAL"]:
                break
    return concat(frames, ignore_index=True)
