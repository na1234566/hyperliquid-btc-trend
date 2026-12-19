# Hyperliquid BTC 永续：小资金 1 倍趋势策略

这是一个可以在 Hyperliquid 上运行的小型策略项目。默认只做 **dry-run**：读取公开行情、计算信号、把成交、权益和回撤写到本地文件，**不会签名，也不会下单**。

实盘需要你自己的钱包和资金。仓库里没有私钥、API secret 或账户凭证。

## 策略做什么

只交易 Hyperliquid 上流动性最好的 **BTC 永续**。K 线周期是 **4 小时**，只用已经收盘的 K 线。杠杆固定 **1 倍**，逐仓。

### 入场

空仓时，同时满足下面条件才开仓。

做多：

1. 收盘价高于 EMA(200)
2. EMA(50) 高于 EMA(200)
3. 收盘价突破此前 20 根 K 线的最高价（不含当前这根）
4. ATR(14) 不高于过去 100 根 ATR 的 90% 分位，避免在极端波动里追突破

做空：条件完全对称。收盘价低于 EMA(200)，EMA(50) 低于 EMA(200)，收盘价跌破此前 20 根最低价，并且通过同一个 ATR 过滤。

信号在 4 小时 K 线收盘后确认，下一根 K 线开盘执行。

### 出场

- 多头：收盘价跌破此前 10 根 K 线最低价
- 空头：收盘价升破此前 10 根 K 线最高价
- 或者止损被触发

### 止损

- 初始止损距离是信号 K 线 ATR(14) 的 **2.0 倍**
- 浮盈达到 **1.5 倍 ATR** 后，止损移到开仓价
- 之后按持仓以来最有利价格回撤 **2.0 倍 ATR** 跟踪止损
- 实盘和 testnet 会挂 reduce-only 的止损触发单；dry-run 只在本地记录这张模拟止损单

### 仓位

- 单笔风险是当前权益的 **0.5%**
- 数量 = `(权益 × 0.005) / |入场价 - 止损价|`
- 名义价值不超过 `min(权益 × 1, 25 USDC)`
- BTC 数量向下取到 5 位小数
- 名义价值低于 Hyperliquid 的 10 USDC 最小下单额时，放弃这笔交易

25 USDC 是起步上限，方便以后用很少的资金试运行。它写在 `src/hltrend/config.py` 的 `MAX_NOTIONAL_USD`。

### 风险限制

- 同一时间最多 1 个 BTC 仓位
- 杠杆 1 倍
- UTC 日内权益回撤达到当日开盘权益的 **2%**：平仓，当天不再开新仓
- 相对权益高点回撤达到 **8%**：平仓并停止开新仓，需要人工检查后才能继续
- 连续 3 笔亏损：暂停开新仓，直到下一个 UTC 日
- 行情不足或最新收盘 K 线缺失时不下单

## 回撤怎么计量

每个决策周期记录一次权益。

- 峰值权益 `peak`：到目前为止见过的最高权益
- 当前回撤：`(peak - equity) / peak`
- 最大回撤：整段记录里当前回撤的最大值

dry-run 和实盘把权益写到 `journal/<mode>/equity.jsonl`，状态写到 `journal/<mode>/state.json`。回测在每根已收盘 4 小时 K 线后按收盘价盯市，同样用峰值到当前权益的跌幅计算最大回撤。

## 回测结果

数据来自 Hyperliquid 主网公开接口 `candleSnapshot`，BTC，4 小时，只用已收盘 K 线。

- 区间：2024-09-07 12:00 至 2026-12-19 15:59（Asia/Shanghai）
- 4999 根已收盘 K 线
- 成本：吃单费 0.045%，滑点 0.02%
- 资金费未计入
- 信号在收盘确认，下一根开盘成交；止损用下一根 K 线的最高价和最低价检查

| 场景 | 起始权益 | 期末权益 | 收益 | 成交笔数 | 最大回撤 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 研究账户，1 倍，名义价值随权益变化 | 1000 USDC | 988.25 USDC | -1.17% | 88 | 6.22%（65.18 USDC） |
| 小资金起步：权益 100，单笔名义上限 25 | 100 USDC | 100.05 USDC | +0.05% | 86 | 5.90%（6.20 USDC） |

这组规则在这段样本里接近打平，研究账户小幅亏损。回测不是收益承诺，也没有模拟资金费。完整数字在 `reports/backtest.json`。

## 安装

需要 Python 3.11 或更新版本。

```bash
cd hyperliquid-btc-trend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

## 运行 dry-run

dry-run 是默认模式。它读取主网公开行情，用 100 USDC 的模拟权益和 25 USDC 名义上限做纸面成交。

只评估最新一根已收盘 K 线：

```bash
python -m hltrend run --mode dry-run
```

持续运行，每 60 秒检查一次，但只在新的 4 小时 K 线收盘后做决策：

```bash
python -m hltrend run --mode dry-run --loop
```

日志目录：`journal/dry-run/`。

- `fills.jsonl`：模拟成交
- `equity.jsonl`：权益、峰值和回撤
- `events.jsonl`：每次决策
- `state.json`：当前仓位和风控状态

重新回测：

```bash
python -m hltrend backtest --out reports/backtest.json
```

## testnet

testnet 会向 Hyperliquid 测试网发单，仍然不是主网实盘。需要你自己的测试网地址和私钥，只放在本机环境变量里：

```bash
export HL_ACCOUNT_ADDRESS=你的主钱包地址
export HL_SECRET_KEY=你的签名私钥
python -m hltrend run --mode testnet
```

不要把这些值写进仓库、截图或聊天。

## 实盘

实盘会使用主网资金，必须同时满足：

1. 命令带 `--live`
2. 本机环境变量 `HL_LIVE_CONFIRM=I_UNDERSTAND_LIVE_ORDERS`
3. 本机环境变量 `HL_ACCOUNT_ADDRESS` 和 `HL_SECRET_KEY`

```bash
export HL_ACCOUNT_ADDRESS=你的主钱包地址
export HL_SECRET_KEY=你的签名私钥
export HL_LIVE_CONFIRM=I_UNDERSTAND_LIVE_ORDERS
python -m hltrend run --live --loop
```

缺少其中任何一项，程序都会拒绝启动实盘。建议先用 API wallet，并且只给交易权限。实盘前先确认账户里只有你准备承受损失的小额资金。

本仓库在交付时没有钱包，也没有发送任何实盘订单。

---

# Hyperliquid BTC perpetual: small 1x trend strategy

This project can run on Hyperliquid. The default mode is **dry-run**: it reads public market data, computes the signal, and writes fills, equity, and drawdown to local files. Dry-run does not sign requests and does not place orders.

Live trading needs your own wallet and funds. This repository contains no private key, API secret, or account credential.

## Rules

Market: Hyperliquid BTC perpetual. Bars: closed 4-hour candles. Leverage: 1x isolated.

Long entry, all required: close above EMA(200), EMA(50) above EMA(200), close above the prior 20-bar high, and ATR(14) not above the 90th percentile of the previous 100 ATR values. Short entry is the mirror image. The signal is confirmed at the 4-hour close and executed at the next open.

Exit long when the close falls below the prior 10-bar low. Exit short when the close rises above the prior 10-bar high. A stop also exits the trade.

Initial stop distance is 2.0 ATR. After 1.5 ATR of favorable movement the stop moves to entry, then trails 2.0 ATR from the best price since entry.

Size risks 0.5% of equity to the stop, then caps notional at `min(equity, 25 USDC)`. Size is floored to 5 decimals. Orders below the 10 USDC minimum are skipped.

Risk limits: one position, 1x leverage, 2% UTC daily loss halt, 8% peak-to-trough halt, and a pause after 3 consecutive losses until the next UTC day.

## Drawdown

Each cycle records equity. Drawdown is `(peak equity - current equity) / peak equity`. Max drawdown is the largest value of that series. Runtime files are under `journal/<mode>/`. The backtest marks equity at each closed 4-hour close.

## Backtest

Hyperliquid mainnet BTC 4-hour candles, 2024-09-07 12:00 through 2026-12-19 15:59 Asia/Shanghai, 4999 closed bars. Costs: 0.045% taker fee and 0.02% slippage. Funding is not modeled.

| Book | Start | End | Return | Trades | Max drawdown |
| --- | ---: | ---: | ---: | ---: | ---: |
| Research, 1x, notional scales with equity | 1000 | 988.25 | -1.17% | 88 | 6.22% |
| Small start, 100 equity, 25 USDC notional cap | 100 | 100.05 | +0.05% | 86 | 5.90% |

## Run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
python -m hltrend run --mode dry-run
python -m hltrend backtest --out reports/backtest.json
```

Testnet needs local `HL_ACCOUNT_ADDRESS` and `HL_SECRET_KEY`. Live mode also needs `--live` and `HL_LIVE_CONFIRM=I_UNDERSTAND_LIVE_ORDERS`. No live order was sent while this project was built.
