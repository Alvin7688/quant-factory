# quant-factory · 量化工场（2026-12-31 D0）

> 「回放优先」的研究工厂：**idea → 回放 5 分钟 → 预注册 → 纸盘 24h → 判定 → 小额实盘**
> 完整方案：`/Volumes/T7/Hermes-Home/docs/plans/2026-12-31-quant-factory-0to1.md`
> 判据依据：`/Volumes/T7/Hermes-Home/governance/{PRINCIPLES,GOALS,EMPIRICAL_RESEARCH}.md`

## 现状（D0 骨架）

```
quant-factory/
├── workbench_lite.py     # 「趋势工作台 Lite」：8 指标 × 2 周期 × N 币 → 偏多/偏空票数（已跑通）
├── data/                 # 验证用数据（不入库）
│   └── tf_px.parquet     # 415MB jsonl → 48.7MB（ZSTD），2.1s，7,618,853 行
└── README.md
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
