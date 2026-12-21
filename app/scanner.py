"""
2026 Ross Cameron-Adapted Momentum Scanner for Crypto, Indian, and US stocks.
"""
from __future__ import annotations

import concurrent.futures
import math
import logging
from datetime import datetime, timezone
import time
from dataclasses import dataclass, asdict
from threading import Lock
from typing import List, Optional, Dict, Any

import requests
import yfinance as yf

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


def scan_indian_stocks(limit: int = 5) -> List[ScanResult]:
    """
    Scan NSE stocks for 2026 Ross Cameron momentum criteria:
    - Lower price: ₹20 - ₹500
    - High Relative Volume (RVOL) vs 14-day average
    - High Total Volume (>= 300k shares)
    - Positive momentum (% change)
    """
    data = _download_stock_history(NSE_UNIVERSE, "20d")

    if data is None or data.empty:
        raise ValueError("NSE market data unavailable")
    results: List[ScanResult] = []
    usable_symbols = 0
    for sym in NSE_UNIVERSE:
        try:
            df = data[sym].dropna()
            if len(df) < 15:
                continue

            usable_symbols += 1
            today = df.iloc[-1]
            prev = df.iloc[-2]
            price = float(today["Close"])
            prev_close = float(prev["Close"])
            vol = float(today["Volume"])
            high = float(today["High"])
            low = float(today["Low"])

            if not all(math.isfinite(v) for v in (price, prev_close, vol, high, low)) or price <= 0 or prev_close <= 0 or vol <= 0 or not low <= price <= high:
                continue

            # Lower-price filter (₹20 - ₹500) & min liquidity (300k shares)
            if not (20.0 <= price <= 500.0) or vol < 300_000:
                continue

            chg = ((price - prev_close) / prev_close) * 100.0
            if chg <= 0.5:
                continue

            avg_vol = float(df["Volume"].iloc[:-1].tail(14).mean())
            if not math.isfinite(avg_vol) or avg_vol <= 0:
                continue
            rvol = round(vol / avg_vol, 2)

            turnover_cr = (price * vol) / 1e7  # INR Crores
            rng = high - low
            high_hold = round(((price - low) / rng) * 100.0, 1) if rng > 0 else 50.0
            in_sweet_spot = 30.0 <= price <= 350.0

            signals = []
            if rvol >= 5.0:
                signals.append(f"🔥 {rvol}x RVOL (5x+)")
            elif rvol >= 2.0:
                signals.append(f"⚡ {rvol}x RVOL")
            if chg >= 10.0:
                signals.append(f"🚀 +{chg:.1f}% Upper Momentum")
            elif chg >= 4.0:
                signals.append(f"📈 +{chg:.1f}% Breakout")
            if high_hold >= 75.0:
                signals.append("💪 Holding Near Highs")

            risk = "⚠️ Near Circuit / Extended" if chg >= 18.0 else None
            score = _score_candidate(
                rvol=rvol,
                change_pct=chg,
                turnover_usd_or_cr=turnover_cr,
                in_price_sweet_spot=in_sweet_spot,
                high_hold_pct=high_hold,
                low_supply_bonus=False,
            )

            results.append(
                ScanResult(
                    symbol=sym.replace(".NS", ""),
                    market="NSE",
                    price=round(price, 2),
                    currency="₹",
                    change_pct=round(chg, 2),
                    rvol=rvol,
                    total_volume=round(vol, 0),
                    turnover=round(turnover_cr, 2),  # ₹ Cr
                    day_high=round(high, 2),
                    day_low=round(low, 2),
                    high_hold_pct=high_hold,
                    float_or_mcap=f"₹{turnover_cr:.1f} Cr Turnover",
                    score=score,
                    signals=signals or ["Momentum Watch"],
                    risk_flag=risk,
                )
            )
        except Exception:
            logging.getLogger(__name__).debug("NSE candidate skipped: %s", sym, exc_info=True)
            continue

    if usable_symbols == 0:
        raise ValueError("NSE market data has no usable symbols")
    results.sort(key=lambda r: r.score, reverse=True)
    return results[:limit]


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
        f_nse = ex.submit(scan_indian_stocks, 5)
        f_us = ex.submit(scan_us_stocks, 5)
        errors = {}
        try:
            crypto = [r.to_dict() for r in f_crypto.result()]
        except Exception:
            logging.getLogger(__name__).exception("Crypto scan failed")
            crypto = []
            errors["crypto"] = "Market data unavailable"
        try:
            nse = [r.to_dict() for r in f_nse.result()]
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
        "us_stocks": us,
        "gainers": gainers,
        "errors": errors,
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run_full_scan(), indent=2))
