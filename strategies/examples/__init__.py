"""Example strategies used to validate the backtester (expected to fail the protocol)."""
from .donchian import Donchian
from .mean_reversion import MeanReversion

STRATEGIES = {s.name: s for s in (Donchian, MeanReversion)}
