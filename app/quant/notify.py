"""Outbound alerts: Telegram and/or a generic JSON webhook, configured only through server environment.

Configuration (never sent to the browser):
  STRATEGY_LAB_TELEGRAM_BOT_TOKEN + STRATEGY_LAB_TELEGRAM_CHAT_ID   Telegram Bot API sendMessage
  STRATEGY_LAB_WEBHOOK_URL                                        POST {"title","message","severity","key","time"}

Each alert has a stable key; the same key is not re-sent within its cooldown. Every attempt (sent,
failed, suppressed, or no channel) is appended to an immutable log. Sending happens on a daemon thread
so trading ticks and API requests never wait on a notification provider.
"""
import asyncio
from contextlib import closing
import json
import logging
import os
import threading

import requests
from fastapi import HTTPException

from app.quant.api import quant_router
from app.quant.market_data import utc_ms

log=logging.getLogger(__name__)
DEFAULT_COOLDOWN_MS=30*60000
SEVERITIES=('info','warning','critical')


def notify_db():
    from app.quant.backtest_api import results_db
    db=results_db()
    db.executescript('''CREATE TABLE IF NOT EXISTS notification_log(sequence INTEGER PRIMARY KEY AUTOINCREMENT,created INTEGER NOT NULL,
          key TEXT NOT NULL,severity TEXT NOT NULL,title TEXT NOT NULL,message TEXT NOT NULL,outcome TEXT NOT NULL,detail TEXT);
        CREATE INDEX IF NOT EXISTS notification_key ON notification_log(key,created);
        CREATE TRIGGER IF NOT EXISTS immutable_notification_update BEFORE UPDATE ON notification_log BEGIN SELECT RAISE(ABORT,'Notification log is append-only'); END;''')
    return db


def channels(env=None):
    env=os.environ if env is None else env
    out={}
    if env.get('STRATEGY_LAB_TELEGRAM_BOT_TOKEN') and env.get('STRATEGY_LAB_TELEGRAM_CHAT_ID'):
        out['telegram']=dict(token=env['STRATEGY_LAB_TELEGRAM_BOT_TOKEN'],chat=env['STRATEGY_LAB_TELEGRAM_CHAT_ID'])
    if env.get('STRATEGY_LAB_WEBHOOK_URL'):out['webhook']=dict(url=env['STRATEGY_LAB_WEBHOOK_URL'])
    return out


def deliver(configured,payload,post=requests.post):
    """Send to every configured channel; returns {channel: 'sent' | error text}."""
    results={}
    for name,cfg in configured.items():
        try:
            if name=='telegram':
                text=f"[{payload['severity'].upper()}] {payload['title']}\n{payload['message']}"
                r=post(f"https://api.telegram.org/bot{cfg['token']}/sendMessage",json=dict(chat_id=cfg['chat'],text=text[:4000]),timeout=8)
            else:r=post(cfg['url'],json=payload,timeout=8)
            results[name]='sent' if 200<=r.status_code<300 else f'HTTP {r.status_code}'
        except Exception as error:results[name]=type(error).__name__
    return results


def record(db,now,key,severity,title,message,outcome,detail=None):
    db.execute('INSERT INTO notification_log(created,key,severity,title,message,outcome,detail) VALUES(?,?,?,?,?,?,?)',
        (now,key,severity,title,message,outcome,json.dumps(detail) if detail is not None else None));db.commit()


def notify(key,severity,title,message,*,cooldown_ms=DEFAULT_COOLDOWN_MS,now=None,env=None,post=requests.post,background=True):
    """Queue one alert. Returns the logged outcome: queued, suppressed or no_channel."""
    if severity not in SEVERITIES:raise ValueError('Unknown severity')
    now=now or utc_ms();configured=channels(env)
    with closing(notify_db()) as db:
        recent=db.execute("SELECT 1 FROM notification_log WHERE key=? AND outcome='queued' AND created>?",(key,now-cooldown_ms)).fetchone()
        if recent:record(db,now,key,severity,title,message,'suppressed');return 'suppressed'
        if not configured:record(db,now,key,severity,title,message,'no_channel');return 'no_channel'
        record(db,now,key,severity,title,message,'queued')
    payload=dict(key=key,severity=severity,title=title,message=message,time=now)
    def send():
        results=deliver(configured,payload,post)
        outcome='sent' if all(v=='sent' for v in results.values()) else 'partial' if any(v=='sent' for v in results.values()) else 'failed'
        try:
            with closing(notify_db()) as db:record(db,utc_ms(),key,severity,title,message,outcome,results)
        except Exception:log.exception('Notification log write failed')
    if background:threading.Thread(target=send,daemon=True).start()
    else:send()
    return 'queued'


def safe_notify(*args,**kwargs):
    """Alerts must never break trading or API paths."""
    try:return notify(*args,**kwargs)
    except Exception:log.exception('Notification failed');return 'error'


async def watcher(interval_s=60):
    """Push critical and warning health alerts (deduplicated by source and message)."""
    from app.quant.monitoring import health
    while True:
        await asyncio.sleep(interval_s)
        try:
            report=await asyncio.to_thread(health)
            for a in report['alerts']:
                if a['severity'] in ('critical','warning'):
                    safe_notify(f"health:{a['source']}:{a['message'][:80]}",a['severity'],f"Strategy Lab {a['severity']}: {a['source']}",a['message'])
        except asyncio.CancelledError:raise
        except Exception:log.exception('Alert watcher pass failed')


@quant_router.get('/notifications/status')
def notification_status():
    with closing(notify_db()) as db:
        rows=db.execute('SELECT created,key,severity,title,message,outcome,detail FROM notification_log ORDER BY sequence DESC LIMIT 50').fetchall()
    return dict(channels=sorted(channels()),configured=bool(channels()),
        setup='Set STRATEGY_LAB_TELEGRAM_BOT_TOKEN and STRATEGY_LAB_TELEGRAM_CHAT_ID, and/or STRATEGY_LAB_WEBHOOK_URL, in the server environment and restart.',
        log=[dict(created=r[0],key=r[1],severity=r[2],title=r[3],message=r[4],outcome=r[5],detail=json.loads(r[6]) if r[6] else None) for r in rows])


@quant_router.post('/notifications/test')
def notification_test():
    if not channels():raise HTTPException(409,'No notification channel is configured on the server')
    outcome=notify(f'test:{utc_ms()}','info','Strategy Lab test alert','Notifications are configured correctly.',cooldown_ms=0)
    return dict(outcome=outcome,channels=sorted(channels()))
