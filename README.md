# quant-factory · 量化工场（D1：数据面已建）

> 「回放优先」的研究工厂：**idea → 回放 5 分钟 → 预注册 → 纸盘 24h → 判定 → 小额实盘**
> 完整方案：`/Volumes/T7/Hermes-Home/docs/plans/2026-12-31-quant-factory-0to1.md`
> 判据依据：`/Volumes/T7/Hermes-Home/governance/{PRINCIPLES,GOALS,EMPIRICAL_RESEARCH}.md`

## 现状（D1 · 2026-12-31 12:32 建好）

```
quant-factory/
├── workbench_lite.py     # 「趋势工作台 Lite」：8 指标 × 2 周期 × N 币 → 偏多/偏空票数
├── harness.py            # 回放评估闸门：t=(mean/std)*sqrt(n) · 70/30 留出 · 25% haircut · REJECT/PASS
├── data_layer.py         # L1 数据面：build / info / selftest，唯一入口 load_bars()
├── attempts.jsonl        # 每一次尝试的账本（deflate 用）
├── data/                 # parquet（不入库）
│   ├── crypto_1m.parquet # 25 alt × 1m × 45 天 = 1,620,000 行 / 33MB
│   ├── ashare_daily.parquet # 375 标的 × 日线 = 299,824 行 / 4.5MB（2023-08-01 ~ 2026-12-30）
│   ├── tf_px.parquet     # TF 报价 7,618,853 行 / 48.7MB（BTC/ETH/SOL/BNB）
│   └── registry.json     # 数据窗口（入库，可审计）
└── README.md
```

### data_layer.py（D1）

```sh
python3 data_layer.py build      # 生成 3 个 parquet + registry.json
python3 data_layer.py info       # 看数据窗口
python3 data_layer.py selftest   # load<1s 自检 → 实测 0.05–0.22s
```

| 数据集 | 行 | 标的 | 窗口 |
|---|---:|---:|---|
| crypto_1m | 1,620,000 | 25 alt | 2026-10-12 ~ 2026-11-26（1m）|
| ashare_daily | 299,824 | 375 | 2023-08-01 ~ 2026-12-30 |
| tf_px | 7,618,853 | 4 (BTC/ETH/SOL/BNB) | 2026-12-08 ~ 2026-12-31 |

### harness.py（2026-12-31 加）

按 poxxwavve 6 步法的数学闸门：读 `independent-trading/data/klines` 的 1m K 线 → 重采样 1h/4h → 3 个 demo 策略 →
`n / 均利 / std / t / 训练 t / 测试 t / haircut / verdict`。

```sh
python3 harness.py --tf 1h
```
实测（25 个 alt 币 × 1h × 45 天，双边费 0.2%，持 4 根，5.5s）：
```
ema_long   n=1821 mean=-0.25% t=-2.22 t_tr=-0.62 t_te=-5.80 haircut=-0.19% -> REJECT
rev_long   n=1126 mean=+0.83% t=+2.67 t_tr=+2.85 t_te=+0.58 haircut=+0.62% -> REJECT
mom_short  n=1181 mean=-0.23% t=-0.98 t_tr=-1.47 t_te=+1.48 haircut=-0.17% -> REJECT
```

### workbench_lite.py

```sh
python3 workbench_lite.py --symbols BTCUSDT,ETHUSDT --tf 1h,4h
```

输出示例（2026-12-31 09:xx CST，只看已收盘 K 线）：
- BTCUSDT 1h → **偏多 7/0**（ADX 32.9，24 根区间位置 79%）
- BTCUSDT 4h → **偏多 6/1**（ADX 17.4，区间位置 85%）

它复刻的是 qushitai.com「趋势判断工作台」的判断层（指标→票数→综合判断）；**只读，不下单**。

## 接下来（按方案 D1–D10）

- **D1** L1 数据面：crypto bars 30 币 × 1h/4h/15m 12 个月 → parquet；`load_bars()` 唯一入口
- **D2** L2 回放引擎：`harness.py` + `registry/` + `verdict()`；先用 TF v9 规则对齐（差 <1pp）
- **D3** OmenX v28 回报 19 天 → 与纸盘 n/胜率 对齐（差 <2pp）
- **D4** 8 指标 → 特征面板 + 单因子 IC
- **D5** 工作台 v0（页面 + Telegram 翻转提醒）
- **D6–D9** 批量 10 个 idea → ≥10 个 verdict
- **D10** ≥2 个过回放 → 24h 纸盘 → 第 1 个 PASS 候选

## 规则

- 数据：Binance 公共行情（free）；`tf_px` 来自 `independent-trading/state/tf_px.jsonl`
- 每条 idea 先写判据（预注册）再跑；**事后改判据 = 作废**
- verdict 只有 `PASS / FAIL / NOT_PROVEN / NOT_YET` 四档
