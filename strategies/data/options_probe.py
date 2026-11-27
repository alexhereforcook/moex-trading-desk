"""Research: how much daily option history ISS has for Si and RTS. Nothing is built on this yet.

For each sample date the full day of FORTS option history is requested
(history/engines/futures/markets/options/securities.json?date=...). The endpoint has no filter by
underlying, so if the rows come sorted by SECID the Si/RI blocks are located by binary search over
pages; otherwise the whole day is scanned. Per date and underlying it counts series, strikes, rows
with a settlement price, traded rows, open interest, and which price columns exist (bid/ask or not).

Continuity: for a few dates the most-held option is followed through its own history to see whether
every trading day has a row.

Output: data/history_meta/options_coverage.csv, data/history_meta/options_columns.txt;
raw rows are cached in data/history/_options/<date>.csv.

Older series are on ISS under renamed SECIDs (Si65000BI5_2015); an earlier version of this probe missed
them and reported no history before mid-2016. `probe-day` lists every SECID ISS returns for a date.
Findings are written up in docs/option_history.md.
"""
import math
import os
import re

import pandas as pd

from . import iss
from .contracts import contract_year
from .frames import concat
from .history import HISTORY, META

PATH = "history/engines/futures/markets/options/securities.json"
PREFIXES = ("Si", "RI")
# Si72500BC4, RI120000BL5D, Si65000BI5_2015, Si22300I8_2008: underlying, strike, settlement type
# (absent on codes before ~2009), month letter (A-L call, M-X put), year digit, optional weekly letter,
# optional year suffix (ISS renames expired options to <SECID>_<YEAR> once the code is reused, exactly
# like futures; the suffix follows the trade date's decade)
SECID = re.compile(r"^(Si|RI)(\d+(?:\.\d+)?)([AB])?([A-X])(\d)([A-E])?(?:_(\d{4}))?$")
CACHE = os.path.join(HISTORY, "_options")


def default_dates(today=None):
    today = pd.Timestamp(today or pd.Timestamp.today().normalize())
    dates = [pd.Timestamp(y, m, 15) for y in range(2006, today.year + 1) for m in (1, 7)]
    dates = [d for d in dates if d < today - pd.Timedelta(days=20)]
    dates += list(pd.bdate_range(end=today - pd.Timedelta(days=1), periods=10))
    return dates


class Day:
    """Paged access to one date of option history, with a page cache."""

    def __init__(self, date):
        self.date = date.strftime("%Y-%m-%d")
        self.pages = {}
        first = self._get(0)
        self.total, self.size = self._cursor
        self.n = math.ceil(self.total / self.size) if self.size else 0
        self.pages[0] = first

    def _get(self, start):
        d = iss.get(PATH, {"date": self.date, "start": start})
        cur = d.get("history.cursor")
        if cur and cur["data"]:
            c = dict(zip(cur["columns"], cur["data"][0]))
            self._cursor = (c["TOTAL"], c["PAGESIZE"])
        else:
            self._cursor = (0, 0)
        return iss.table(d["history"])

    def page(self, i):
        if i not in self.pages:
            self.pages[i] = self._get(i * self.size)
        return self.pages[i]

    def sort_key(self):
        """Ordering of SECID across pages, or None if unsorted. ISS sorts case-insensitively; that is
        tried first because single pages often look sorted under plain ordering too (no mixed-case
        neighbours), and searching for 'Si' with plain ordering lands after 'SN...' and misses Si."""
        if self.n < 2:
            return str.casefold
        a, b = self.page(0).SECID.astype(str).tolist(), self.page(self.n - 1).SECID.astype(str).tolist()
        for key in (str.casefold, str):
            ka, kb = [key(x) for x in a], [key(x) for x in b]
            if ka == sorted(ka) and kb == sorted(kb) and ka[-1] <= kb[0]:
                return key
        return None

    def rows_for(self, prefixes):
        key = self.sort_key()
        if key is None:
            print(f"  {self.date}: rows not sorted by SECID, scanning all {self.n} pages")
            df = concat([self.page(i) for i in range(self.n)], ignore_index=True)
            return df[df.SECID.astype(str).str.match(SECID)].reset_index(drop=True)
        out = []
        for p in prefixes:
            lo, hi = 0, self.n - 1                   # first page whose last SECID >= prefix
            while lo < hi:
                mid = (lo + hi) // 2
                pg = self.page(mid)
                if pg.empty or key(str(pg.SECID.iloc[-1])) >= key(p):
                    hi = mid
                else:
                    lo = mid + 1
            i = lo
            while i < self.n:
                pg = self.page(i)
                if pg.empty:
                    break
                out.append(pg)
                if key(str(pg.SECID.iloc[-1])) > key(p) and not str(pg.SECID.iloc[-1]).startswith(p):
                    break
                i += 1
        df = concat(out, ignore_index=True).drop_duplicates()
        if df.empty:
            return df
        return df[df.SECID.astype(str).str.match(SECID)].reset_index(drop=True)


def load_day(date):
    """Si/RI option rows on the first trading day on or after `date` (cached)."""
    os.makedirs(CACHE, exist_ok=True)
    for shift in range(7):
        d = date + pd.Timedelta(days=shift)
        if d.dayofweek >= 5:
            continue
        path = os.path.join(CACHE, f"{d.date()}.csv")
        if os.path.exists(path):
            df = pd.read_csv(path)
            if not df.empty or shift == 6:
                return d, df
            continue
        day = Day(d)
        df = day.rows_for(PREFIXES) if day.total else pd.DataFrame()
        df.to_csv(path, index=False)
        print(f"  {d.date()}: {day.total} option rows on FORTS, {len(df)} Si/RI, {len(day.pages)} pages read")
        if not df.empty:
            return d, df
    return date, pd.DataFrame()


def parse(df, date):
    """Split SECIDs into underlying, strike, call/put, month, year, weekly letter. Rows whose SECID does
    not match are dropped. (The frame and the extracted parts must share one index: a filtered frame
    with gaps in its index used to misalign them and feed NaN months into ord().)"""
    df = df.reset_index(drop=True)
    m = df.SECID.astype(str).str.extract(SECID)
    m.columns = ["und", "strike", "settle_type", "month", "ydigit", "weekly", "suffix_year"]
    out = pd.concat([df, m], axis=1).dropna(subset=["month", "ydigit"]).reset_index(drop=True)
    out["strike"] = out.strike.astype(float)
    letter = out.month.map(lambda c: ord(c) - ord("A"))
    out["is_call"] = letter < 12
    out["month_num"] = letter % 12 + 1
    # the _YYYY suffix follows the decade of the trade date, not the contract (RI...BF0_2000 traded in
    # 2009 is a 2010 option): the year always comes from the trade date and the year digit
    out["year"] = [contract_year([date], mo, int(y))[0] for mo, y in zip(out.month_num, out.ydigit)]
    out["series"] = (out.und + out.year.astype(str) + "-" + out.month_num.astype(str).str.zfill(2)
                     + out.weekly.fillna("").map(lambda w: f"w{w}" if w else ""))
    return out


def num(df, col):
    return pd.to_numeric(df[col], errors="coerce") if col in df else pd.Series(float("nan"), index=df.index)


def summarize(date, df):
    rows = []
    quote_cols = [c for c in df.columns if re.search(r"BID|OFFER|ASK", c)]
    for und in PREFIXES:
        d = df[df.und == und]
        if d.empty:
            rows.append({"date": date.date(), "und": und, "rows": 0})
            continue
        settle, vol, oi = num(d, "SETTLEPRICE"), num(d, "VOLUME"), num(d, "OPENPOSITION")
        strikes = d.groupby("series").strike.nunique()
        monthly = d[d.weekly.isna()]
        front = monthly.sort_values(["year", "month_num"]).series.iloc[0] if not monthly.empty else None
        fr = d[d.series == front]
        rows.append({
            "date": date.date(), "und": und, "rows": len(d), "series": d.series.nunique(),
            "weekly_series": d[d.weekly.notna()].series.nunique(),
            "strikes_per_series_median": strikes.median(), "front_series": front,
            "front_strikes": fr.strike.nunique(), "front_strikes_oi": fr[num(fr, "OPENPOSITION") > 0].strike.nunique(),
            "front_strikes_traded": fr[num(fr, "VOLUME") > 0].strike.nunique(),
            "with_settle": int((settle > 0).sum()), "traded": int((vol > 0).sum()), "with_oi": int((oi > 0).sum()),
            "quote_cols": ",".join(c for c in quote_cols if num(d, c).notna().any()) or "none",
        })
    return rows


def continuity(secid, around):
    """Weekdays between the first and last row of one option's own history vs rows present."""
    h = iss.paged(f"history/engines/futures/markets/options/securities/{secid}.json", "history")
    if h.empty:
        return None
    dates = pd.to_datetime(h.TRADEDATE).drop_duplicates()
    dates = dates[(dates > around - pd.Timedelta(days=400)) & (dates < around + pd.Timedelta(days=200))]
    if dates.empty:
        return None
    span = pd.bdate_range(dates.min(), dates.max())
    have = pd.DatetimeIndex(dates)
    settle = pd.to_numeric(h.set_index(pd.to_datetime(h.TRADEDATE)).SETTLEPRICE, errors="coerce")
    return {"secid": secid, "first": dates.min().date(), "last": dates.max().date(), "weekdays": len(span),
            "rows": len(have.intersection(span)), "missing": len(span.difference(have)),
            "rows_with_settle": int((settle > 0).sum())}


def secid_shape(secid):
    """Code shape for grouping: digits -> 9, e.g. RI120000BC6 -> RI999999BC9, RTS-3.16M... -> RTS-9.99M..."""
    return re.sub(r"\d", "9", str(secid))


def probe_day(date, market="forts", max_pages=400):
    """Diagnostics: read every page ISS returns for one date of futures (forts) or options history and
    print the total, the most common SECID shapes and every SECID that looks like Si / RTS.
    Raw rows go to data/history/_probe/<market>_<date>.csv."""
    path = f"history/engines/futures/markets/{market}/securities.json"
    frames, start, total = [], 0, None
    while len(frames) < max_pages:
        d = iss.get(path, {"date": date.strftime("%Y-%m-%d"), "start": start})
        part = iss.table(d["history"])
        cur = d.get("history.cursor")
        if cur and cur["data"]:
            total = dict(zip(cur["columns"], cur["data"][0]))["TOTAL"]
        if part.empty:
            break
        frames.append(part)
        start += len(part)
        if total is not None and start >= total:
            break
    df = concat(frames, ignore_index=True)
    out_dir = os.path.join(HISTORY, "_probe")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"{market}_{date.date()}.csv")
    df.to_csv(out, index=False)
    print(f"{market} {date.date()}: {len(df)} rows read (ISS total {total}), {len(frames)} pages"
          + ("  [stopped at --max-pages]" if total and len(df) < total else ""))
    if df.empty:
        return df
    ids = df.SECID.astype(str)
    print("\nmost common SECID shapes:")
    print(ids.map(secid_shape).value_counts().head(15).to_string())
    like = ids[ids.str.contains(r"^(?:Si|RI|SI|RTS|USD|ED)|Si-|RTS-", regex=True)].drop_duplicates().sort_values()
    print(f"\nSi/RTS-like SECIDs: {len(like)}")
    print(", ".join(like.head(60)) + (" ..." if len(like) > 60 else ""))
    if "SHORTNAME" in df or "SECNAME" in df:
        col = "SHORTNAME" if "SHORTNAME" in df else "SECNAME"
        print(f"\n{col} examples: " + ", ".join(df.loc[like.index[:10], col].astype(str)))
    print(f"\nsaved: {out}")
    return df


def run(dates=None):
    dates = [pd.Timestamp(d) for d in dates] if dates else default_dates()
    dates = sorted(set(dates))
    print(f"option history probe: {len(dates)} sample dates")
    summary, columns, picks = [], {}, []
    seen = set()
    for d in dates:
        day, df = load_day(d)
        if day in seen:
            continue                                 # a weekend sample shifted onto a date already read
        seen.add(day)
        if df.empty:
            summary += [{"date": day.date(), "und": u, "rows": 0} for u in PREFIXES]
            continue
        columns.setdefault(tuple(df.columns), day.date())
        p = parse(df, day)
        summary += summarize(day, p)
        if d.month == 7 or d == dates[-1]:
            for und in PREFIXES:
                q = p[p.und == und]
                if not q.empty:
                    picks.append((q.loc[num(q, "OPENPOSITION").fillna(-1).idxmax(), "SECID"], day))
    cov = pd.DataFrame(summary)
    os.makedirs(META, exist_ok=True)
    cov.to_csv(os.path.join(META, "options_coverage.csv"), index=False)
    print(cov.to_string(index=False))

    print("\ncontinuity of the most-held option:")
    cont = [c for c in (continuity(s, day) for s, day in picks[-8:]) if c]   # recent years matter most
    cdf = pd.DataFrame(cont)
    if not cdf.empty:
        print(cdf.to_string(index=False))
    with open(os.path.join(META, "options_columns.txt"), "w") as f:
        for cols, first in columns.items():
            f.write(f"first seen {first}: {', '.join(cols)}\n")
        f.write("\ncontinuity of the most-held option per sample:\n")
        f.write(cdf.to_string(index=False) if not cdf.empty else "none\n")
    print(f"\nsaved: {os.path.join(META, 'options_coverage.csv')}")
