"""Bounded current-universe research scans with three-valued logical filters."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from decimal import Decimal
import hashlib
import json
import logging
import math
from statistics import mean
from threading import BoundedSemaphore, Lock
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.quant.api import instruments, market, positive, quant_router, service
from app.quant.features import features
from app.quant.market_data import (BinancePublic, Candle, CandleQuery, INTERVAL_MS, Interval,
                                   Product, bucket_start, encoded, utc_ms)

METRICS = ('price', 'closed_price', 'spread_bps', 'quote_volume_24h', 'return_5m', 'return_15m', 'return_1h',
           'return_4h', 'return_24h', 'return_7d', 'return_30d', 'relative_strength_1h',
           'relative_strength_4h', 'relative_strength_24h', 'rsi', 'roc_10_pct', 'macd_histogram',
           'adx', 'plus_di', 'minus_di', 'ema_20', 'ema_50', 'ema_200', 'ema_alignment',
           'ema_50_slope_5_pct', 'volume_ratio', 'atr', 'normalized_atr', 'realized_volatility_20_pct',
           'distance_vwap_pct', 'distance_high_20_pct', 'distance_low_20_pct',
           'bid_depth_quote', 'ask_depth_quote', 'funding_rate', 'open_interest', 'new_high_20', 'new_low_20',
           'volatility_percentile', 'open_interest_change_24h_pct', 'momentum_score', 'trend_score', 'liquidity_score',
           'volatility_score', 'opportunity_trend_continuation', 'opportunity_mean_reversion')
# Cross-sectional percentile ranks (0-100) within one scan; each component must be available. Direction: +1 higher ranks higher.
SCORES = dict(
    momentum_score=[('return_1h',1),('return_4h',1),('return_24h',1)],
    trend_score=[('adx',1),('ema_alignment',1),('ema_50_slope_5_pct',1)],
    liquidity_score=[('quote_volume_24h',1),('min_depth_quote',1),('spread_bps',-1)],
    volatility_score=[('normalized_atr',1),('realized_volatility_20_pct',1)])
OPPORTUNITIES = dict(
    opportunity_trend_continuation=[('momentum_score',1),('trend_score',1),('liquidity_score',1)],
    opportunity_mean_reversion=[('rsi',-1),('distance_vwap_pct',-1),('liquidity_score',1)])


def percentile_ranks(values):
    """Mid-rank percentile (0-100) of each available value among the available values; None below two values."""
    present={k:v for k,v in values.items() if v is not None}
    n=len(present)
    if n<2:return {k:None for k in values}
    ordered=sorted(present.values())
    out={}
    for k,v in values.items():
        if v is None:out[k]=None;continue
        below=sum(x<v for x in ordered);equal=sum(x==v for x in ordered)
        out[k]=100*(below+(equal-1)/2)/(n-1)
    return out


def add_scores(rows,frame):
    """Attach cross-sectional scores for one timeframe to rows (dicts with metrics[frame])."""
    def composite(spec,source):
        ranks={}
        for field,sign in spec:
            ranks[field]=percentile_ranks({i:(None if source(i,field) is None else sign*source(i,field)) for i in range(len(rows))})
        return {i:(None if any(ranks[f][i] is None for f,_ in spec) else sum(ranks[f][i] for f,_ in spec)/len(spec)) for i in range(len(rows))}
    def metric(i,field):
        m=rows[i]['metrics'].get(frame,{})
        if field=='min_depth_quote':
            b,a=m.get('bid_depth_quote'),m.get('ask_depth_quote');return None if b is None or a is None else min(b,a)
        return m.get(field)
    for name,spec in [*SCORES.items(),*OPPORTUNITIES.items()]:
        values=composite(spec,metric)
        for i,row in enumerate(rows):
            if frame in row['metrics']:row['metrics'][frame][name]=values[i]


class Condition(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    kind: Literal['condition'] = 'condition'
    timeframe: Interval = '1h'
    field: str
    operator: Literal['gt', 'gte', 'lt', 'lte', 'eq', 'between', 'exists'] = 'gt'
    value: float | list[float] | None = None

    @model_validator(mode='after')
    def validate_condition(self):
        if self.field not in METRICS:
            raise ValueError('Unknown scanner metric')
        if self.operator == 'between':
            if not isinstance(self.value, list) or len(self.value) != 2 or self.value[0] > self.value[1]:
                raise ValueError('Between requires [lower, upper] bounds')
        elif self.operator != 'exists' and not isinstance(self.value, (int, float)):
            raise ValueError('This comparison requires a finite numeric value')
        return self


class FilterGroup(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['all', 'any', 'not'] = 'all'
    children: list[Condition | FilterGroup] = Field(min_length=1, max_length=20)

    @model_validator(mode='after')
    def unary_not(self):
        if self.kind == 'not' and len(self.children) != 1:
            raise ValueError('NOT requires exactly one child')
        return self


def default_filter():
    return FilterGroup(children=[Condition(field='return_1h', value=0), Condition(field='return_4h', value=0)])


class ScanRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    product: Product = 'spot'
    symbols: list[str] | None = Field(default=None, min_length=1, max_length=20)
    universe_size: int = Field(default=12, ge=1, le=20)
    timeframes: list[Interval] = Field(default_factory=lambda: ['1h'], min_length=1, max_length=3)
    columns: list[str] = Field(default_factory=lambda: ['price','return_1h','return_4h','return_24h','volume_ratio','adx','spread_bps'], min_length=1, max_length=40)
    filters: FilterGroup = Field(default_factory=default_filter)
    min_price: Decimal = Field(default=Decimal('.01'), gt=0, le=Decimal('1e12'))
    min_quote_volume: Decimal = Field(default=Decimal('10000000'), ge=0, le=Decimal('1e15'))
    max_spread_bps: Decimal = Field(default=Decimal('20'), gt=0, le=1000)
    min_depth_quote: Decimal = Field(default=Decimal('25000'), ge=0, le=Decimal('1e15'))
    order_notional: Decimal = Field(default=Decimal('1000'), gt=0, le=Decimal('1e9'))
    max_execution_cost_bps: Decimal = Field(default=Decimal('25'), gt=0, le=1000)
    max_quote_age_seconds: int = Field(default=180, ge=5, le=900)
    benchmark: str = Field(default='BTCUSDT', pattern=r'^[A-Z0-9]{2,30}$')

    @model_validator(mode='after')
    def check_limits(self):
        import re
        if any(column not in METRICS for column in self.columns):
            raise ValueError('Unknown scanner column')
        self.columns = list(dict.fromkeys(self.columns))
        if self.symbols:
            self.symbols = list(dict.fromkeys(s.strip().upper() for s in self.symbols))
            if any(not re.fullmatch(r'[A-Z0-9]{2,30}', symbol) for symbol in self.symbols):
                raise ValueError('Invalid scan symbol')
        node_count, frames = 0, set(self.timeframes)
        def visit(node, depth=1):
            nonlocal node_count
            node_count += 1
            if depth > 8 or node_count > 100:
                raise ValueError('Scan expression exceeds depth eight or 100 nodes')
            if isinstance(node, Condition):
                frames.add(node.timeframe)
            else:
                for child in node.children:
                    visit(child, depth+1)
        visit(self.filters)
        if len(frames) > 3:
            raise ValueError('At most three feature timeframes per scan')
        self.timeframes = sorted(frames, key=INTERVAL_MS.get)
        return self


def evaluate_filter(rule, values):
    """None means unknown; a NOT of missing data must not pass a filter."""
    if isinstance(rule, Condition):
        value = values.get(rule.timeframe, {}).get(rule.field)
        if rule.operator == 'exists':
            passed = value is not None
        elif value is None:
            passed = None
        else:
            passed = {'gt': lambda: value > rule.value, 'gte': lambda: value >= rule.value,
                      'lt': lambda: value < rule.value, 'lte': lambda: value <= rule.value,
                      'eq': lambda: value == rule.value,
                      'between': lambda: rule.value[0] <= value <= rule.value[1]}[rule.operator]()
        return passed, dict(kind='condition', field=rule.field, timeframe=rule.timeframe, operator=rule.operator,
                            threshold=rule.value, observed=value, passed=passed, reason='Unavailable observation' if passed is None else None)
    children = [evaluate_filter(child, values) for child in rule.children]
    outcomes = [child[0] for child in children]
    if rule.kind == 'not':
        result = not outcomes[0] if outcomes[0] is not None else None
    elif rule.kind == 'all':
        result = False if False in outcomes else None if None in outcomes else True
    else:
        result = True if True in outcomes else None if None in outcomes else False
    return result, dict(kind=rule.kind, passed=result, children=[child[1] for child in children])


def past_return(bars, periods):
    if len(bars) <= periods:
        return None
    start, end = bars[-periods-1], bars[-1]
    if end.open_time - start.open_time != periods * (start.end_time-start.open_time):
        return None
    return float((end.close/start.close-1)*100)


def finite(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (ValueError, TypeError, OverflowError):
        return None


def collect_symbol(request, symbol, as_of, ticker, engine):
    timeframe_data, datasets, failures = {}, {}, []
    intervals = dict.fromkeys(['1m', '1h', *request.timeframes])
    for interval in intervals:
        count = 450 if interval == '1m' else 721 if interval == '1h' else 250
        end = bucket_start(as_of, interval)
        query = CandleQuery(product=request.product, symbol=symbol, interval=interval,
                            start=end-count*INTERVAL_MS[interval], end=end)
        try:
            dataset = engine.history(query)
            bars = [Candle.model_validate(bar) for bar in dataset['bars']]
            datasets[interval] = dict(hash=dataset['dataset_hash'], quality=dataset['quality'], start=query.start, end=end)
            if dataset['status'] != 'ok' or len(bars) != count or bars[-1].end_time != end:
                failures.append(f'{interval} historical data incomplete or invalid')
            timeframe_data[interval] = bars
        except Exception as exc:
            failures.append(f'{interval} unavailable: {type(exc).__name__}')
            timeframe_data[interval] = []
    minute, hourly = timeframe_data['1m'], timeframe_data['1h']
    returns = {**{f'return_{name}': past_return(minute, bars) for name, bars in [('5m',5),('15m',15),('1h',60),('4h',240)]},
               **{f'return_{name}': past_return(hourly, bars) for name, bars in [('24h',24),('7d',168),('30d',720)]}}
    price, quote_volume, quote_time = finite(ticker.get('lastPrice')), finite(ticker.get('quoteVolume')), ticker.get('closeTime')
    exact_price, exact_volume = positive(ticker.get('lastPrice')), positive(ticker.get('quoteVolume'))
    if exact_price is None or exact_price < request.min_price:
        failures.append('Price below minimum or unavailable')
    if exact_volume is None or exact_volume < request.min_quote_volume:
        failures.append('Rolling quote volume below minimum or unavailable')
    if not isinstance(quote_time, int) or not 0 <= utc_ms()-quote_time <= request.max_quote_age_seconds*1000:
        failures.append('Quote time unavailable, future-dated or stale')
    snapshot = market(request.product, symbol, str(request.order_notional))
    book = snapshot.get('book')
    if book is None:
        failures.append('Order book unavailable')
    else:
        if Decimal(book['spread_bps']) > request.max_spread_bps:
            failures.append('Spread exceeds mandatory maximum')
        if min(Decimal(book['bid_depth_quote']), Decimal(book['ask_depth_quote'])) < request.min_depth_quote:
            failures.append('Returned depth below minimum')
        for side in ('buy','sell'):
            cost = book['execution_estimate'][side]
            if not cost['covered'] or cost['adverse_bps'] is None or Decimal(cost['adverse_bps']) > request.max_execution_cost_bps:
                failures.append(f'{side} order size unsupported by depth or execution-cost limit')
    derivatives = snapshot.get('derivatives') or {}
    oi_change = None
    if request.product == 'perpetual':
        try:
            from app.quant.derivatives import FuturesData
            hour = 3600000; end = (as_of//hour)*hour
            series = FuturesData().period_series('/futures/data/openInterestHist', symbol, '1h', end-25*hour, end, 'sumOpenInterestValue')
            latest_oi = series[-1] if series else None
            base = next((r for r in series if latest_oi and r['time'] == latest_oi['time']-24*hour), None)
            if latest_oi and base and latest_oi['value'] and base['value']:
                oi_change = 100*(latest_oi['value']/base['value']-1)
        except Exception:
            logging.getLogger(__name__).debug('Open-interest change unavailable', exc_info=True)
            oi_change = None
    common = dict(price=price, quote_volume_24h=quote_volume, **returns,
                  spread_bps=finite(book.get('spread_bps')) if book else None,
                  bid_depth_quote=finite(book.get('bid_depth_quote')) if book else None,
                  ask_depth_quote=finite(book.get('ask_depth_quote')) if book else None,
                  funding_rate=finite(derivatives.get('last_funding_rate')), open_interest=finite(derivatives.get('open_interest')),
                  open_interest_change_24h_pct=oi_change)
    metrics = {}
    for interval in request.timeframes:
        bars = timeframe_data.get(interval, [])
        series = features(bars, interval) if bars else []
        latest = series[-1] if series else {}
        row = {key: latest.get(key) for key in METRICS}
        row.update(common)
        averages = [latest.get('ema_'+str(n)) for n in (20,50,200)]
        row['ema_alignment'] = 1 if all(v is not None for v in averages) and averages[0]>averages[1]>averages[2] else -1 if all(v is not None for v in averages) and averages[0]<averages[1]<averages[2] else 0 if all(v is not None for v in averages) else None
        close = float(bars[-1].close) if bars else None
        row['closed_price'] = close
        history = [r.get('realized_volatility_20_pct') for r in series[:-1] if r.get('realized_volatility_20_pct') is not None]
        current = latest.get('realized_volatility_20_pct')
        row['volatility_percentile'] = 100*sum(v <= current for v in history)/len(history) if current is not None and len(history) >= 50 else None
        vwap = latest.get('vwap')
        row['distance_vwap_pct'] = 100*(close/vwap-1) if close and vwap else None
        window = bars[-20:]
        if len(window) == 20:
            row['distance_high_20_pct'] = float((bars[-1].close/max(c.high for c in window)-1)*100)
            row['distance_low_20_pct'] = float((bars[-1].close/min(c.low for c in window)-1)*100)
        prior = bars[-21:-1]
        row['new_high_20'] = int(bars[-1].close > max(c.high for c in prior)) if len(prior) == 20 else None
        row['new_low_20'] = int(bars[-1].close < min(c.low for c in prior)) if len(prior) == 20 else None
        metrics[interval] = row
    return_series = [dict(time=right.end_time, value=math.log(float(right.close))-math.log(float(left.close)))
                     for left,right in zip(hourly,hourly[1:]) if left.end_time==right.open_time][-90:]
    return dict(symbol=symbol, product=request.product, metrics=metrics, datasets=datasets,
                return_series_1h=return_series,
                derivative_times=dict(funding_exchange_time=derivatives.get('mark_exchange_time'),open_interest_exchange_time=derivatives.get('open_interest_time')),
                mandatory_failures=failures, quote_time=quote_time, book_received_at=book.get('received_at') if book else None,
                completed_bar_end=minute[-1].end_time if minute else None, data_quality='ok' if not failures else 'excluded')


def run_scan(request: ScanRequest):
    provider = BinancePublic(request.product)
    as_of = provider.server_time()
    metadata = instruments(request.product)
    eligible = {item['symbol'] for item in metadata['instruments'] if item['trading_allowed'] and item['quote_asset']=='USDT'}
    response = provider.get('/ticker/24hr')
    if not isinstance(response, list):
        raise ValueError('Invalid ticker universe')
    tickers = {row['symbol']: row for row in response if isinstance(row,dict) and row.get('symbol') in eligible}
    if request.symbols:
        symbols = [s for s in request.symbols if s in tickers]
        unavailable = [dict(symbol=s, reasons=['Not in the observed active USDT universe']) for s in request.symbols if s not in tickers]
    else:
        ranked = sorted(tickers, key=lambda s: finite(tickers[s].get('quoteVolume')) or 0, reverse=True)
        symbols, unavailable = ranked[:request.universe_size], []
    engine = service()
    # BTC is a comparison instrument, never implicitly a selected trade.
    jobs = list(dict.fromkeys([*symbols, request.benchmark])) if request.benchmark in tickers else symbols
    def collect(symbol):
        try:
            return collect_symbol(request, symbol, as_of, tickers[symbol], engine)
        except Exception as exc:
            return dict(symbol=symbol, product=request.product, metrics={}, datasets={}, mandatory_failures=['Collection failed: '+type(exc).__name__], data_quality='excluded')
    with ThreadPoolExecutor(max_workers=4) as pool:
        observations = {row['symbol']: row for row in pool.map(collect, jobs)}
    benchmark = observations.get(request.benchmark)
    benchmark_valid = benchmark is not None and all(
        interval in benchmark['datasets']
        and benchmark['datasets'][interval]['quality'].get('missing_count') == 0
        and not benchmark['datasets'][interval]['quality'].get('rejected')
        for interval in ('1m','1h'))
    matched, excluded = [], unavailable
    for symbol in symbols:
        for frame, values in observations[symbol]['metrics'].items():
            other = benchmark.get('metrics', {}).get(frame, {}) if benchmark else {}
            for horizon in ('1h','4h','24h'):
                own, base = values.get('return_'+horizon), other.get('return_'+horizon)
                values['relative_strength_'+horizon] = own-base if own is not None and base is not None and benchmark_valid else None
    usable = [observations[s] for s in symbols if not observations[s]['mandatory_failures']]
    for frame in request.timeframes:
        add_scores(usable, frame)
    for symbol in symbols:
        row = observations[symbol]
        outcome, evidence = evaluate_filter(request.filters, row['metrics'])
        row['filter_evidence'] = evidence
        if not row['mandatory_failures'] and outcome is True:
            matched.append(row)
        else:
            row['reasons'] = row['mandatory_failures'] or ['Research filter rejected' if outcome is False else 'Research filter has unavailable observations']
            excluded.append(row)
    matched.sort(key=lambda r: -(r['metrics'][request.timeframes[0]].get('return_24h') or 0))
    return dict(status='complete', as_of=as_of, finished_at=utc_ms(), product=request.product,
                universe=dict(method='Explicit current active USDT selection' if request.symbols else 'Current active USDT instruments ranked by rolling quote volume',
                              metadata_observed_at=metadata['observed_at'], eligible_count=len(eligible), requested_symbols=request.symbols or symbols, collected_symbols=symbols,
                              historical_point_in_time=False),
                config=request.model_dump(mode='json'), config_hash=hashlib.sha256(encoded(request.model_dump(mode='json',exclude={'columns'} | ({'benchmark'} if request.benchmark == 'BTCUSDT' else set()))).encode()).hexdigest(), rows=matched, excluded=excluded,
                source=provider.root, methods=dict(returns='Completed 1m bars for 5m/15m/1h/4h; completed 1h bars for 24h/7D/30D; scan cutoff frozen before collection',
                relative_strength=f'Asset percentage return minus {request.benchmark} percentage return over the same horizon; unavailable benchmark never becomes zero',
                scores='Momentum, trend, liquidity and volatility scores are mid-rank percentiles (0-100) within this scan among instruments passing mandatory checks: momentum = mean rank of 1h/4h/24h returns; trend = ADX, EMA alignment, EMA-50 slope; liquidity = quote volume, smaller side depth, inverse spread; volatility = normalized ATR and 20-bar realized volatility (higher = more volatile, not better). Opportunity scores average component ranks (trend continuation: momentum, trend, liquidity; mean reversion: inverse RSI, inverse VWAP distance, liquidity). Relative to this sample only; unavailable inputs give no score; not probabilities.',
                volatility_percentile='Share of this symbol\'s own trailing completed-bar 20-bar realized volatility values (up to 249, minimum 50) at or below the latest value',
                open_interest_change='Perpetual only: percentage change in Binance sumOpenInterestValue between hourly statistics exactly 24 hours apart; venue-specific',
                mandatory='Active USDT metadata, complete requested data, quote age, price, quote volume, spread, returned depth and both-side notional/cost checks override filter expressions',
                logic='Three-valued AND/OR/NOT: unavailable comparisons remain unknown, including NOT of unknown',
                ranking='Descending completed-bar 24h return; not a probability of profit'),
                limitations=['Current-universe scans cannot be used as survivorship-free historical asset selection.',
                             'Current book/rolling ticker times differ from completed-bar cutoffs; each is timestamped.',
                             'Funding, open interest and depth are venue-specific. Fees are not included in book-walk estimates.'])


_executor = ThreadPoolExecutor(max_workers=2)
_slots = BoundedSemaphore(2)
_submit_lock = Lock()
_active_jobs = set()


def scan_db():
    db = service().store.connect()
    db.executescript('''CREATE TABLE IF NOT EXISTS research_scan_runs
      (id TEXT PRIMARY KEY, status TEXT, created INTEGER, updated INTEGER, config TEXT, result TEXT, error TEXT);
      CREATE TABLE IF NOT EXISTS research_scan_configs
      (id TEXT PRIMARY KEY, name TEXT, config TEXT, created INTEGER, updated INTEGER);''')
    return db


def _execute(identifier, request):
    try:
        with closing(scan_db()) as db:
            db.execute('UPDATE research_scan_runs SET status=?,updated=? WHERE id=?', ('running',utc_ms(),identifier));db.commit()
        result = run_scan(request)
        with closing(scan_db()) as db:
            db.execute('UPDATE research_scan_runs SET status=?,updated=?,result=? WHERE id=?', ('complete',utc_ms(),encoded(result),identifier));db.commit()
    except Exception as exc:
        with closing(scan_db()) as db:
            db.execute('UPDATE research_scan_runs SET status=?,updated=?,error=? WHERE id=?', ('failed',utc_ms(),str(exc)[:500],identifier));db.commit()
    finally:
        with _submit_lock:
            _active_jobs.discard(identifier)
        _slots.release()


@quant_router.post('/scanner/runs', status_code=202)
def start_scan(request: ScanRequest):
    with _submit_lock:
        if not _slots.acquire(blocking=False):
            raise HTTPException(429, 'Two scans already queued/running. Wait for their result before submitting another.')
        identifier, now = uuid4().hex, utc_ms()
        try:
            with closing(scan_db()) as db:
                db.execute('INSERT INTO research_scan_runs VALUES(?,?,?,?,?,?,?)', (identifier,'queued',now,now,request.model_dump_json(),None,None));db.commit()
            _active_jobs.add(identifier)
            _executor.submit(_execute, identifier, request)
        except Exception:
            _active_jobs.discard(identifier)
            _slots.release()
            raise
    return dict(id=identifier,status='queued',created=now)


@quant_router.get('/scanner/runs/{identifier}')
def scan_result(identifier: str):
    with closing(scan_db()) as db:
        row = db.execute('SELECT id,status,created,updated,config,result,error FROM research_scan_runs WHERE id=?',(identifier,)).fetchone()
    if not row:
        raise HTTPException(404, 'Research scan not found')
    with _submit_lock:
        interrupted = row[1] in ('queued','running') and identifier not in _active_jobs
    if interrupted:
        with closing(scan_db()) as db:
            db.execute('UPDATE research_scan_runs SET status=?,updated=?,error=? WHERE id=?', ('interrupted',utc_ms(),'Server restarted before this scan completed; submit a new run',identifier));db.commit()
        row = (row[0],'interrupted',row[2],utc_ms(),row[4],row[5],'Server restarted before this scan completed; submit a new run')
    return dict(id=row[0],status=row[1],created=row[2],updated=row[3],config=json.loads(row[4]),result=json.loads(row[5]) if row[5] else None,error=row[6])


class SavedScan(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1,max_length=80)
    config: ScanRequest


@quant_router.post('/scanner/configs')
def save_scan_config(request: SavedScan):
    identifier, now = uuid4().hex, utc_ms()
    with closing(scan_db()) as db:
        db.execute('INSERT INTO research_scan_configs VALUES(?,?,?,?,?)',(identifier,request.name,request.config.model_dump_json(),now,now));db.commit()
    return dict(id=identifier,name=request.name,created=now,config=request.config.model_dump(mode='json'))


@quant_router.get('/scanner/configs')
def saved_scan_configs():
    with closing(scan_db()) as db:
        rows = db.execute('SELECT id,name,config,created FROM research_scan_configs ORDER BY created DESC LIMIT 100').fetchall()
    return dict(configurations=[dict(id=r[0],name=r[1],config=json.loads(r[2]),created=r[3]) for r in rows])


@quant_router.get('/scanner/schema')
def scanner_schema():
    return dict(metrics=list(METRICS), timeframes=list(INTERVAL_MS), defaults=ScanRequest().model_dump(mode='json'),
                mandatory_gates=['instrument eligibility','history quality','quote age','price','quote volume','spread','depth','notional execution cost'],
                unavailable_logic='Unknown values propagate through NOT and never become automatic matches')
