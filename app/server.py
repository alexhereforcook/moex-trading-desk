"""Web server. Run: python3 run.py  (or uvicorn app.server:app)."""
import os

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import jobs, market_api, strategies_api, vol_api

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
app = FastAPI(title="Trading Desk")


def _key(key):
    try:
        return vol_api.resolve(key)
    except KeyError:
        raise HTTPException(404, f"unknown asset {key}")


@app.get("/api/overview")
def overview():
    return dict(assets=vol_api.all_summaries(), paper=vol_api.paper(), job=jobs.busy())


@app.get("/api/assets")
def assets():
    return vol_api.all_summaries()


@app.get("/api/vol/{key}")
def vol(key: str):
    k = _key(key)
    if not vol_api.has_snapshot(k):
        raise HTTPException(404, f"no data for {k} yet — press BUILD FROM ISS")
    return vol_api.payload(k)


@app.post("/api/vol/{key}/rebuild")
def rebuild(key: str):
    job, started = jobs.rebuild(_key(key))
    return dict(job=job, started=started)


@app.get("/api/paper")
def paper():
    return vol_api.paper()


@app.post("/api/paper/mark")
def paper_mark():
    job, started = jobs.mark_paper()
    return dict(job=job, started=started)


@app.get("/api/strategies")
def strategies():
    return dict(items=strategies_api.summary_list(), available=strategies_api.available(), job=jobs.busy())


@app.get("/api/strategies/{slug}")
def strategy(slug: str):
    try:
        return strategies_api.detail(slug)
    except KeyError:
        raise HTTPException(404, f"{slug} is not in strategies/STATUS.md")


@app.post("/api/strategies/backtest")
def backtest(body: dict = Body(...)):
    av = strategies_api.available()
    s, t, tf = body.get("strategy", ""), body.get("ticker", ""), body.get("tf", "D").upper()
    t = next((x for x in av["tickers"] if x.upper() == t.upper()), None)
    if s not in av["strategies"] or not t or tf not in av["tfs"]:
        raise HTTPException(400, f"usage: BT <strategy> <ticker> [D|H]; strategies {', '.join(av['strategies'])}, "
                                 f"tickers {', '.join(av['tickers'])}")
    job, started = jobs.backtest(s, t, tf)
    return dict(job=job, started=started)


@app.get("/api/market/dist/{ticker}")
def market_dist(ticker: str, tf: str = "D"):
    try:
        return market_api.dist(ticker, tf)
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\""))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))


@app.get("/api/market/positioning")
def market_positioning():
    return market_api.positioning()


@app.post("/api/market/positioning/update")
def market_positioning_update():
    job, started = jobs.futoi(market_api.POS_TICKERS)
    return dict(job=job, started=started)


@app.get("/api/market/heat")
def market_heat(force: bool = False):
    if force:
        market_api._cache.pop("heat", None)
    try:
        return market_api.heat()
    except Exception as e:                                  # noqa: BLE001 - ISS down: say so, never fake numbers
        raise HTTPException(503, f"ISS unavailable: {str(e).splitlines()[0][:200]}")



@app.get("/api/jobs/{jid}")
def job(jid: str):
    j = jobs.get(jid)
    if not j:
        raise HTTPException(404, "no such job")
    return j


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC, "index.html"))


app.mount("/static", StaticFiles(directory=STATIC), name="static")
