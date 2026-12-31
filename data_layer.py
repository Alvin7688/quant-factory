#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""data_layer.py —— quant-factory L1 数据面（D1，2026-12-31）

唯一入口：load_bars(dataset, symbol, tf) -> pandas.DataFrame

数据源（只读，不改原始文件）：
  - crypto_1m : independent-trading/data/klines/*.jsonl（25 个 alt × 1m × 45 天）
  - ashare_daily : ashare-quant/data/daily/*.json（375 标的 × 日线，2023-09 起）
  - tf_px : independent-trading/state/tf_px.jsonl → data/tf_px.parquet（7.6M 行）

用法：
  python3 data_layer.py build          # 生成 data/*.parquet + data/registry.json
  python3 data_layer.py info           # 打印 registry
  python3 data_layer.py --selftest     # 加载自检（要求 <1s）

规则：数据不进库（.gitignore data/）；registry.json 入库（窗口可审计）。
"""
import argparse
import json
import os
import time

import duckdb
import pandas as pd

QF = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(QF, 'data')
IT = '/Volumes/T7/Hermes-Home/projects/independent-trading'
AS = '/Volumes/T7/Hermes-Home/projects/ashare-quant'
KLINES = os.path.join(IT, 'data', 'klines')
ASHARE_DAILY = os.path.join(AS, 'data', 'daily')
REGISTRY = os.path.join(DATA, 'registry.json')

TF_MAP = {'1m': '1min', '5m': '5min', '15m': '15min', '30m': '30min',
          '1h': '1h', '2h': '2h', '4h': '4h', '1d': '1d'}


def _con():
    con = duckdb.connect()
    con.execute("PRAGMA threads=4")
    return con


def build_crypto_1m():
    """25 个 alt × 1m → data/crypto_1m.parquet（ZSTD）。"""
    out = os.path.join(DATA, 'crypto_1m.parquet')
    q = f"""
    COPY (
      SELECT
        regexp_extract(filename, 'klines/([A-Z0-9]+)\\.jsonl$', 1) AS sym,
        (json->>0)::BIGINT  AS ts,          -- 开盘时间 (ms, UTC)
        (json->>1)::DOUBLE  AS o,
        (json->>2)::DOUBLE  AS h,
        (json->>3)::DOUBLE  AS l,
        (json->>4)::DOUBLE  AS c,
        (json->>5)::DOUBLE  AS v,
        (json->>7)::DOUBLE  AS qv,          -- 计价量（USDT）
        (json->>8)::INTEGER AS n            -- 成交笔数
      FROM read_json('{KLINES}/*.jsonl', filename=true)
    ) TO '{out}' (FORMAT PARQUET, COMPRESSION ZSTD)
    """
    t0 = time.time()
    con = _con()
    con.execute(q)
    r = con.execute(f"SELECT count(*) n, count(DISTINCT sym) syms, min(ts) mn, max(ts) mx FROM '{out}'").fetchone()
    print(f'[crypto_1m] rows={r[0]} syms={r[1]} ts={r[2]}..{r[3]} ({time.time()-t0:.1f}s)')
    return {'path': 'data/crypto_1m.parquet', 'rows': int(r[0]), 'symbols': int(r[1]),
            'ts_min_ms': int(r[2]), 'ts_max_ms': int(r[3])}


def build_ashare_daily():
    """375 标的日线 → data/ashare_daily.parquet。"""
    out = os.path.join(DATA, 'ashare_daily.parquet')
    rows = []
    for fn in sorted(os.listdir(ASHARE_DAILY)):
        if not fn.endswith('.json'):
            continue
        sym = fn[:-5]
        try:
            arr = json.load(open(os.path.join(ASHARE_DAILY, fn), encoding='utf-8'))
        except Exception:
            continue
        for r in arr:
            rows.append((sym, r.get('date'), r.get('open'), r.get('high'), r.get('low'),
                         r.get('close'), r.get('volume')))
    df = pd.DataFrame(rows, columns=['sym', 'date', 'o', 'h', 'l', 'c', 'v'])
    df['date'] = pd.to_datetime(df['date'])
    df = df.dropna(subset=['date', 'c'])
    df = df.sort_values(['sym', 'date']).reset_index(drop=True)
    df.to_parquet(out, compression='zstd', index=False)
    print(f'[ashare_daily] rows={len(df)} syms={df.sym.nunique()} '
          f'{df.date.min().date()}..{df.date.max().date()}')
    return {'path': 'data/ashare_daily.parquet', 'rows': int(len(df)),
            'symbols': int(df.sym.nunique()),
            'date_min': str(df.date.min().date()), 'date_max': str(df.date.max().date())}


def use_tf_px():
    """tf_px.parquet 已存在（12-31 早由 tf_px.jsonl 转），只登记窗口。"""
    p = os.path.join(DATA, 'tf_px.parquet')
    con = _con()
    r = con.execute(f'SELECT count(*) n, count(DISTINCT sym) syms, min("at") mn, max("at") mx '
                    f"FROM '{p}'").fetchone()
    print(f'[tf_px] rows={r[0]} syms={r[1]} at={r[2]}..{r[3]}')
    return {'path': 'data/tf_px.parquet', 'rows': int(r[0]), 'symbols': int(r[1]),
            'at_min': float(r[2]), 'at_max': float(r[3])}


def build():
    os.makedirs(DATA, exist_ok=True)
    reg = {'built_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'datasets': {}}
    reg['datasets']['crypto_1m'] = build_crypto_1m()
    reg['datasets']['ashare_daily'] = build_ashare_daily()
    reg['datasets']['tf_px'] = use_tf_px()
    json.dump(reg, open(REGISTRY, 'w'), ensure_ascii=False, indent=1)
    print('registry ->', REGISTRY)


def info():
    reg = json.load(open(REGISTRY))
    print(json.dumps(reg, ensure_ascii=False, indent=1))


def load_bars(dataset='crypto', symbol=None, tf='1h', start=None, end=None):
    """唯一入口。返回 DataFrame(dt, o, h, l, c, v[, sym])，dt 为 UTC。

    dataset: 'crypto' | 'ashare' | 'tf_px'
    tf: 仅 crypto 用（1m/5m/15m/30m/1h/2h/4h/1d）；ashare 固定日线
    start/end: '2026-10-12' 或 'YYYY-MM-DD HH:MM'
    """
    if dataset == 'crypto':
        df = pd.read_parquet(os.path.join(DATA, 'crypto_1m.parquet'),
                             columns=['sym', 'ts', 'o', 'h', 'l', 'c', 'v'])
        if symbol:
            df = df[df.sym == symbol]
        df['dt'] = pd.to_datetime(df.ts, unit='ms', utc=True)
        df = df.drop(columns=['ts', 'sym'])
        if start:
            df = df[df.dt >= pd.Timestamp(start, tz='UTC')]
        if end:
            df = df[df.dt <= pd.Timestamp(end, tz='UTC')]
        df = df.set_index('dt').sort_index()
        if tf != '1m':
            rule = TF_MAP.get(tf, tf)
            df = df.resample(rule).agg({'o': 'first', 'h': 'max', 'l': 'min',
                                        'c': 'last', 'v': 'sum'}).dropna()
        return df.reset_index()
    if dataset == 'ashare':
        df = pd.read_parquet(os.path.join(DATA, 'ashare_daily.parquet'))
        if symbol:
            df = df[df.sym == symbol]
        df['dt'] = pd.to_datetime(df.date, utc=True)
        if start:
            df = df[df.dt >= pd.Timestamp(start, tz='UTC')]
        if end:
            df = df[df.dt <= pd.Timestamp(end, tz='UTC')]
        return df[['dt', 'sym', 'o', 'h', 'l', 'c', 'v']].reset_index(drop=True)
    if dataset == 'tf_px':
        df = pd.read_parquet(os.path.join(DATA, 'tf_px.parquet'))
        if symbol:
            df = df[df.sym == symbol]
        if start:
            df = df[df.at >= pd.Timestamp(start).timestamp()]
        if end:
            df = df[df.at <= pd.Timestamp(end).timestamp()]
        return df
    raise ValueError(dataset)


def selftest():
    t0 = time.time()
    d = load_bars('crypto', 'ACEUSDT', '1m')
    t1 = time.time()
    h = load_bars('crypto', 'ACEUSDT', '1h')
    t2 = time.time()
    a = load_bars('ashare', 'sh601838')
    t3 = time.time()
    p = load_bars('tf_px', 'BTC')
    t4 = time.time()
    print(f'crypto 1m {len(d)} rows {t1-t0:.3f}s | 1h {len(h)} rows {t2-t1:.3f}s | '
          f'ashare {len(a)} rows {t3-t2:.3f}s | tf_px {len(p)} {t4-t3:.3f}s')
    ok = (t2 - t1) < 1.0 and (t1 - t0) < 1.0
    print('SELFTEST', 'PASS' if ok else 'SLOW', '(load<1s)')
    return ok


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', nargs='?', default='info', choices=['build', 'info', 'selftest'])
    a = ap.parse_args()
    if a.cmd == 'build':
        build()
    elif a.cmd == 'info':
        info()
    else:
        selftest()
