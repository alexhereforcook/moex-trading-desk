"""Strategy interface.

A strategy turns bars into target positions: signals(view)[i] is the position wanted after bar i closes,
using view rows 0..i only; the engine executes it at the next tradable bar's open. `view` holds back-adjusted
open/high/low/close and volume (data.strategy_view). Signals must be scale-invariant (ratios, comparisons,
z-scores), because the back-adjustment multiplies each past segment by a constant: the look-ahead check of
the protocol verifies both causality and scale invariance.

Signals may be computed vectorised over the whole series; the protocol corrupts future bars at random cut
points and fails the strategy if any past signal changes.
"""
import copy
import itertools


class Strategy:
    name = "base"
    params = {}            # chosen (pre-registered) parameters
    grid = {}              # values per parameter for walk-forward selection and the robustness grid

    def __init__(self, **params):
        self.params = {**type(self).params, **params}

    def with_params(self, **params):
        s = copy.copy(self)
        s.params = {**self.params, **params}
        return s

    def valid(self, params):
        """Override to exclude meaningless grid points (e.g. exit window >= entry window)."""
        return True

    def grid_points(self):
        keys = list(self.grid)
        pts = [dict(zip(keys, v)) for v in itertools.product(*(self.grid[k] for k in keys))]
        return [p for p in pts if self.valid({**self.params, **p})]

    def signals(self, view):
        raise NotImplementedError
