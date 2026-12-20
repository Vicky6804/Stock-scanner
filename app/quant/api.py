"""Read-only research APIs. Product/quality provenance accompanies every result."""
from decimal import Decimal, InvalidOperation
from threading import Lock
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.quant.market_data import (BinancePublic, CandleQuery, CandleStore, Product,
                                   ProviderError, ResearchData, utc_ms)

quant_router = APIRouter(prefix='/api/quant', tags=['Quantitative research'])
_service = None
_service_lock = Lock()
_instrument_cache = {}


def service():
    global _service
    with _service_lock:
        if _service is None:
            _service = ResearchData()
        return _service


def positive(value, zero=False):
    try:
        result = Decimal(str(value))
        if result.is_finite() and (result >= 0 if zero else result > 0):
            return result
    except (InvalidOperation, ValueError, TypeError):
        pass
    return None


@quant_router.get('/candles')
def candles(query: Annotated[CandleQuery, Query()]):
    try:
        return service().history(query)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except ProviderError as exc:
        raise HTTPException(503, dict(status='unavailable', message=str(exc), retry_after=exc.retry_after)) from None


@quant_router.get('/features')
def feature_dataset(query: Annotated[CandleQuery, Query()]):
    from app.quant.features import features
    from app.quant.market_data import Candle
    if not query.closed_only:
        raise HTTPException(422, 'Research features require closed_only=true')
    dataset = candles(query)
    try:
        result = features([Candle.model_validate(bar) for bar in dataset['bars']], query.interval)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return dict(dataset, features=result, feature_methodology={
        'ema': 'SMA seeded; alpha=2/(n+1); null before warm-up',
        'rsi': 'Wilder RSI14; flat=50; 14 changes required',
        'atr': 'Wilder ATR14; normalized=100*ATR/close',
        'vwap': 'UTC candle typical-price session approximation; bar_trade_vwap separately uses actual quote/base',
        'realized_volatility': 'Sample log-return standard deviation over 20 returns, annualized sqrt(365 days / native interval), percent',
        'bollinger': '20 closes, sample standard deviation, 2 sigma',
        'gaps': 'Each discontinuity resets all indicator warm-ups; no compressed-time rolling windows',
        'taker_delta': 'Reported Binance taker-buy minus implied taker-sell base volume; exchange-specific'})


@quant_router.get('/instruments')
def instruments(product: Product = 'spot'):
    if product == 'nse':
        from app.quant.nse_data import nse_instruments
        return nse_instruments()
    cached = _instrument_cache.get(product)
    if cached and monotonic() < cached[0]:
        return dict(cached[1], cache_used=True)
    provider = BinancePublic(product)
    try:
        raw = provider.get('/exchangeInfo')
    except ProviderError as exc:
        raise HTTPException(503, str(exc)) from None
    if not isinstance(raw, dict) or not isinstance(raw.get('symbols'), list):
        raise HTTPException(503, 'Invalid exchange instrument catalog')
    observed, rows = utc_ms(), []
    for item in raw['symbols']:
        if product == 'perpetual' and item.get('contractType') != 'PERPETUAL':
            continue
        rows.append(dict(symbol=item['symbol'], product=product, status=item.get('status'),
                         base_asset=item.get('baseAsset'), quote_asset=item.get('quoteAsset'),
                         margin_asset=item.get('marginAsset'), listing_time=item.get('onboardDate'),
                         filters=item.get('filters', []), observed_at=observed,
                         trading_allowed=item.get('status') == 'TRADING' and (product != 'spot' or item.get('isSpotTradingAllowed') is True),
                         account_fees=None, fee_status='Account-specific fees require authenticated access or explicit research assumptions'))
    service().store.observe_instruments(product, rows, observed)
    result = dict(venue='binance', product=product, source=provider.root, observed_at=observed,
                  instruments=rows, cache_used=False, historical_universe_available=False,
                  methodology='Current exchange metadata. Observations are persisted, but pre-collection listing/delisting history is not reconstructed.')
    _instrument_cache[product] = (monotonic() + 600, result)
    return result


def depth_metrics(raw, requested_notional):
    levels = {}
    for side in ('bids', 'asks'):
        parsed = []
        for level in raw.get(side, []):
            if not isinstance(level, list) or len(level) < 2:
                raise ValueError('Invalid depth level')
            price, quantity = positive(level[0]), positive(level[1], zero=True)
            if price is None or quantity is None:
                raise ValueError('Invalid depth price or quantity')
            if quantity:
                parsed.append((price, quantity))
        levels[side] = sorted(parsed, reverse=side == 'bids')
    bid = levels['bids'][0][0] if levels['bids'] else None
    ask = levels['asks'][0][0] if levels['asks'] else None
    if bid is None or ask is None or bid > ask:
        raise ValueError('Order book is missing or crossed')
    mid = (bid + ask) / 2
    totals = {side: sum(p * q for p, q in levels[side]) for side in levels}
    total = totals['bids'] + totals['asks']
    costs = {}
    for action, side in [('buy', 'asks'), ('sell', 'bids')]:
        remaining, quantity = requested_notional, Decimal(0)
        for price, available in levels[side]:
            notional = min(remaining, price * available)
            quantity += notional / price
            remaining -= notional
            if remaining == 0:
                break
        average = requested_notional / quantity if remaining == 0 and quantity else None
        costs[action] = dict(covered=remaining == 0, unfilled_quote=str(remaining),
                             estimated_average_price=str(average) if average else None,
                             adverse_bps=str((average / mid - 1) * 10000 * (1 if action == 'buy' else -1)) if average else None)
    return dict(best_bid=str(bid), best_ask=str(ask), midpoint=str(mid),
                spread_bps=str((ask - bid) / mid * 10000),
                bid_depth_quote=str(totals['bids']), ask_depth_quote=str(totals['asks']),
                imbalance=str((totals['bids'] - totals['asks']) / total) if total else None,
                levels={s: [[str(p), str(q)] for p, q in value] for s, value in levels.items()},
                execution_estimate=costs, requested_quote_notional=str(requested_notional),
                methodology='Snapshot level walk relative to midpoint; excludes fees, hidden orders, queue changes and latency. Insufficient returned depth is not assumed filled.')


@quant_router.get('/market')
def market(product: Product = 'spot', symbol: str = Query('BTCUSDT', pattern=r'^[A-Z0-9]{2,30}$'),
           notional: str = Query('1000', max_length=40)):
    if product == 'nse':
        raise HTTPException(422, 'Order book, spread and depth data are not available for NSE stocks from the current free source (Yahoo Finance).')
    requested = positive(notional)
    if requested is None or requested > Decimal('1000000000'):
        raise HTTPException(422, 'Quote notional must be positive and at most 1 billion')
    provider = BinancePublic(product)
    result = dict(product=product, symbol=symbol, source=provider.root, fetched_at=utc_ms(), book=None,
                  derivatives=None, limitations=['Venue-specific snapshot, not a complete global order book or guaranteed executable price.'])
    errors = {}
    try:
        raw = provider.get('/depth', symbol=symbol, limit=20)
        result['book'] = dict(depth_metrics(raw, requested), update_id=raw.get('lastUpdateId'),
                              exchange_time=raw.get('E'), received_at=utc_ms())
    except (ProviderError, ValueError, AttributeError) as exc:
        errors['book'] = str(exc)
    if product == 'perpetual':
        derivative = dict(mark_price=None, index_price=None, last_funding_rate=None, next_funding_time=None,
                          mark_exchange_time=None, open_interest=None, open_interest_time=None,
                          liquidation_history=None, account_fees=None)
        try:
            mark = provider.get('/premiumIndex', symbol=symbol)
            for target, source in [('mark_price', 'markPrice'), ('index_price', 'indexPrice'), ('last_funding_rate', 'lastFundingRate')]:
                value = Decimal(str(mark[source]))
                if not value.is_finite() or target != 'last_funding_rate' and value <= 0:
                    raise ValueError('Invalid mark/funding observation')
                derivative[target] = str(value)
            derivative.update(next_funding_time=mark.get('nextFundingTime'), mark_exchange_time=mark.get('time'))
        except (ProviderError, KeyError, ValueError, InvalidOperation) as exc:
            errors['mark_funding'] = str(exc)
        try:
            oi = provider.get('/openInterest', symbol=symbol)
            value = positive(oi.get('openInterest'), zero=True)
            if value is None:
                raise ValueError('Invalid open interest observation')
            derivative.update(open_interest=str(value), open_interest_time=oi.get('time'))
        except (ProviderError, ValueError) as exc:
            errors['open_interest'] = str(exc)
        result['derivatives'] = derivative
        result['limitations'].append('Latest funding rate is not funding payment history; margin tiers and account fees are unavailable. Historical liquidation data is not fabricated.')
    available = result['book'] is not None or result['derivatives'] is not None and any(
        result['derivatives'].get(key) is not None for key in ('mark_price','index_price','open_interest'))
    result.update(status='partial' if errors and available else 'unavailable' if errors else 'ok', errors=errors)
    return result


@quant_router.get('/monitoring')
def monitoring():
    with BinancePublic._lock:
        connections = dict(BinancePublic._observations)
        cooldowns = {root: max(0, int(until - monotonic())) for root, until in BinancePublic._cooldowns.items()}
        stats = {product: dict(values) for product, values in BinancePublic._stats.items()}
    return dict(checked_at=utc_ms(), providers=connections, cooldown_seconds=cooldowns, provider_stats=stats,
                storage=service().store.coverage(), live_execution_enabled=False,
                historical_universe_status='Observation history only; survivorship-free backtests not yet enabled',
                methodology='Connection status describes the last actual REST observation, not a continuous availability guarantee.')
