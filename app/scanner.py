"""
2026 Ross Cameron-Adapted Momentum Scanner for Crypto (Binance) & Indian Stocks (NSE).
"""
from __future__ import annotations

import concurrent.futures
import time
from dataclasses import dataclass, asdict
from typing import List, Optional, Dict, Any

import requests
import yfinance as yf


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

STABLECOINS = {
    "USDCUSDT", "FDUSDUSDT", "TUSDUSDT", "BUSDUSDT", "USDPUSDT",
    "DAIUSDT", "EURUSDT", "USDEUSDT", "USD1USDT", "XUSDUSDT",
}


@dataclass
class ScanResult:
    symbol: str
    market: str  # "CRYPTO" or "NSE"
    price: float
    currency: str
    change_pct: float
    rvol: float
    total_volume: float  # Quote volume in USD (Crypto) or Shares (NSE)
    turnover: float      # USD (Crypto) or INR Crores (NSE)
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
        if 0.05 <= price <= 20.0 and qvol >= 5_000_000 and chg >= 3.0:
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
            if len(klines) < 3:
                return None
            # Exclude today's incomplete candle (last element)
            hist_qvols = [float(k[7]) for k in klines[:-1]]
            avg_qvol = sum(hist_qvols) / len(hist_qvols) if hist_qvols else qvol
            rvol = round(qvol / avg_qvol, 2) if avg_qvol > 0 else 1.0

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
            return None

    results: List[ScanResult] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        for res in ex.map(fetch_rvol, top_candidates):
            if res is not None:
                results.append(res)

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
    data = yf.download(
        tickers=NSE_UNIVERSE,
        period="20d",
        interval="1d",
        group_by="ticker",
        threads=True,
        progress=False,
    )

    results: List[ScanResult] = []
    for sym in NSE_UNIVERSE:
        try:
            df = data[sym].dropna()
            if len(df) < 5:
                continue

            today = df.iloc[-1]
            prev = df.iloc[-2]
            price = float(today["Close"])
            prev_close = float(prev["Close"])
            vol = float(today["Volume"])
            high = float(today["High"])
            low = float(today["Low"])

            if price <= 0 or prev_close <= 0 or vol <= 0:
                continue

            # Lower-price filter (₹20 - ₹500) & min liquidity (300k shares)
            if not (20.0 <= price <= 500.0) or vol < 300_000:
                continue

            chg = ((price - prev_close) / prev_close) * 100.0
            if chg <= 0.5:
                continue

            avg_vol = float(df["Volume"].iloc[:-1].tail(14).mean())
            rvol = round(vol / avg_vol, 2) if avg_vol > 0 else 1.0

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
            continue

    results.sort(key=lambda r: r.score, reverse=True)
    return results[:limit]


def run_full_scan() -> Dict[str, Any]:
    t0 = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        f_crypto = ex.submit(scan_crypto, 5)
        f_nse = ex.submit(scan_indian_stocks, 5)
        crypto = [r.to_dict() for r in f_crypto.result()]
        nse = [r.to_dict() for r in f_nse.result()]

    return {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "elapsed_sec": round(time.time() - t0, 2),
        "crypto": crypto,
        "indian_stocks": nse,
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run_full_scan(), indent=2))
