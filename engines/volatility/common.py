"""Shared settings: the underlying comes from the command-line argument (default SBER).

    python fetch_moex.py GAZP     # options on a stock
    python fetch_moex.py Si       # options on a future (USD/RUB)
"""
import os
import sys

# key -> (MOEX option underlying code, name, kind)
#   spot — options on stocks (premium-paid, European), fut — options on futures (margined)
ASSETS = {
    "SBER": ("SBRF", "Sberbank", "spot"),
    "GAZP": ("GAZR", "Gazprom", "spot"),
    "LKOH": ("LKOH", "Lukoil", "spot"),
    "GMKN": ("GMKN", "Nornickel", "spot"),
    "VTBR": ("VTBR", "VTB", "spot"),
    "ROSN": ("ROSN", "Rosneft", "spot"),
    "YDEX": ("YDEX", "Yandex", "spot"),
    "Si": ("Si", "USD/RUB (futures)", "fut"),
    "RTS": ("RTS", "RTS Index (futures)", "fut"),
    "CNY": ("CNY", "CNY/RUB (futures)", "fut"),
    "BR": ("BR", "Brent crude (futures)", "fut"),
    "GOLD": ("GOLD", "Gold (futures)", "fut"),
    "MIX": ("MIX", "MOEX Index (futures)", "fut"),
    "SBRF": ("SBRF", "Sberbank (futures)", "fut"),
    "GAZR": ("GAZR", "Gazprom (futures)", "fut"),
    "NG": ("NG", "Natural gas (futures)", "fut"),
    "MXI": ("MXI", "MOEX Index mini (futures)", "fut"),
    "Eu": ("Eu", "EUR/RUB (futures)", "fut"),
    "SILV": ("SILV", "Silver (futures)", "fut"),
    "NASD": ("NASD", "Nasdaq 100 (futures)", "fut"),
    "SPYF": ("SPYF", "S&P 500 (futures)", "fut"),
}
_lookup = {k.upper(): k for k in ASSETS}

arg = sys.argv[1] if len(sys.argv) > 1 else "SBER"
if arg.upper() not in _lookup:
    sys.exit(f"Unknown asset {arg}. Available: {', '.join(ASSETS)}")
TICKER = _lookup[arg.upper()]
ASSET_CODE, NAME, KIND = ASSETS[TICKER]
FUT = KIND == "fut"

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", TICKER + ("_fut" if FUT and TICKER in ("SBRF", "GAZR") else ""))
os.makedirs(DATA, exist_ok=True)
