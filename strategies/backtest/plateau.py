"""Parameter plateau: pick parameters at the centre of a stable region, not at the single best point.

The grid is indexed by step positions per parameter. Neighbourhood = Chebyshev distance <= radius in index
steps (valid points only). Smoothed Sharpe = mean Sharpe over the neighbourhood, the point included.
"""
from collections import deque

import numpy as np

PLATEAU_RADIUS = 1
PLATEAU_RATIO = 0.5          # "good" point: Sharpe > 0 and > 50% of the grid maximum
MIN_GRID_TRADES = 20         # grid points with fewer round trips over the period cannot be chosen (NaN Sharpe)
MIN_REGION = 3               # connected good region around the chosen point must have at least this many points


def index_of(p, grid):
    return tuple(grid[k].index(p[k]) for k in grid)


def _dist(a, b):
    return max(abs(x - y) for x, y in zip(a, b))


def smoothed(points, sharpes, grid, radius=PLATEAU_RADIUS):
    idx = [index_of(p, grid) for p in points]
    s = np.asarray(sharpes, float)
    with np.errstate(all="ignore"):
        out = np.array([np.nanmean(s[[j for j, q in enumerate(idx) if _dist(q, a) <= radius]])
                        if np.isfinite(s[[j for j, q in enumerate(idx) if _dist(q, a) <= radius]]).any() else np.nan
                        for a in idx])
    return np.where(np.isnan(s), np.nan, out)          # an untradable point is never a centre


def select(points, sharpes, grid, radius=PLATEAU_RADIUS):
    """Index of the plateau centre: argmax of the smoothed Sharpe; ties go to the point with the larger
    neighbourhood (inside the plateau rather than on its edge), then to the higher raw Sharpe."""
    sm = smoothed(points, sharpes, grid, radius)
    idx = [index_of(p, grid) for p in points]
    size = np.array([sum(_dist(q, a) <= radius for q in idx) for a in idx])
    key = np.where(np.isnan(sm), -np.inf, np.round(sm, 10))
    order = np.lexsort((np.nan_to_num(np.asarray(sharpes, float), nan=-np.inf), size, key))
    return int(order[-1]), sm


def region(points, sharpes, grid, start, ratio=PLATEAU_RATIO):
    """Connected set (Chebyshev adjacency 1) of good points containing `start` (empty if start is not good)."""
    s = np.asarray(sharpes, float)
    good = (s > 0) & (s > ratio * np.nanmax(s))
    if not good[start]:
        return []
    idx = [index_of(p, grid) for p in points]
    seen, q = {start}, deque([start])
    while q:
        i = q.popleft()
        for j in range(len(points)):
            if j not in seen and good[j] and _dist(idx[i], idx[j]) == 1:
                seen.add(j)
                q.append(j)
    return sorted(seen)


def analyse(points, sharpes, grid, radius=PLATEAU_RADIUS):
    s = np.asarray(sharpes, float)
    chosen, sm = select(points, s, grid, radius)
    best = int(np.nanargmax(s))
    good = (s > 0) & (s > PLATEAU_RATIO * np.nanmax(s))
    reg_c = region(points, s, grid, chosen)
    reg_b = region(points, s, grid, best)
    ci = index_of(points[chosen], grid)
    edge = [k for k, i in zip(grid, ci) if len(grid[k]) > 1 and i in (0, len(grid[k]) - 1)]
    return {"chosen": chosen, "best": best, "smoothed": sm, "good_share": float(good.mean()), "edge": edge,
            "region_chosen": len(reg_c), "region_best": len(reg_b),
            "best_isolated": len(reg_b) < MIN_REGION, "max_sharpe": float(np.nanmax(s)),
            "untradable": int(np.isnan(s).sum())}


def heatmap(points, sharpe_sets, grid, chosen, best, path, title):
    """PNG heatmaps (one panel per entry of sharpe_sets: {label: sharpes}) for the first two parameters."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    keys = list(grid)
    if len(keys) < 2:
        keys = keys + ["_"]
        grid = {**grid, "_": [0]}
        points = [{**p, "_": 0} for p in points]
    k0, k1 = keys[:2]
    fig, axes = plt.subplots(1, len(sharpe_sets), figsize=(5.2 * len(sharpe_sets), 4.2), facecolor="black")
    axes = np.atleast_1d(axes)
    allv = np.concatenate([np.asarray(v, float) for v in sharpe_sets.values()])
    lim = max(abs(np.nanmin(allv)), abs(np.nanmax(allv)), 1e-6)
    for ax, (label, vals) in zip(axes, sharpe_sets.items()):
        m = np.full((len(grid[k0]), len(grid[k1])), np.nan)
        for p, v in zip(points, vals):
            m[grid[k0].index(p[k0]), grid[k1].index(p[k1])] = v
        im = ax.imshow(m, cmap="RdYlGn", vmin=-lim, vmax=lim, origin="lower", aspect="auto")
        for i in range(m.shape[0]):
            for j in range(m.shape[1]):
                if not np.isnan(m[i, j]):
                    ax.text(j, i, f"{m[i, j]:.2f}", ha="center", va="center", fontsize=7, color="black")
        pc, pb = points[chosen], points[best]
        ax.scatter([grid[k1].index(pc[k1])], [grid[k0].index(pc[k0])], marker="s", s=300, facecolors="none",
                   edgecolors="#00bfff", linewidths=2)
        ax.scatter([grid[k1].index(pb[k1])], [grid[k0].index(pb[k0])], marker="x", s=200, color="white", linewidths=2)
        ax.set_xticks(range(len(grid[k1])), [str(v) for v in grid[k1]])
        ax.set_yticks(range(len(grid[k0])), [str(v) for v in grid[k0]])
        ax.set_xlabel(k1, color="#cccccc")
        ax.set_ylabel(k0, color="#cccccc")
        ax.set_title(f"{title}: Sharpe {label}", color="#ffb000", fontsize=9, fontfamily="monospace")
        ax.tick_params(colors="#cccccc")
        ax.set_facecolor("black")
        fig.colorbar(im, ax=ax, fraction=0.046)
    fig.text(0.01, 0.01, "square = chosen (plateau centre), x = raw maximum", color="#999999", fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=100, facecolor="black")
    plt.close(fig)
