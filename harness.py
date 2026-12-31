#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""harness.py —— 回放评估的「数学闸门」（poxxwavve 六步法的可执行版）

做了什么：
  - 读 1m klines（independent-trading/data/klines）→ 重采样到 1h/4h
  - 给三个示例策略出交易（信号在收盘、下一根开盘进、固定 hold 出）
  - 算指标：n / 每笔均值 / 每笔波动 / 得分 t=(mean/std)*sqrt(n) / 胜率
  - 70/30 切分：前 70% 调参（这里只算）→ 后 30% 只测一次（看 t 是否仍 > 0）
  - 25% 折扣：均值 × 0.75 后是否 > 0（poxxwavve 规则）
  - 门槛：t >= 3（多重检验版本）；不放行就 REJECT

用法：
  python3 harness.py --tf 1h --symbols all
"""
import argparse
import json
import os

import numpy as np
import pandas as pd

KLINES = '/Volumes/T7/Hermes-Home/projects/independent-trading/data/klines'
QF = os.path.dirname(os.path.abspath(__file__))
FEE = 0.002          # 双边手续费 0.2%（示例）
HOLD = 4             # 持有 bar 数


def load_bars(sym, tf='1h'):
    rows = [json.loads(l) for l in open(os.path.join(KLINES, f'{sym}.jsonl'))]
    df = pd.DataFrame([(r[0] / 1000, float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]))
                       for r in rows], columns=['t', 'o', 'h', 'l', 'c', 'v'])
    df['dt'] = pd.to_datetime(df.t, unit='s', utc=True)
    df = df.set_index('dt')
    if tf != '1m':
        df = pd.DataFrame({'o': df.o.resample(tf).first(), 'h': df.h.resample(tf).max(),
                           'l': df.l.resample(tf).min(), 'c': df.c.resample(tf).last(),
                           'v': df.v.resample(tf).sum()}).dropna()
        df.index.name = 'dt'
    return df.reset_index()


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def signals(kind, df, hold=HOLD):
    """返回 [(entry_i, exit_i, side)]；entry_i 用下一根开盘价成交（不偷看）。"""
    c = df.c.values
    e20 = ema(df.c, 20).values
    out = []
    n = len(df)
    for i in range(30, n - hold - 2):
        if kind == 'ema_long':
            ok = c[i] > e20[i] and c[i - 1] <= e20[i - 1]
            side = 1
        elif kind == 'rev_long':
            ok = c[i] / c[i - 1] - 1 < -0.02
            side = 1
        elif kind == 'mom_short':
            ok = c[i] / c[i - 1] - 1 > 0.02
            side = -1
        else:
            raise ValueError(kind)
        if ok:
            out.append((i + 1, min(i + 1 + hold, n - 1), side))
    return out


def trades(kind, bars, hold=HOLD):
    out = []
    for sym, df in bars.items():
        for (e, x, side) in signals(kind, df, hold):
            o_px, x_px = df.o.values[e], df.c.values[x]
            pnl = (x_px / o_px - 1) * side - FEE
            out.append({'sym': sym, 'entry': df.dt.values[e], 'exit': df.dt.values[x],
                        'side': side, 'pnl': pnl})
    out.sort(key=lambda r: r['entry'])
    return pd.DataFrame(out)


def stat(pnls):
    p = np.asarray(pnls, dtype=float)
    n = len(p)
    if n < 2:
        return {'n': n}
    m, sd = p.mean(), p.std(ddof=1)
    t = m / sd * np.sqrt(n) if sd > 0 else float('nan')
    return {'n': n, 'mean': m, 'std': sd, 't': t,
            'win': float((p > 0).mean())}


def evaluate(name, df_trades, hold=HOLD):
    """70/30 切 + 25% 折扣 + t≥3 门槛"""
    if len(df_trades) < 10:
        return {'name': name, 'verdict': 'NO_DATA', 'n': len(df_trades)}
    k = int(len(df_trades) * 0.7)
    tr, te = df_trades.pnl.values[:k], df_trades.pnl.values[k:]
    st, ss = stat(tr), stat(te)
    sall = stat(df_trades.pnl.values)
    haircut = sall['mean'] * 0.75
    ok = (sall['t'] >= 3) and (ss.get('t', 0) > 0) and (haircut > 0)
    return {'name': name, 'n': len(df_trades), 'mean': sall['mean'], 'std': sall['std'],
            't': sall['t'], 'win': sall['win'], 't_train': st['t'], 't_test': ss.get('t'),
            'test_n': ss['n'], 'haircut_mean': haircut,
            'verdict': 'PASS' if ok else 'REJECT'}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tf', default='1h')
    ap.add_argument('--symbols', default='all')
    ap.add_argument('--hold', type=int, default=HOLD)
    ap.add_argument('--attempts', default=os.path.join(QF, 'attempts.jsonl'))
    a = ap.parse_args()
    syms = sorted(f[:-6] for f in os.listdir(KLINES) if f.endswith('.jsonl'))
    if a.symbols != 'all':
        syms = a.symbols.split(',')
    bars = {s: load_bars(s, a.tf) for s in syms}
    print('bars', len(bars), 'x', len(next(iter(bars.values()))), 'rows tf', a.tf)
    rows = []
    for kind in ('ema_long', 'rev_long', 'mom_short'):
        tr = trades(kind, bars, a.hold)
        ev = evaluate(kind, tr, a.hold)
        rows.append(ev)
        print('%-10s n=%-5d mean=%+.4f std=%.4f t=%+.2f win=%.0f%% t_tr=%+.2f t_te=%+.2f(n=%d) haircut=%+.4f -> %s' % (
            ev['name'], ev['n'], ev['mean'], ev['std'], ev['t'], ev['win'] * 100,
            ev['t_train'], ev['t_test'] or 0, ev['test_n'], ev['haircut_mean'],
            ev['verdict']) if ev['n'] >= 10 else ev)
    # 每一次尝试都记账（多重检验的 deflate 需要 attempts 数）
    import time
    with open(a.attempts, 'a', encoding='utf-8') as fh:
        for ev in rows:
            rec = {'ts': time.strftime('%Y-%m-%d %H:%M:%S'), 'name': ev['name'],
                   'tf': a.tf, 'hold': a.hold, 'symbols': len(bars),
                   'data': 'crypto_1m 25 syms 45d', 'verdict': ev['verdict']}
            for k in ('n', 'mean', 'std', 't', 'win', 't_train', 't_test', 'test_n', 'haircut_mean'):
                if k in ev:
                    rec[k] = round(float(ev[k]), 5) if isinstance(ev[k], (int, float)) else ev[k]
            fh.write(json.dumps(rec, ensure_ascii=False) + '\n')


if __name__ == '__main__':
    main()
