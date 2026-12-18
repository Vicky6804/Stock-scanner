import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from app.quant.stream import stream

START = 1704067200000
STEP = 60000


class Socket:
    def __init__(self, stop_on):
        self.queue = asyncio.Queue()
        self.messages = []
        self.stop_on = stop_on

    async def accept(self):
        pass

    async def receive(self):
        return await self.queue.get()

    async def send_json(self, message):
        self.messages.append(message)
        if self.stop_on(message):
            await self.queue.put({'type': 'websocket.disconnect'})


class Upstream:
    def __init__(self, value):
        self.value = value

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def recv(self):
        import json
        if isinstance(self.value, Exception):
            raise self.value
        await asyncio.sleep(0)
        return json.dumps(self.value)


class StreamTests(unittest.IsolatedAsyncioTestCase):
    def event(self, gap=False):
        opened = START + STEP * (3 if gap else 1)
        return dict(e='kline', E=opened+STEP, s='BTCUSDT', k=dict(t=opened,T=opened+STEP-1,
                    s='BTCUSDT',i='1m',o='100',h='101',l='99',c='100',v='10',q='1000',n=10,V='6',Q='600',x=True))

    async def run_case(self, value, stop_on):
        fake = SimpleNamespace(history=Mock(return_value=dict(status='ok',bars=[dict(open_time=START)],dataset_hash='test-evidence',quality={})), store=SimpleNamespace(write=Mock()))
        socket = Socket(stop_on)
        with patch('app.quant.stream.service', return_value=fake), patch('app.quant.stream.websockets.connect', return_value=Upstream(value)):
            await asyncio.wait_for(stream(socket, 'spot', 'BTCUSDT', '1m'), timeout=5)
        return socket, fake

    async def test_reconciliation_precedes_stream_and_completed_write(self):
        socket, fake = await self.run_case(self.event(), lambda m: m['type'] == 'candle')
        types = [message['type'] for message in socket.messages]
        self.assertLess(types.index('reconciled'), types.index('candle'))
        self.assertEqual([m['sequence'] for m in socket.messages], list(range(1, len(socket.messages)+1)))
        fake.store.write.assert_called_once()
        self.assertEqual(fake.store.write.call_args.args[0], 'spot')

    async def test_disconnect_marks_recovery_not_fabricated_continuity(self):
        socket, fake = await self.run_case(ConnectionError('stream interrupted'), lambda m: m.get('status') == 'reconnecting')
        self.assertEqual(socket.messages[-1]['status'], 'reconnecting')
        self.assertFalse(socket.messages[-1]['continuous_observation'])
        fake.store.write.assert_not_called()

    async def test_gap_requires_reconciliation_and_blocks_candle(self):
        socket, fake = await self.run_case(self.event(gap=True), lambda m: m.get('status') == 'reconnecting')
        self.assertFalse(any(m['type'] == 'candle' for m in socket.messages))
        self.assertIn('gap', socket.messages[-1]['message'])
        fake.store.write.assert_not_called()


if __name__ == '__main__':
    unittest.main()
