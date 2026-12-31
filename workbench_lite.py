#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""趋势工作台 Lite —— qushitai.com 的最小复刻（只读判断，不下单）

做什么：
  - Binance 公共行情 → N 个币 × 2 个周期（1h/4h）最近 300 根 K 线
  - 8 个指标 → 每个给 偏多/偏空/中性
  - 「综合判断」= 方向票数 + 辅助（量比 / ADX / 区间位置）
  - 只在「已收盘」的 K 线上算（本根未收盘不参与）
用法：
  python3 workbench_lite.py --symbols BTCUSDT,ETHUSDT,SOLUSDT --tf 1h,4h
"""
import argparse
import json
import urllib.request

import numpy as np
import pandas as pd

BIN = 'https://api.binance.com/api/v3/klines?symbol={sym}&interval={tf}&limit={n}'
_OPENER = urllib.request.build_opener()   # 走环境代理（直连会 timeout）


def klines(sym, tf, n=300):
    req = urllib.request.Request(BIN.format(sym=sym, tf=tf, n=n), headers={'User-Agent': 'Mozilla/5.0'})
    rows = json.loads(_OPENER.open(req, timeout=20).read())
    df = pd.DataFrame([{'t': r[0] // 1000, 'o': float(r[1]), 'h': float(r[2]), 'l': float(r[3]),
                        'c': float(r[4]), 'v': float(r[5])} for r in rows])
    return df


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def atr(df, n=14):
    tr = pd.concat([df.h - df.l, (df.h - df.c.shift()).abs(), (df.l - df.c.shift()).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def supertrend(df, n=10, mult=3.0):
    a = atr(df, n)
    hl2 = (df.h + df.l) / 2
    ub = hl2 + mult * a
    lb = hl2 - mult * a
    st = np.zeros(len(df))
    dirn = np.ones(len(df))
    for i in range(1, len(df)):
        if df.c.iloc[i] > st[i - 1] if i > 1 else True:
            pass
        # 简化版：以上一根 st 与价格比较确定方向
        if i == 1:
            st[i] = lb.iloc[i]
            dirn[i] = 1
            continue
        prev = st[i - 1]
        if dirn[i - 1] == 1:
            st[i] = max(lb.iloc[i], prev)
            if df.c.iloc[i] < prev:
                dirn[i] = -1
                st[i] = ub.iloc[i]
            else:
                dirn[i] = 1
        else:
            st[i] = min(ub.iloc[i], prev)
            if df.c.iloc[i] > prev:
                dirn[i] = 1
                st[i] = lb.iloc[i]
            else:
                dirn[i] = -1
    return st, dirn


def adx(df, n=14):
    up = df.h.diff()
    dn = -df.l.diff()
    plus = np.where((up > dn) & (up > 0), up, 0.0)
    minus = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = pd.concat([df.h - df.l, (df.h - df.c.shift()).abs(), (df.l - df.c.shift()).abs()], axis=1).max(axis=1)
    atr_ = tr.ewm(alpha=1 / n, adjust=False).mean()
    pdi = 100 * pd.Series(plus, index=df.index).ewm(alpha=1 / n, adjust=False).mean() / atr_
    mdi = 100 * pd.Series(minus, index=df.index).ewm(alpha=1 / n, adjust=False).mean() / atr_
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False).mean(), pdi, mdi


def rsi(s, n=14):
    d = s.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def judge(df):
    """返回 (指标 dict, 方向票 多/空/中性, 辅助 dict)"""
    c = df.c
    out = {}
    e5, e10, e20 = ema(c, 5).iloc[-1], ema(c, 10).iloc[-1], ema(c, 20).iloc[-1]
    out['EMA 5/10/20'] = ('偏多' if e5 > e10 > e20 else ('偏空' if e5 < e10 < e20 else '中性'),
                        f'{e5:.2f} / {e10:.2f} / {e20:.2f}')
    dif = ema(c, 12) - ema(c, 26)
    dea = ema(dif, 9)
    hist = (dif - dea).iloc[-1]
    out['MACD 12/26/9'] = ('偏多' if hist > 0 else '偏空', f'柱 {hist:+.2f}')
    r = rsi(c).iloc[-1]
    out['RSI 14'] = ('偏多' if r >= 55 else ('偏空' if r <= 45 else '中性'), f'{r:.1f}')
    mid = c.rolling(20).mean().iloc[-1]
    sd = c.rolling(20).std().iloc[-1]
    out['BOLL 20/2'] = ('偏多' if c.iloc[-1] > mid else '偏空', f'中轨 {mid:.2f} 带宽 {2 * sd:.0f}')
    st, dirn = supertrend(df)
    out['超级趋势 10/3'] = ('偏多' if dirn[-1] > 0 else '偏空', f'线 {st[-1]:.2f}')
    vwap = (df.c * df.v).rolling(24).sum() / df.v.rolling(24).sum()
    out['VWAP 24h'] = ('偏多' if c.iloc[-1] > vwap.iloc[-1] else '偏空', f'{vwap.iloc[-1]:.2f}')
    a, pdi, mdi = adx(df)
    adx_v = a.iloc[-1]
    out['ADX/DI 14'] = ('偏多' if pdi.iloc[-1] > mdi.iloc[-1] else '偏空',
                        f'ADX {adx_v:.1f} DI+ {pdi.iloc[-1]:.1f} DI- {mdi.iloc[-1]:.1f}')
    out['成交量'] = ('辅助', f'量比 {df.v.iloc[-1] / df.v.rolling(20).mean().iloc[-2]:.2f}×')
    votes = [v[0] for k, v in out.items() if k != '成交量']
    n_long = votes.count('偏多')
    n_short = votes.count('偏空')
    n_neu = votes.count('中性')
    rng = (df.h.iloc[-24:].max() - df.l.iloc[-24:].min())
    pos = (c.iloc[-1] - df.l.iloc[-24:].min()) / rng * 100 if rng > 0 else 0
    return out, n_long, n_short, n_neu, {'adx': adx_v, 'range_pos': pos}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--symbols', default='BTCUSDT,ETHUSDT,SOLUSDT,BNBUSDT')
    ap.add_argument('--tf', default='1h,4h')
    ap.add_argument('--n', type=int, default=300)
    a = ap.parse_args()
    for sym in a.symbols.split(','):
        for tf in a.tf.split(','):
            df = klines(sym, tf, a.n).iloc[:-1]   # 去掉本根未收盘
            out, nl, ns, nn, aux = judge(df)
            side = '偏多' if nl > ns else ('偏空' if ns > nl else '中性')
            print('\n%s %s  (%s)  收盘 %.2f' % (sym, tf, pd.to_datetime(df.t.iloc[-1], unit='s', utc=True)
                                              .tz_convert('Asia/Shanghai').strftime('%m-%d %H:%M'), df.c.iloc[-1]))
            print('  综合：%s  多 %d / 空 %d / 中性 %d | 辅助 ADX %.1f · 24根区间位置 %.0f%%' % (
                side, nl, ns, nn, aux['adx'], aux['range_pos']))
            for k, (v, note) in out.items():
                print('  %-14s %-4s %s' % (k, v, note))


if __name__ == '__main__':
    main()
