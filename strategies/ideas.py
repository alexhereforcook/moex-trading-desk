"""Idea registry: strategies/IDEAS.md.

Every idea gets an entry before its first backtest: hypothesis, economic logic, family, data, registration
date. Each entry carries a ```json block with the machine-readable part:

    {"id": "I-001", "family": "trend", "strategies": ["donchian"], "registered": "2026-11-15", "status": "tested"}

The family is what the Deflated Sharpe counts trials over (journal.trials): every strategy of a family adds
to the same trial count. The backtester refuses to run a strategy that is not listed in any entry (require()).
"""
import json
import os
import re

ROOT = os.path.dirname(os.path.abspath(__file__))
IDEAS = os.path.join(ROOT, "IDEAS.md")
FIELDS = ("id", "family", "strategies", "registered", "status")


class NotRegistered(RuntimeError):
    pass


def load(path=None):
    """All entries (json blocks) of IDEAS.md, in file order."""
    path = path or IDEAS
    if not os.path.exists(path):
        return []
    out = []
    for block in re.findall(r"```json\n(.*?)\n```", open(path, encoding="utf-8").read(), re.S):
        e = json.loads(block)
        missing = [k for k in FIELDS if k not in e]
        if missing:
            raise ValueError(f"IDEAS.md entry {e.get('id', '?')} is missing {missing}")
        out.append(e)
    ids = [e["id"] for e in out]
    if len(ids) != len(set(ids)):
        raise ValueError("IDEAS.md has duplicate idea ids")
    return out


def entry_of(strategy_name, path=None):
    for e in load(path):
        if strategy_name in e["strategies"]:
            return e
    return None


def require(strategy_name, path=None):
    """The idea entry of a strategy; raises NotRegistered if IDEAS.md has none (no backtest without it)."""
    e = entry_of(strategy_name, path)
    if e is None:
        raise NotRegistered(f"strategy '{strategy_name}' is not registered in strategies/IDEAS.md: "
                            f"add an entry (hypothesis, economic logic, family, data, date) before any backtest")
    return e


def family_of(strategy_name, path=None):
    return require(strategy_name, path)["family"]


def family_strategies(family, path=None):
    """Every strategy name registered under a family (all ideas of the family)."""
    return sorted({s for e in load(path) if e["family"] == family for s in e["strategies"]})
