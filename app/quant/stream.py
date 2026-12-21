"""Read-only Binance candle streams with explicit REST reconciliation on reconnect."""
import asyncio
import json
from threading import BoundedSemaphore

from fastapi import Query, WebSocket, WebSocketDisconnect
import websockets

from app.quant.api import quant_router, service
from app.quant.market_data import Candle, CandleQuery, INTERVAL_MS, Interval, Product, ProviderError, SECOND_INTERVALS, utc_ms

STREAM_ROOTS = {'spot': 'wss://stream.binance.com:9443/ws/', 'perpetual': 'wss://fstream.binance.com/ws/'}
_capacity = BoundedSemaphore(12)


def stream_candle(payload, symbol, interval):
    if not isinstance(payload, dict) or payload.get('e') != 'kline' or payload.get('s') != symbol:
        raise ValueError('Unexpected stream event or instrument')
    k = payload.get('k', {})
    if k.get('i') != interval or k.get('s') != symbol or not isinstance(k.get('x'), bool):
        raise ValueError('Unexpected stream interval or completion flag')
    event_time = payload.get('E')
    if not isinstance(event_time, int) or event_time <= 0 or not isinstance(k.get('t'), int) or k['t'] > event_time:
        raise ValueError('Invalid exchange event time')
    raw = [k.get('t'), k.get('o'), k.get('h'), k.get('l'), k.get('c'), k.get('v'),
           k.get('T'), k.get('q'), k.get('n'), k.get('V'), k.get('Q')]
    candle = Candle.from_kline(raw, event_time, interval)
    if k['x'] and not candle.closed:
        raise ValueError('Exchange marked a future candle complete')
    return candle.model_copy(update={'closed': k['x']}), event_time


@quant_router.websocket('/stream')
async def stream(websocket: WebSocket, product: Product = 'spot',
                 symbol: str = Query('BTCUSDT', pattern=r'^[A-Z0-9]{2,30}$'), interval: Interval = '1m'):
    await websocket.accept()
    if interval in SECOND_INTERVALS or product == 'nse':
        await websocket.send_json(dict(type='status', status='unavailable', message='Live stream supports Binance minute-or-longer candles only'))
        await websocket.close(code=1003)
        return
    if not _capacity.acquire(blocking=False):
        await websocket.send_json(dict(type='status', status='unavailable', message='Research stream capacity reached'))
        await websocket.close(code=1013)
        return
    disconnected = asyncio.create_task(websocket.receive())
    sequence, retry, last_open, last_event = 0, 1, None, None
    async def emit(kind, **values):
        nonlocal sequence
        sequence += 1
        await websocket.send_json(dict(type=kind, sequence=sequence, product=product, symbol=symbol,
                                       interval=interval, received_at=utc_ms(), **values))
    try:
        while True:
            if disconnected.done():
                event = disconnected.result()
                if event['type'] == 'websocket.disconnect':
                    break
                disconnected = asyncio.create_task(websocket.receive())
            try:
                await emit('status', status='reconciling', message='REST history must reconcile before this stream is considered current')
                query = CandleQuery(product=product, symbol=symbol, interval=interval, limit=3,
                                    start=last_open, refresh=True)
                dataset = await asyncio.to_thread(service().history, query)
                if dataset['status'] != 'ok':
                    await emit('quality', status='gap', quality=dataset['quality'])
                    raise ProviderError('REST reconciliation contains missing or invalid candles')
                if dataset['bars']:
                    last_open = dataset['bars'][-1]['open_time']
                await emit('reconciled', status='ready', dataset_hash=dataset['dataset_hash'], bars=dataset['bars'])
                root = STREAM_ROOTS[product] + symbol.lower() + '@kline_' + interval
                async with websockets.connect(root, open_timeout=8, ping_interval=20, ping_timeout=20,
                                              close_timeout=3, max_size=1000000) as upstream:
                    retry = 1
                    await emit('status', status='connected', source=STREAM_ROOTS[product], message='Public market stream; no order execution')
                    while True:
                        receiver = asyncio.create_task(upstream.recv())
                        done, _ = await asyncio.wait([receiver, disconnected], timeout=25, return_when=asyncio.FIRST_COMPLETED)
                        if disconnected in done:
                            receiver.cancel()
                            await asyncio.gather(receiver, return_exceptions=True)
                            event = disconnected.result()
                            if event['type'] == 'websocket.disconnect':
                                return
                            disconnected = asyncio.create_task(websocket.receive())
                            continue
                        if not done:
                            receiver.cancel()
                            await asyncio.gather(receiver, return_exceptions=True)
                            raise ProviderError('No exchange event within 25 seconds; reconnecting')
                        payload = json.loads(receiver.result())
                        candle, event_time = stream_candle(payload, symbol, interval)
                        if last_event is not None and event_time <= last_event:
                            await emit('quality', status='out_of_order', message='Duplicate or older event withheld', exchange_time=event_time)
                            continue
                        if last_open is not None and candle.open_time > last_open + INTERVAL_MS[interval]:
                            raise ProviderError('Stream candle gap detected; REST reconciliation required')
                        if last_open is not None and candle.open_time < last_open:
                            await emit('quality', status='out_of_order', message='Older candle withheld')
                            continue
                        last_event = event_time
                        if candle.closed:
                            await asyncio.to_thread(service().store.write, product, symbol, interval, [candle], utc_ms())
                            last_open = candle.open_time
                        await emit('candle', exchange_time=event_time, candle=candle.model_dump(mode='json'))
            except (WebSocketDisconnect, asyncio.CancelledError):
                raise
            except Exception as exc:
                await emit('status', status='reconnecting', retry_seconds=retry,
                           message=str(exc)[:240], continuous_observation=False)
                done, _ = await asyncio.wait([disconnected], timeout=retry)
                if done and disconnected.result()['type'] == 'websocket.disconnect':
                    return
                retry = min(30, retry * 2)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        disconnected.cancel()
        await asyncio.gather(disconnected, return_exceptions=True)
        _capacity.release()
