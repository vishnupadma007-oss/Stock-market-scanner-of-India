"""The stocks to scan: NSE F&O (futures & options) stocks.

The current list is downloaded from NSE's F&O lot-size file. If NSE can't be
reached, the copy saved below (taken from that file in Dec 2026) is used.
"""
from __future__ import annotations

import csv
import io

import requests

NSE_FO_LIST_URL = "https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv"

FALLBACK_FO_SYMBOLS = [
    '360ONE', 'ABB', 'ABCAPITAL', 'ACUTAAS', 'ADANIENSOL', 'ADANIENT', 'ADANIGREEN',
    'ADANIPORTS', 'ADANIPOWER', 'ALKEM', 'AMBER', 'AMBUJACEM', 'ANANDRATHI',
    'ANGELONE', 'APARINDS', 'APLAPOLLO', 'APOLLOHOSP', 'ASHOKLEY', 'ASIANPAINT',
    'ASTRAL', 'ATHERENERG', 'AUBANK', 'AUROPHARMA', 'AXISBANK', 'BAJAJ-AUTO',
    'BAJAJFINSV', 'BAJFINANCE', 'BANDHANBNK', 'BANKBARODA', 'BANKINDIA', 'BDL', 'BEL',
    'BHARATFORG', 'BHARTIARTL', 'BHEL', 'BIOCON', 'BLUESTARCO', 'BOSCHLTD', 'BPCL',
    'BRITANNIA', 'BSE', 'CAMS', 'CANBK', 'CDSL', 'CGPOWER', 'CHOLAFIN', 'CIPLA',
    'COALINDIA', 'COCHINSHIP', 'COFORGE', 'COLPAL', 'CONCOR', 'COROMANDEL', 'CROMPTON',
    'CUB', 'CUMMINSIND', 'DABUR', 'DATAPATTNS', 'DELHIVERY', 'DIVISLAB', 'DIXON',
    'DLF', 'DMART', 'DRREDDY', 'EICHERMOT', 'ENRIN', 'ETERNAL', 'FEDERALBNK',
    'FORCEMOT', 'FORTIS', 'GAIL', 'GLENMARK', 'GMRAIRPORT', 'GODFRYPHLP', 'GODREJCP',
    'GODREJPROP', 'GRASIM', 'GVT&D', 'HAL', 'HAVELLS', 'HCLTECH', 'HDFCAMC',
    'HDFCBANK', 'HDFCLIFE', 'HEROMOTOCO', 'HINDALCO', 'HINDPETRO', 'HINDUNILVR',
    'HINDZINC', 'HYUNDAI', 'ICICIBANK', 'ICICIGI', 'ICICILIFE', 'IDEA', 'IDFCFIRSTB',
    'INDHOTEL', 'INDIANB', 'INDIGO', 'INDUSINDBK', 'INDUSTOWER', 'INFY', 'INOXWIND',
    'IOC', 'IRFC', 'ITC', 'JINDALSTEL', 'JIOFIN', 'JSWENERGY', 'JSWSTEEL', 'JUBLFOOD',
    'KALYANKJIL', 'KARURVYSYA', 'KAYNES', 'KEI', 'KFINTECH', 'KOTAKBANK', 'KPITTECH',
    'LAURUSLABS', 'LICHSGFIN', 'LICI', 'LODHA', 'LT', 'LTF', 'LTM', 'LUPIN', 'M&M',
    'MAHABANK', 'MANAPPURAM', 'MANKIND', 'MARICO', 'MARUTI', 'MAXHEALTH', 'MAZDOCK',
    'MCX', 'MFSL', 'MOTHERSON', 'MOTILALOFS', 'MPHASIS', 'MUTHOOTFIN', 'NAM-INDIA',
    'NATIONALUM', 'NAUKRI', 'NAVINFLUOR', 'NBCC', 'NESTLEIND', 'NHPC', 'NMDC', 'NTPC',
    'NYKAA', 'OBEROIRLTY', 'OFSS', 'OIL', 'ONGC', 'PAGEIND', 'PATANJALI', 'PAYTM',
    'PERSISTENT', 'PETRONET', 'PFC', 'PGEL', 'PHOENIXLTD', 'PIDILITIND', 'PIIND',
    'PNB', 'PNBHOUSING', 'POLICYBZR', 'POLYCAB', 'POWERGRID', 'POWERINDIA',
    'PREMIERENE', 'PRESTIGE', 'RADICO', 'RBLBANK', 'RECLTD', 'RELIANCE', 'RVNL',
    'SAGILITY', 'SAIL', 'SBICARD', 'SBILIFE', 'SBIN', 'SHREECEM', 'SHRIRAMFIN',
    'SIEMENS', 'SOLARINDS', 'SONACOMS', 'SRF', 'SUNPHARMA', 'SUPREMEIND', 'SUZLON',
    'SWIGGY', 'SYRMA', 'TATACONSUM', 'TATAELXSI', 'TATAPOWER', 'TATASTEEL', 'TCS',
    'TECHM', 'TIINDIA', 'TITAN', 'TMPV', 'TORNTPHARM', 'TRENT', 'TVSMOTOR',
    'UJJIVANSFB', 'ULTRACEMCO', 'UNIONBANK', 'UNITDSPR', 'UNOMINDA', 'UPL', 'VBL',
    'VEDL', 'VMM', 'VOLTAS', 'WAAREEENER', 'WIPRO', 'YESBANK', 'ZYDUSLIFE',
]


def fetch_fo_symbols(timeout: float = 10.0) -> list[str]:
    """Return the current NSE F&O stock symbols (indices excluded)."""
    try:
        resp = requests.get(
            NSE_FO_LIST_URL, timeout=timeout, headers={"User-Agent": "Mozilla/5.0"}
        )
        resp.raise_for_status()
        rows = list(csv.reader(io.StringIO(resp.text)))
        symbols = sorted(
            {
                r[1].strip()
                for r in rows[1:]
                if len(r) > 1
                and r[1].strip()
                and r[1].strip().upper() != "SYMBOL"
                and not r[0].strip().upper().startswith("NIFTY")
            }
        )
        if len(symbols) > 50:  # sanity check that we parsed the real file
            return symbols
    except (requests.RequestException, ValueError, IndexError):
        pass
    return list(FALLBACK_FO_SYMBOLS)


def to_yahoo(symbol: str) -> str:
    return f"{symbol}.NS"


def from_yahoo(ticker: str) -> str:
    return ticker[:-3] if ticker.endswith(".NS") else ticker
