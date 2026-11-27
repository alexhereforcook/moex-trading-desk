"""Small DataFrame helpers shared by the data modules."""
import pandas as pd


def concat(frames, columns=None, **kw):
    """pd.concat without the inputs pandas warns about (and will treat differently in future versions):
    missing or empty frames are skipped, and columns that are entirely NA in one frame are dropped from
    that frame before concatenating (they come back as NaN). Column order follows the inputs.
    Returns an empty frame with `columns` when nothing is left."""
    frames = [f for f in frames if f is not None and not f.empty]
    if not frames:
        return pd.DataFrame(columns=columns)
    if len(frames) == 1:
        return frames[0].copy()
    order = list(dict.fromkeys(c for f in frames for c in f.columns))
    trimmed = [f.loc[:, f.notna().any()] for f in frames]
    out = pd.concat(trimmed, **kw)
    return out.reindex(columns=order)
