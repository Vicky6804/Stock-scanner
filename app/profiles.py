"""Evidence-based candidate profiles. Missing evidence never passes strict mode."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import math
import yfinance as yf


def assess(row):
    row = dict(row)
    row.update(news=[], float_shares=None, low_float=None, intraday_verified=False,
               evidence_errors=[])
    if row['market'] == 'CRYPTO':
        row['evidence_errors'].append('Intraday candles, spread and crypto news not verified')
        return row
    symbol = row['symbol'] + ('.NS' if row['market'] == 'NSE' else '')
    ticker = yf.Ticker(symbol)
    try:
        info = ticker.get_info()
        value = info.get('floatShares')
        if isinstance(value, (int, float)) and math.isfinite(value) and value > 0:
            row['float_shares'] = int(value)
            row['low_float'] = value < 20_000_000
    except Exception:
        row['evidence_errors'].append('Float unavailable')
    try:
        now = datetime.now(timezone.utc)
        for item in ticker.get_news(count=5):
            content = item.get('content', {})
            published = content.get('pubDate')
            if not published:
                continue
            age = (now - datetime.fromisoformat(published.replace('Z', '+00:00'))).total_seconds()
            if 0 <= age <= 86400:
                row['news'].append({'title': content.get('title'), 'published_at': published,
                                    'url': (content.get('canonicalUrl') or {}).get('url')})
    except Exception:
        row['evidence_errors'].append('News unavailable')
    try:
        bars = ticker.history(period='1d', interval='5m', prepost=False, timeout=10)
        if bars.empty or bars.index.tz is None:
            raise ValueError('No timestamped bars')
        age = (datetime.now(timezone.utc) - bars.index[-1].to_pydatetime()).total_seconds()
        volume = bars['Volume'].sum()
        vwap = float((((bars.High + bars.Low + bars.Close) / 3) * bars.Volume).sum() / volume) if volume > 0 else float('nan')
        close = float(bars.Close.iloc[-1])
        row.update(intraday_age_seconds=round(age), vwap=round(vwap, 4) if math.isfinite(vwap) else None)
        row['intraday_verified'] = bool(len(bars) >= 3 and 0 <= age <= 900 and math.isfinite(vwap) and close >= vwap)
    except Exception:
        row['evidence_errors'].append('Intraday data unavailable')
    return row


def build_versions(result):
    versions = {'custom': {}, 'intraday': {}}
    for market in ('crypto', 'indian_stocks', 'us_stocks'):
        # Bound enrichment to the five strongest candidates per market.
        with ThreadPoolExecutor(max_workers=3) as pool:
            rows = list(pool.map(assess, result[market][:5]))
        custom = [r for r in rows if r['rvol'] >= 1.5 and r['change_pct'] > 0]
        strict = [r for r in rows if r['intraday_verified'] and r['rvol'] >= 2
                  and 2 <= r['change_pct'] <= 20 and r['high_hold_pct'] >= 75
                  and r['news'] and r['low_float'] is True]
        versions['custom'][market] = custom
        versions['intraday'][market] = strict
    return versions
