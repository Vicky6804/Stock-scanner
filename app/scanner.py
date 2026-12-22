"""
2026 Ross Cameron-Adapted Momentum Scanner for Crypto, Indian, and US stocks.
"""
from __future__ import annotations

import concurrent.futures
import math
import logging
import os
import statistics
from collections import Counter
from datetime import date, datetime, time as dtime, timedelta, timezone
import time
from dataclasses import dataclass, asdict, fields
from threading import Lock
from typing import List, Optional, Dict, Any
from zoneinfo import ZoneInfo

import requests
import yfinance as yf

from app.indicators import ema

# yfinance bulk downloads share a module-level results buffer.
_stock_download_lock = Lock()


def _download_stock_history(symbols, period):
    with _stock_download_lock:
        return yf.download(
            tickers=symbols,
            period=period,
            interval="1d",
            group_by="ticker",
            threads=True,
            auto_adjust=False,
            progress=False,
            timeout=15,
        )


# Curated NSE watchlist used by the 60-day gainers view (app/gainers.py).
# The momentum shortlist uses a dynamic NSE index universe instead (NseMomentumConfig.index).
# Curated 2026 NSE Momentum & Hot-Sector Universe (Lower-priced ₹20–₹500 + high-beta movers)
NSE_UNIVERSE = [
    # Defence, Aerospace & Railways
    "BEL.NS", "MAZDOCK.NS", "COCHINSHIP.NS", "GRSE.NS", "BDL.NS",
    "RVNL.NS", "IRFC.NS", "IRCON.NS", "RAILTEL.NS", "TEXRAIL.NS", "TITAGARH.NS",
    # Renewables, Power & EV
    "SUZLON.NS", "INOXWIND.NS", "IREDA.NS", "TATAPOWER.NS", "NHPC.NS",
    "SJVN.NS", "JSWENERGY.NS", "JPPOWER.NS", "RPOWER.NS", "OLECTRA.NS",
    # Tech, AI, Telecom & Semiconductors
    "TATATECH.NS", "KPITTECH.NS", "IDEA.NS", "HFCL.NS", "TEJASNET.NS",
    "STLTECH.NS", "TANLA.NS", "SUBEXLTD.NS", "ETERNAL.NS", "PAYTM.NS",
    # PSU Banks & Fintech
    "YESBANK.NS", "IDFCFIRSTB.NS", "IOB.NS", "UCOBANK.NS", "CENTRALBK.NS",
    "MAHABANK.NS", "PNB.NS", "UNIONBANK.NS", "JIOFIN.NS", "HUDCO.NS",
    # Metals, Infra & Chemicals
    "SAIL.NS", "NMDC.NS", "NATIONALUM.NS", "HINDZINC.NS", "HINDCOPPER.NS",
    "NCC.NS", "NBCC.NS", "HCC.NS", "GMRAIRPORT.NS", "IRB.NS",
    # Pharma / Biotech / Healthcare
    "BIOCON.NS", "LAURUSLABS.NS", "GRANULES.NS", "MOREPENLAB.NS", "MARKSANS.NS",
]

# Curated liquid US common stocks. This is a watchlist, not all US listings.
US_UNIVERSE = [
    "SOFI", "HOOD", "NU", "AFRM", "UPST", "PYPL", "HIMS", "CLOV",
    "RIVN", "LCID", "NIO", "LI", "XPEV", "CHPT", "EVGO", "QS",
    "ACHR", "JOBY", "LUNR", "RKLB", "ASTS", "PL", "SOUN", "BBAI",
    "AI", "PATH", "IONQ", "RGTI", "QUBT", "QBTS", "MARA", "RIOT",
    "CLSK", "HUT", "IREN", "BITF", "OPEN", "SNAP", "PINS", "DKNG",
    "GME", "AMC", "BB", "NOK", "F", "AAL", "CCL", "WBD",
]

STABLECOINS = {
    "USDCUSDT", "FDUSDUSDT", "TUSDUSDT", "BUSDUSDT", "USDPUSDT",
    "DAIUSDT", "EURUSDT", "USDEUSDT", "USD1USDT", "XUSDUSDT",
}


@dataclass
class ScanResult:
    symbol: str
    market: str  # "CRYPTO", "NSE", or "US"
    price: float
    currency: str
    change_pct: float
    rvol: float
    total_volume: float  # Quote volume in USD (Crypto) or shares (stocks)
    turnover: float      # USD millions (Crypto/US) or INR crores (NSE)
    day_high: float
    day_low: float
    high_hold_pct: float  # How close price is to day high (0-100%)
    float_or_mcap: Optional[str]
    score: float
    signals: List[str]
    risk_flag: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _score_candidate(
    rvol: float,
    change_pct: float,
    turnover_usd_or_cr: float,
    in_price_sweet_spot: bool,
    high_hold_pct: float,
    low_supply_bonus: bool = False,
) -> float:
    """Weighted 0-100 momentum score."""
    # 1. RVOL (max 35 pts) - 5x is Ross Cameron benchmark
    rvol_pts = min(35.0, (rvol / 5.0) * 25.0) if rvol >= 1.5 else (rvol / 1.5) * 8.0

    # 2. % Change (max 25 pts) - 10% to 30%+
    if change_pct <= 0:
        chg_pts = 0.0
    elif change_pct < 10:
        chg_pts = (change_pct / 10.0) * 15.0
    elif change_pct <= 35:
        chg_pts = 15.0 + ((change_pct - 10.0) / 25.0) * 10.0
    else:
        chg_pts = 22.0  # Slight penalty for extreme overextension

    # 3. Liquidity / Total Volume (max 15 pts)
    liq_pts = min(15.0, 5.0 + (turnover_usd_or_cr / 50.0) * 10.0)

    # 4. Lower-price sweet spot (15 pts)
    price_pts = 15.0 if in_price_sweet_spot else 5.0

    # 5. High-hold & Low-supply (max 10 pts)
    hold_pts = (high_hold_pct / 100.0) * 6.0
    supply_pts = 4.0 if low_supply_bonus else 0.0

    return round(min(100.0, rvol_pts + chg_pts + liq_pts + price_pts + hold_pts + supply_pts), 1)


def scan_crypto(limit: int = 5) -> List[ScanResult]:
    """
    Scan Binance Spot USDT pairs for 2026 Ross Cameron momentum criteria:
    - Lower price: $0.05 - $20.00
    - High Total Volume: >= $5M 24h quote volume
    - High Relative Volume (RVOL) vs 14-day average
    - Positive momentum (% change)
    """
    url = "https://api.binance.com/api/v3/ticker/24hr"
    resp = requests.get(url, timeout=10)
    resp.raise_for_status()
    tickers = resp.json()

    if not isinstance(tickers, list):
        raise ValueError("Binance returned an invalid ticker response")

    # Pre-filter liquid, lower-priced, green USDT pairs
    candidates = []
    for t in tickers:
        sym = t.get("symbol", "")
        if not sym.endswith("USDT") or sym in STABLECOINS:
            continue
        try:
            price = float(t["lastPrice"])
            chg = float(t["priceChangePercent"])
            qvol = float(t["quoteVolume"])
            high = float(t["highPrice"])
            low = float(t["lowPrice"])
        except (KeyError, ValueError, TypeError):
            continue

        # Lower price ($0.05 - $20.00), min $5M 24h volume, green on day (>= 3%)
        if all(math.isfinite(v) for v in (price, chg, qvol, high, low)) and 0.05 <= price <= 20.0 and qvol >= 5_000_000 and chg >= 3.0 and low <= price <= high:
            candidates.append((sym, price, chg, qvol, high, low))

    # Sort by % change * log-volume proxy to pick top 25 for 14-day RVOL check
    candidates.sort(key=lambda x: x[2] * (x[3] ** 0.25), reverse=True)
    top_candidates = candidates[:25]

    def fetch_rvol(item):
        sym, price, chg, qvol, high, low = item
        try:
            k_url = f"https://api.binance.com/api/v3/klines?symbol={sym}&interval=1d&limit=15"
            kr = requests.get(k_url, timeout=6)
            kr.raise_for_status()
            klines = kr.json()
            if not isinstance(klines, list) or len(klines) < 15:
                return None
            # Exclude today's incomplete candle (last element)
            hist_qvols = [float(k[7]) for k in klines[:-1]]
            if len(hist_qvols) < 14 or not all(math.isfinite(v) and v > 0 for v in hist_qvols):
                return None
            avg_qvol = sum(hist_qvols) / len(hist_qvols)
            rvol = round(qvol / avg_qvol, 2)

            rng = high - low
            high_hold = round(((price - low) / rng) * 100.0, 1) if rng > 0 else 50.0
            in_sweet_spot = 0.20 <= price <= 15.0

            signals = []
            if rvol >= 5.0:
                signals.append(f"🔥 {rvol}x RVOL (5x+)")
            elif rvol >= 2.5:
                signals.append(f"⚡ {rvol}x RVOL")
            if chg >= 30.0:
                signals.append(f"🚀 +{chg:.1f}% Ultra-Momentum")
            elif chg >= 10.0:
                signals.append(f"📈 +{chg:.1f}% Breakout")
            if high_hold >= 75.0:
                signals.append("💪 Holding Near Highs")

            risk = "⚠️ Extended (>45%)" if chg > 45.0 else None
            score = _score_candidate(
                rvol=rvol,
                change_pct=chg,
                turnover_usd_or_cr=qvol / 1_000_000.0,
                in_price_sweet_spot=in_sweet_spot,
                high_hold_pct=high_hold,
                low_supply_bonus=False,
            )

            return ScanResult(
                symbol=sym.replace("USDT", "/USDT"),
                market="CRYPTO",
                price=round(price, 4),
                currency="$",
                change_pct=round(chg, 2),
                rvol=rvol,
                total_volume=round(qvol, 0),
                turnover=round(qvol / 1_000_000.0, 2),  # in $M
                day_high=round(high, 4),
                day_low=round(low, 4),
                high_hold_pct=high_hold,
                float_or_mcap=f"${qvol/1e6:.1f}M 24h Vol",
                score=score,
                signals=signals or ["Momentum Watch"],
                risk_flag=risk,
            )
        except Exception:
            logging.getLogger(__name__).warning("Crypto candle unavailable for %s", sym, exc_info=True)
            return None

    results: List[ScanResult] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        for res in ex.map(fetch_rvol, top_candidates):
            if res is not None:
                results.append(res)

    if top_candidates and not results:
        raise ValueError("Crypto candle data unavailable")
    results.sort(key=lambda r: r.score, reverse=True)
    return results[:limit]


@dataclass(frozen=True)
class NseMomentumConfig:
    """Thresholds for the NSE intraday shortlist. Override any field with an
    environment variable named NSE_MOMENTUM_<FIELD>, e.g. NSE_MOMENTUM_TOD_RVOL_MIN=2."""
    index: str = "NIFTY 500"            # NSE index whose constituents form the universe
    min_price: float = 50.0             # below this one tick is a large share of a 0.4% move
    max_price: float = 10000.0
    min_avg_value_cr: float = 30.0      # 20-session average daily traded value, INR crore
    max_spread_pct: float = 0.10        # best bid/ask, checked only on a live order book
    tod_rvol_min: float = 1.5           # time-of-day relative volume threshold
    baseline_sessions: int = 20
    min_baseline_sessions: int = 10
    ema_fast: int = 9
    ema_slow: int = 20
    breakout_lookback_bars: int = 6     # "recent 5-minute high" = high of the previous 30 minutes
    breakout_recent_bars: int = 3       # the breaking bar must be one of the last 15 minutes
    breakout_volume_mult: float = 1.5   # breaking bar volume vs median volume of that 5-minute slot
    min_day_change_pct: float = 0.0
    max_day_change_pct: float = 4.0     # already up more than this = too extended
    max_vwap_extension_pct: float = 1.5 # price this far above VWAP = too extended
    min_conditions: int = 2             # of TOD-RVOL / VWAP / EMA / breakout
    intraday_candidates: int = 120      # liquid stocks checked on 5-minute bars each refresh
    limit: int = 20


def nse_momentum_config(environ=None) -> NseMomentumConfig:
    environ = os.environ if environ is None else environ
    values = {}
    for item in fields(NseMomentumConfig):
        raw = environ.get("NSE_MOMENTUM_" + item.name.upper())
        if raw is None or not str(raw).strip():
            continue
        kind = item.type if isinstance(item.type, type) else {"str": str, "float": float, "int": int}[item.type]
        try:
            value = kind(raw)
        except ValueError:
            raise ValueError(f"NSE_MOMENTUM_{item.name.upper()} must be a {kind.__name__}") from None
        if kind is not str and (not math.isfinite(value) or value < 0):
            raise ValueError(f"NSE_MOMENTUM_{item.name.upper()} must be a non-negative number")
        values[item.name] = value
    config = NseMomentumConfig(**values)
    if config.ema_fast < 1 or config.ema_slow <= config.ema_fast or config.baseline_sessions < 1 \
            or not 1 <= config.min_baseline_sessions <= config.baseline_sessions \
            or config.breakout_lookback_bars < 1 or config.breakout_recent_bars < 1 or config.limit < 1:
        raise ValueError("Invalid NSE momentum configuration")
    return config


IST = ZoneInfo("Asia/Kolkata")
BAR = timedelta(minutes=5)
NSE_OPEN, NSE_CLOSE = dtime(9, 15), dtime(15, 30)
OPENING_RANGE_END = dtime(9, 30)


@dataclass(frozen=True)
class Bar:
    start: datetime  # IST, aligned to 5 minutes
    open: float
    high: float
    low: float
    close: float
    volume: float


def _tod(moment: datetime) -> dtime:
    return moment.astimezone(IST).time()


def completed_session_bars(bars, now: datetime) -> List[Bar]:
    """Regular-session 5-minute bars that have fully closed by `now`, oldest first."""
    out = []
    for bar in bars:
        start = bar.start.astimezone(IST)
        if start.minute % 5 or start.second or not NSE_OPEN <= start.time() <= dtime(15, 25):
            continue
        if start + BAR > now:
            continue
        values = (bar.open, bar.high, bar.low, bar.close, bar.volume)
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in values):
            continue
        if bar.volume < 0 or not 0 < bar.low <= min(bar.open, bar.close) <= max(bar.open, bar.close) <= bar.high:
            continue
        out.append(Bar(start, *values))
    out.sort(key=lambda b: b.start)
    return out


def by_session(bars: List[Bar]) -> Dict[date, List[Bar]]:
    sessions: Dict[date, List[Bar]] = {}
    for bar in bars:
        sessions.setdefault(bar.start.astimezone(IST).date(), []).append(bar)
    return sessions


def tod_rvol(sessions, today: date, cutoff: dtime, baseline=20, minimum=10):
    """Cumulative volume today before `cutoff` / median cumulative volume before the
    same clock time over the previous `baseline` sessions. Returns (ratio, sessions used)."""
    current = sum(b.volume for b in sessions.get(today, []) if _tod(b.start) < cutoff)
    history = []
    for day in sorted((d for d in sessions if d < today), reverse=True)[:baseline]:
        bars = sessions[day]
        if not bars or _tod(bars[0].start) != NSE_OPEN:
            continue  # partial or late-starting session: not comparable
        total = sum(b.volume for b in bars if _tod(b.start) < cutoff)
        if total > 0:
            history.append(total)
    if len(history) < minimum:
        return None, len(history)
    typical = statistics.median(history)
    return (round(current / typical, 2) if typical > 0 else None), len(history)


def slot_median_volume(sessions, today: date, slot: dtime, baseline=20):
    """Median volume of the 5-minute bar starting at `slot` over previous sessions."""
    volumes = [b.volume for day in sorted((d for d in sessions if d < today), reverse=True)[:baseline]
               for b in sessions[day] if _tod(b.start) == slot]
    return statistics.median(volumes) if volumes else None


def opening_range_high(today_bars: List[Bar]):
    """High of the first 15 minutes (09:15-09:30), once all three 5-minute bars exist."""
    first = [b for b in today_bars if _tod(b.start) < OPENING_RANGE_END]
    return max(b.high for b in first) if len(first) == 3 else None


def find_breakout(today_bars: List[Bar], sessions, today: date, price: float, config: NseMomentumConfig):
    """Most recent bar that closed above the opening-range high (crossing it) or above the
    prior 30-minute high, within the last `breakout_recent_bars` bars, that price still holds."""
    orh = opening_range_high(today_bars)
    best = None
    for i in range(len(today_bars) - 1, max(-1, len(today_bars) - 1 - config.breakout_recent_bars), -1):
        bar = today_bars[i]
        levels = []
        if orh is not None and _tod(bar.start) >= OPENING_RANGE_END and today_bars[i - 1].close <= orh:
            levels.append(("Opening-range high", orh))  # a cross, not merely trading above it
        prior = today_bars[max(0, i - config.breakout_lookback_bars):i]
        if len(prior) >= 3:
            levels.append((f"{len(prior) * 5}-min high", max(b.high for b in prior)))
        broken = [(name, level) for name, level in levels if bar.close > level and price > level]
        if not broken:
            continue
        typical = slot_median_volume(sessions, today, _tod(bar.start), config.baseline_sessions)
        ratio = round(bar.volume / typical, 2) if typical else None
        found = dict(kind=" + ".join(name for name, _ in broken), level=max(level for _, level in broken),
                     bar_time=bar.start.astimezone(IST).strftime("%H:%M"), volume_ratio=ratio,
                     confirmed=ratio is not None and ratio >= config.breakout_volume_mult)
        if found["confirmed"]:
            return found
        best = best or found
    return best


def nse_score(avg_value_cr, rvol, above_vwap, ema_up, breakout, config: NseMomentumConfig) -> float:
    """0-100: liquidity 20, TOD-RVOL 30, VWAP 15, EMA 15, breakout 20 (8 without volume)."""
    liquidity = 20 * min(1.0, max(0.0, math.log10(avg_value_cr / config.min_avg_value_cr))) if avg_value_cr > 0 else 0
    volume = 30 * min(1.0, max(0.0, ((rvol or 0) - 1.0) / 2.0))
    trend = (15 if above_vwap else 0) + (15 if ema_up else 0)
    brk = 20 if breakout and breakout["confirmed"] else 8 if breakout else 0
    return round(liquidity + volume + trend + brk, 1)


def evaluate_nse_candidate(quote, avg_value_cr, bars, now, config: NseMomentumConfig):
    """Score one stock. `quote` carries exchange fields; `bars` are raw 5-minute bars.
    Returns (row, None) or (None, rejection reason)."""
    if avg_value_cr is None or avg_value_cr < config.min_avg_value_cr:
        return None, "insufficient_liquidity"
    completed = completed_session_bars(bars, now)
    sessions = by_session(completed)
    today = quote["session_date"]
    today_bars = sessions.get(today, [])
    if not today_bars:
        return None, "no_completed_bars_today"
    price = quote["price"]
    if abs(today_bars[-1].close / price - 1) > 0.03:
        return None, "bar_quote_mismatch"
    cutoff = (today_bars[-1].start + BAR).astimezone(IST).time()
    rvol, used = tod_rvol(sessions, today, cutoff, config.baseline_sessions, config.min_baseline_sessions)
    if rvol is None:
        return None, "insufficient_volume_history"
    closes = [b.close for b in completed]
    fast, slow = ema(closes, config.ema_fast)[-1], ema(closes, config.ema_slow)[-1]
    if fast is None or slow is None:
        return None, "insufficient_bars_for_ema"
    vwap = quote["vwap"]
    above_vwap = price > vwap
    ema_up = fast > slow
    breakout = find_breakout(today_bars, sessions, today, price, config)
    vwap_gap = (price / vwap - 1) * 100
    extended = []
    if quote["change_pct"] > config.max_day_change_pct:
        extended.append(f"Up {quote['change_pct']:.1f}% on day (max {config.max_day_change_pct:g}%)")
    if vwap_gap > config.max_vwap_extension_pct:
        extended.append(f"{vwap_gap:.1f}% above VWAP (max {config.max_vwap_extension_pct:g}%)")
    if extended:
        return None, "too_extended"
    met = {
        f"TOD-RVOL ≥ {config.tod_rvol_min:g}x": rvol >= config.tod_rvol_min,
        "Above VWAP": above_vwap,
        f"EMA{config.ema_fast} > EMA{config.ema_slow}": ema_up,
        "Breakout with volume": bool(breakout and breakout["confirmed"]),
    }
    if sum(met.values()) < config.min_conditions:
        return None, "too_few_conditions"
    if breakout is None:
        breakout_status = "No breakout"
    elif breakout["confirmed"]:
        breakout_status = f"{breakout['kind']} broken {breakout['bar_time']} ({breakout['volume_ratio']}x vol)"
    else:
        ratio = "n/a" if breakout["volume_ratio"] is None else f"{breakout['volume_ratio']}x"
        breakout_status = f"{breakout['kind']} broken {breakout['bar_time']}, weak volume ({ratio})"
    return dict(
        symbol=quote["symbol"], market="NSE", price=round(price, 2), currency="₹",
        change_pct=round(quote["change_pct"], 2), tod_rvol=rvol, rvol=rvol, rvol_sessions=used,
        rvol_as_of=cutoff.strftime("%H:%M"), vwap=round(vwap, 2), vwap_gap_pct=round(vwap_gap, 2),
        vwap_status="Above VWAP" if above_vwap else "Below VWAP",
        ema_fast=round(fast, 2), ema_slow=round(slow, 2),
        ema_status=f"EMA{config.ema_fast} {'>' if ema_up else '≤'} EMA{config.ema_slow}",
        breakout=breakout, breakout_status=breakout_status,
        turnover=round(quote["turnover_cr"], 2), avg_value_cr=round(avg_value_cr, 1),
        day_high=quote["day_high"], day_low=quote["day_low"], spread_pct=None, spread_status="Not checked",
        conditions=[name for name, ok in met.items() if ok], missing=[name for name, ok in met.items() if not ok],
        conditions_met=sum(met.values()),
        score=nse_score(avg_value_cr, rvol, above_vwap, ema_up, breakout, config),
        signals=[name for name, ok in met.items() if ok], risk_flag=None,
    ), None


def rank_nse(rows, config: NseMomentumConfig):
    """TOD-RVOL above threshold first, then score, then liquidity."""
    return sorted(rows, key=lambda r: (r["tod_rvol"] < config.tod_rvol_min, -r["score"], -r["avg_value_cr"], r["symbol"]))


def apply_spread(row, book, live, config: NseMomentumConfig, now):
    """Attach the best bid/ask spread. Only a fresh live order book is trusted;
    returns False when a reliable spread is wider than allowed."""
    if not live or not book:
        row["spread_status"] = "Unavailable (session closed)" if not live else "Unavailable"
        return True
    bid, ask, updated = book.get("bid"), book.get("ask"), book.get("updated")
    if not (bid and ask and 0 < bid <= ask) or updated is None or (now - updated).total_seconds() > 180:
        row["spread_status"] = "Unavailable"
        return True
    row["spread_pct"] = round((ask - bid) / ((ask + bid) / 2) * 100, 3)
    row["spread_status"] = f"{row['spread_pct']:.3f}%"
    return row["spread_pct"] <= config.max_spread_pct


# ---- NSE data layer: exchange snapshot + Yahoo 5-minute bars ----
_nse_cache: Dict[str, Any] = {"adtv": (None, {}, {}), "bars": {}}
_nse_cache_lock = Lock()
_last_nse_meta: Dict[str, Any] = {}


def nse_scan_meta() -> Dict[str, Any]:
    return dict(_last_nse_meta)


def _nse_number(value):
    try:
        number = float(str(value).replace(",", ""))
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _nse_snapshot(config: NseMomentumConfig, now: datetime):
    """Index constituents with exchange price, change, traded value and volume."""
    from app.nse_session import NSEClient, ROOT, stamp
    client = NSEClient()
    with client.session:
        client.session.get(ROOT, timeout=(4, 8)).raise_for_status()
        body = client.get("equity-stock-indices", index=config.index)
        observed = stamp(body.get("timestamp"))
        if observed is None:
            raise ValueError("NSE snapshot has no timestamp")
        quotes = []
        for raw in body.get("data", []):
            symbol = raw.get("symbol")
            if not isinstance(symbol, str) or symbol == config.index or raw.get("series") != "EQ":
                continue
            price, change = _nse_number(raw.get("lastPrice")), _nse_number(raw.get("pChange"))
            value, volume = _nse_number(raw.get("totalTradedValue")), _nse_number(raw.get("totalTradedVolume"))
            high, low = _nse_number(raw.get("dayHigh")), _nse_number(raw.get("dayLow"))
            if None in (price, change, value, volume, high, low) or min(price, value, volume, low) <= 0:
                continue
            vwap = value / volume  # exchange traded value / traded volume
            if not low * 0.99 <= vwap <= high * 1.01 or not low <= price <= high:
                continue
            quotes.append(dict(symbol=symbol, price=price, change_pct=change, vwap=vwap,
                               turnover_cr=value / 1e7, volume=volume, day_high=high, day_low=low,
                               session_date=observed.date()))
    if not quotes:
        raise ValueError(f"NSE {config.index} snapshot is empty")
    live = observed.date() == now.date() and NSE_OPEN <= now.time() < NSE_CLOSE
    return quotes, observed, live


def _yahoo_frames(symbols, **kwargs):
    for attempt in range(2):
        try:
            with _stock_download_lock:
                data = yf.download(tickers=symbols, group_by="ticker", threads=True, auto_adjust=False,
                                   progress=False, timeout=20, **kwargs)
            break
        except RuntimeError:
            # yfinance shares module-level state with other app features using it at the same time.
            if attempt:
                raise
            time.sleep(2)
    if data is None or data.empty:
        raise ValueError("Yahoo Finance returned no NSE data")
    return data


def _frame_for(data, ticker):
    """One ticker's OHLCV frame, or None when Yahoo returned nothing usable for it."""
    try:
        frame = data[ticker].dropna(how="all")
    except KeyError:
        return None
    if frame.empty or not {"Open", "High", "Low", "Close", "Volume"} <= set(frame.columns):
        return None
    return frame


ADTV_RETRY_SECONDS = 600


def _average_daily_value(symbols, session_date: date, sessions: int):
    """20-session average daily traded value (INR crore) from completed daily candles.
    Cached per session date; symbols Yahoo failed on are retried after 10 minutes."""
    clock = time.monotonic()
    with _nse_cache_lock:
        cached_day, cached, failed = _nse_cache["adtv"]
        if cached_day != session_date:
            cached, failed = {}, {}
        needed = [s for s in symbols if s not in cached and clock - failed.get(s, -1e9) >= ADTV_RETRY_SECONDS]
    if needed:
        data = _yahoo_frames([s + ".NS" for s in needed], start=session_date - timedelta(days=sessions * 2 + 15),
                             end=session_date, interval="1d")
        result = {}
        for symbol in needed:
            frame = _frame_for(data, symbol + ".NS")
            if frame is None:
                continue
            frame = frame.dropna(subset=["Close", "Volume"])
            frame = frame[[stamp.date() < session_date for stamp in frame.index]].tail(sessions)
            values = [float(c) * float(v) / 1e7 for c, v in zip(frame["Close"], frame["Volume"])]
            if len(values) >= min(10, sessions) and all(math.isfinite(v) for v in values):
                result[symbol] = sum(values) / len(values)
        cached = {**cached, **result}
        failed = {**failed, **{s: clock for s in needed if s not in result}}
        with _nse_cache_lock:
            _nse_cache["adtv"] = (session_date, cached, failed)
    return cached


def _intraday_bars(symbols, now: datetime):
    """~40 days of 5-minute bars per symbol, refetched once per completed 5-minute bar."""
    bucket = now.replace(minute=now.minute - now.minute % 5, second=0, microsecond=0)
    with _nse_cache_lock:
        if len(_nse_cache["bars"]) > 2000:
            _nse_cache["bars"].clear()
        missing = [s for s in symbols if _nse_cache["bars"].get(s, (None,))[0] != bucket]
    if missing:
        data = _yahoo_frames([s + ".NS" for s in missing], start=(now - timedelta(days=40)).date(),
                             end=(now + timedelta(days=1)).date(), interval="5m")
        fetched = {}
        for symbol in missing:
            frame = _frame_for(data, symbol + ".NS")
            bars = []
            if frame is not None:
                for stamp, row in frame.iterrows():
                    try:
                        bars.append(Bar(stamp.to_pydatetime().astimezone(IST), float(row["Open"]), float(row["High"]),
                                        float(row["Low"]), float(row["Close"]), float(row["Volume"])))
                    except (TypeError, ValueError, KeyError):
                        continue
            fetched[symbol] = (bucket, bars)
        with _nse_cache_lock:
            _nse_cache["bars"].update(fetched)
    with _nse_cache_lock:
        return {s: _nse_cache["bars"][s][1] for s in symbols if s in _nse_cache["bars"]}


def _order_books(symbols):
    """Best bid/ask per symbol from NSE quotes over one warmed session."""
    from app.nse_session import NSEClient, ROOT, stamp
    client = NSEClient()

    def fetch(symbol):
        try:
            raw = client.quote(symbol)
            if raw.get("metaData", {}).get("symbol") != symbol:
                return None
            book = raw.get("orderBook", {})
            return dict(bid=_nse_number(book.get("buyPrice1")), ask=_nse_number(book.get("sellPrice1")),
                        updated=stamp(raw.get("lastUpdateTime")))
        except Exception:
            logging.getLogger(__name__).debug("NSE order book unavailable: %s", symbol, exc_info=True)
            return None

    with client.session:
        client.session.get(ROOT, timeout=(4, 8)).raise_for_status()
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            return dict(zip(symbols, ex.map(fetch, symbols)))


def scan_indian_stocks(limit: Optional[int] = None, config: Optional[NseMomentumConfig] = None,
                       now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """NSE intraday momentum shortlist: liquid index constituents ranked on
    TOD-RVOL, VWAP, 5-minute EMA 9/20 and volume-confirmed breakouts.
    Candidates for review only; it places no orders."""
    global _last_nse_meta
    _last_nse_meta = {}  # a failed scan must not report the previous scan's coverage
    config = config or nse_momentum_config()
    limit = limit or config.limit
    now = (now or datetime.now(IST)).astimezone(IST)
    try:
        quotes, observed, live = _nse_snapshot(config, now)
    except requests.RequestException:
        quotes, observed, live = _nse_snapshot(config, now)  # one retry: NSE drops some connections
    session_date = quotes[0]["session_date"]
    priced = [q for q in quotes if config.min_price <= q["price"] <= config.max_price]
    adtv = _average_daily_value([q["symbol"] for q in priced], session_date, config.baseline_sessions)
    liquid = [q for q in priced if (adtv.get(q["symbol"]) or 0) >= config.min_avg_value_cr]
    moving = [q for q in liquid if config.min_day_change_pct <= q["change_pct"] <= config.max_day_change_pct]
    # Today's traded value relative to normal is the same-clock pace for every stock,
    # so it is a fair way to choose which ones get the full 5-minute check.
    moving.sort(key=lambda q: q["turnover_cr"] / adtv[q["symbol"]], reverse=True)
    checked = moving[:config.intraday_candidates]
    bars = _intraday_bars([q["symbol"] for q in checked], now) if checked else {}
    clock = now if live else datetime.combine(session_date, NSE_CLOSE, IST)
    rows, rejected = [], Counter()
    for quote in checked:
        row, reason = evaluate_nse_candidate(quote, adtv[quote["symbol"]], bars.get(quote["symbol"], []), clock, config)
        if row:
            row["as_of"] = observed.isoformat()
            rows.append(row)
        else:
            rejected[reason] += 1
    rows = rank_nse(rows, config)
    shortlist = []
    pool = rows[:limit + 10]
    books = {}
    if live and pool:
        try:
            books = _order_books([row["symbol"] for row in pool])
        except Exception:
            logging.getLogger(__name__).warning("NSE order books unavailable", exc_info=True)
    for row in pool:
        if apply_spread(row, books.get(row["symbol"]), live, config, now):
            shortlist.append(row)
        else:
            rejected["spread_too_wide"] += 1
        if len(shortlist) == limit:
            break
    if checked and not bars:
        raise ValueError("NSE 5-minute bars unavailable")
    _last_nse_meta = dict(
        source=f"NSE {config.index} snapshot (price, change, VWAP = traded value / volume, order book); "
               "Yahoo Finance 5-minute bars (TOD-RVOL, EMA, breakouts); Yahoo daily candles (average traded value)",
        snapshot_time=observed.isoformat(), session_date=session_date.isoformat(),
        session_state="Open" if live else "Last completed session",
        universe=len(quotes), price_eligible=len(priced), liquid=len(liquid), checked=len(checked),
        qualifying=len(rows), shown=len(shortlist), rejected=dict(rejected), config=asdict(config),
        message=("Waiting for the first completed 5-minute bar (09:20 IST)."
                 if checked and rejected.get("no_completed_bars_today") == len(checked) else ""),
        note="Candidates to review, not buy signals. The score is not validated against historical returns.")
    return shortlist


def scan_us_stocks(limit: int = 5) -> List[ScanResult]:
    """Rank a curated US common-stock watchlist from daily Yahoo candles."""
    data = _download_stock_history(US_UNIVERSE, "1mo")
    if data is None or data.empty:
        raise ValueError("US market data unavailable")

    results: List[ScanResult] = []
    usable_symbols = 0
    for sym in US_UNIVERSE:
        try:
            df = data[sym].dropna(subset=["Close", "High", "Low", "Volume"])
            if len(df) < 15:
                continue
            usable_symbols += 1
            latest, previous = df.iloc[-1], df.iloc[-2]
            price = float(latest["Close"])
            prev_close = float(previous["Close"])
            volume = float(latest["Volume"])
            high = float(latest["High"])
            low = float(latest["Low"])
            if not all(math.isfinite(v) for v in (price, prev_close, volume, high, low)):
                continue
            if prev_close <= 0 or not low <= price <= high:
                continue
            if not 1.0 <= price <= 20.0 or volume < 500_000:
                continue

            change = (price / prev_close - 1.0) * 100.0
            if change < 2.0:
                continue
            baseline = df["Volume"].iloc[:-1].tail(14)
            if len(baseline) != 14 or not all(math.isfinite(float(v)) and float(v) > 0 for v in baseline):
                continue
            rvol = round(volume / float(baseline.mean()), 2)
            turnover_m = price * volume / 1_000_000.0
            high_hold = round((price - low) / (high - low) * 100.0, 1) if high > low else 50.0
            signals = []
            if rvol >= 5.0:
                signals.append(f"🔥 {rvol}x RVOL (5x+)")
            elif rvol >= 2.0:
                signals.append(f"⚡ {rvol}x RVOL")
            if change >= 10.0:
                signals.append(f"🚀 +{change:.1f}% Momentum")
            elif change >= 4.0:
                signals.append(f"📈 +{change:.1f}% Breakout")
            if high_hold >= 75.0:
                signals.append("💪 Holding Near Highs")

            results.append(ScanResult(
                symbol=sym,
                market="US",
                price=round(price, 2),
                currency="$",
                change_pct=round(change, 2),
                rvol=rvol,
                total_volume=round(volume, 0),
                turnover=round(turnover_m, 2),
                day_high=round(high, 2),
                day_low=round(low, 2),
                high_hold_pct=high_hold,
                float_or_mcap=f"${turnover_m:.1f}M Turnover",
                score=_score_candidate(rvol, change, turnover_m, 2.0 <= price <= 10.0, high_hold),
                signals=signals or ["Momentum Watch"],
                risk_flag="⚠️ Extended (>30%)" if change > 30.0 else None,
            ))
        except (KeyError, TypeError, ValueError, IndexError):
            continue
    if usable_symbols == 0:
        raise ValueError("US market data has no usable symbols")
    results.sort(key=lambda r: r.score, reverse=True)
    return results[:limit]


def _timestamp(value, scale=1):
    try:
        stamp = float(value) / scale
        if math.isfinite(stamp) and stamp > 0:
            return datetime.fromtimestamp(stamp, timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError, TypeError):
        pass
    return None


def scan_session_movers(market, mode="gainers", limit=10):
    """Rank movers by regular-session change or shares, or Binance 24h statistics."""
    if market == 'indian_stocks' and mode == 'gainers':
        from app.nse_session import nse_gainers
        data = nse_gainers(20, 3, 10, 2, False, False, 'change_pct', True)
        if data['status'] != 'ok':
            raise ValueError('Validated NSE feed unavailable')
        return data['rows'][:limit]
    rows = []
    if market == "crypto":
        response = requests.get("https://api.binance.com/api/v3/ticker/24hr", timeout=10)
        response.raise_for_status()
        tickers = response.json()
        if not isinstance(tickers, list) or not tickers:
            raise ValueError("Invalid Binance ticker response")
        for ticker in tickers:
            try:
                symbol = ticker["symbol"]
                if not symbol.endswith("USDT") or symbol in STABLECOINS:
                    continue
                price = float(ticker["lastPrice"])
                change = float(ticker["priceChangePercent"])
                turnover = float(ticker["quoteVolume"])
                if not all(math.isfinite(v) for v in (price, change, turnover)) or price <= 0 or turnover < 1_000_000:
                    continue
                rows.append(dict(symbol=symbol, price=price, change_pct=change, turnover=turnover / 1e6,
                                 as_of=_timestamp(ticker.get("closeTime"), 1000)))
            except (AttributeError, KeyError, ValueError, TypeError):
                continue
        activity_key = "turnover"
    else:
        exchange = (
            yf.EquityQuery("eq", ["exchange", "NSI"]) if market == "indian_stocks" else
            yf.EquityQuery("is-in", ["exchange", "NMS", "NYQ", "ASE", "NGM", "NCM"])
        )
        filters = [exchange, yf.EquityQuery("gt", ["dayvolume", 0])]
        if mode != "active":
            filters.append(yf.EquityQuery("gt" if mode == "gainers" else "lt", ["percentchange", 0]))
        response = yf.screen(yf.EquityQuery("and", filters), size=max(25, limit),
                             sortField="dayvolume" if mode == "active" else "percentchange",
                             sortAsc=mode == "losers")
        if not isinstance(response, dict) or not isinstance(response.get("quotes"), list):
            raise ValueError("Invalid Yahoo screener response")
        for quote in response["quotes"]:
            try:
                symbol = quote["symbol"]
                if not isinstance(symbol, str) or not symbol:
                    continue
                price = float(quote["regularMarketPrice"])
                change = float(quote["regularMarketChangePercent"])
                volume = float(quote["regularMarketVolume"])
                if not all(math.isfinite(v) for v in (price, change, volume)) or price <= 0 or volume <= 0:
                    continue
                turnover = price * (volume / 1e6)
                if not math.isfinite(turnover):
                    continue
                rows.append(dict(symbol=symbol, price=price, change_pct=change, volume=volume,
                                 turnover=turnover, as_of=_timestamp(quote.get("regularMarketTime")),
                                 market_state=quote.get("marketState", "UNKNOWN"),
                                 feed="Yahoo screener - may be delayed"))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
        if response["quotes"] and not rows:
            raise ValueError("No valid screener quotes")
        activity_key = "volume"

    if mode == "gainers":
        rows = [row for row in rows if row["change_pct"] > 0]
    elif mode == "losers":
        rows = [row for row in rows if row["change_pct"] < 0]
    sort_key = activity_key if mode == "active" else "change_pct"
    return sorted(rows, key=lambda row: row[sort_key], reverse=mode != "losers")[:limit]


def scan_gainers():
    """Fetch each market's session gainers independently."""
    output, errors = {}, {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        jobs = {market: executor.submit(scan_session_movers, market)
                for market in ("crypto", "indian_stocks", "us_stocks")}
        for market, future in jobs.items():
            try:
                output[market] = future.result()
            except Exception:
                logging.getLogger(__name__).exception("Gainers provider failed: %s", market)
                output[market] = []
                errors[market] = "Market data unavailable"
    return dict(markets=output, errors=errors)


def run_full_scan() -> Dict[str, Any]:
    t0 = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        f_gainers = ex.submit(scan_gainers)
        f_crypto = ex.submit(scan_crypto, 5)
        f_nse = ex.submit(scan_indian_stocks)
        f_us = ex.submit(scan_us_stocks, 5)
        errors = {}
        try:
            crypto = [r.to_dict() for r in f_crypto.result()]
        except Exception:
            logging.getLogger(__name__).exception("Crypto scan failed")
            crypto = []
            errors["crypto"] = "Market data unavailable"
        try:
            nse = list(f_nse.result())
        except Exception:
            logging.getLogger(__name__).exception("NSE scan failed")
            nse = []
            errors["indian_stocks"] = "Market data unavailable"
        try:
            us = [r.to_dict() for r in f_us.result()]
        except Exception:
            logging.getLogger(__name__).exception("US scan failed")
            us = []
            errors["us_stocks"] = "Market data unavailable"

        gainers = f_gainers.result()

    return {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "elapsed_sec": round(time.time() - t0, 2),
        "crypto": crypto,
        "indian_stocks": nse,
        "indian_stocks_meta": nse_scan_meta(),
        "us_stocks": us,
        "gainers": gainers,
        "errors": errors,
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run_full_scan(), indent=2))
