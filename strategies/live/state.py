"""Persistent state and journals of the live job (strategies/paper/).

state.json: positions we believe we hold, the last processed bar, ids of orders already sent (duplicate
protection), start equity, halt flag and reason. Journals (CSV, append only): decisions.csv (one row per processed
bar), orders.csv (one row per order with its fill), alerts.csv.
"""
import csv
import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

ORDER_NS = uuid.UUID("6f1c3d2e-8a4b-4c5d-9e0f-1a2b3c4d5e6f")
DECISION_COLS = ["time", "bar", "trading_date", "contract", "signal", "size", "target", "position_before", "orders",
                 "note", "equity"]
ORDER_COLS = ["time", "bar", "contract", "instrument", "leg", "direction", "lots", "order_id", "status",
              "lots_executed", "price", "reference_open", "commission", "message"]
ALERT_COLS = ["time", "level", "check", "message"]


@dataclass
class State:
    positions: dict = field(default_factory=dict)         # {contract id: signed lots}
    last_bar: str = ""
    sent: list = field(default_factory=list)              # order ids already sent (confirmed or pending)
    pending: dict = field(default_factory=dict)           # {order id: {contract, qty}} sent, no response recorded yet
    start_equity: float = 0.0
    halted: bool = False
    halt_reason: str = ""
    comm_sandbox: float = 0.0                             # cumulative commissions charged by the sandbox, RUB
    comm_real: float = 0.0                                # the same fills at the real tariff, RUB

    @classmethod
    def load(cls, path):
        if not os.path.exists(path):
            return cls()
        with open(path) as f:
            return cls(**json.load(f))

    def save(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(asdict(self), f, indent=1, sort_keys=True)
        os.replace(tmp, path)                              # atomic: a crash never leaves half a state file


def order_id(bar, contract, target, leg):
    """Idempotency key: the same (bar, contract, target, leg) always gives the same id."""
    return str(uuid.uuid5(ORDER_NS, f"{bar}|{contract}|{target}|{leg}"))


def append(path, cols, row):
    new = not os.path.exists(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in cols})


def now_utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
