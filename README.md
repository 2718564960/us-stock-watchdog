# US Stock Watchdog · 美股七姐妹 + TSM 决策看板

一个研究型的美股观察工具。它**不下单、不荐股**，只把公开数据整合成一份交易前 briefing：每只股票给出一个 5 档建议标签、分数明细以及下一个财报倒计时。

默认覆盖：`AAPL` `MSFT` `GOOGL` `AMZN` `NVDA` `META` `TSLA` `TSM`，也可以在网页里直接加自选股。

> ⚠️ 免责声明：本项目仅用于个人研究与学习，不构成任何投资建议。所有数据来自公开接口，可能存在延迟或错误，使用者自行承担风险。

---

## 效果预览

![Dashboard 截图](docs/dashboard.png)

> 顶部：当日结论 / 5 档标签分布 / 大盘状态 / 自选股管理；下方：热力图 + 个股卡片（每张卡片可以点开看分数明细、财报倒计时等）。

---

## 🚀 懒人模式：双击即用（推荐）

**不会写代码、也不想装 Python？没关系。** 项目已经打包成一个单独的 exe 文件，Windows 用户双击就能用：

### 三步启动

1. **下载 exe**：点这个链接直接下载 👉 [**dist/us-stock-watchdog.exe**](./dist/us-stock-watchdog.exe)（约 41 MB）
2. **双击运行**：把 exe 放到任意文件夹，双击它
3. **看板自动打开**：会弹出一个黑色控制台窗口（不要关），浏览器会自动打开本地看板页面

> - 首次启动 15-30 秒（解压依赖 + 拉取数据），之后关了再开大约 10-15 秒
> - 关黑色窗口 = 停止程序
> - 自选股会保存在 exe 同目录的 `data\user_watchlist.json`，升级时只要换 exe、保留这个文件就行
> - 如果 Windows Defender 报"未知应用"，点 **更多信息 → 仍要运行** 即可（PyInstaller 打包的 exe 常见误报，不是病毒）
> - 也可以到 [**Releases 页面**](../../releases) 下载历史版本

### 懒人模式的能力 = 开发模式的能力

exe 里内置了**完整的美股 7 姐妹 + 台积电看板**、**多因子打分**、**财报倒计时**、**自选股添加**。打开就能用，无需任何配置。

---

## 功能一览

- **实时行情看板**：通过 CNBC 批量接口拉取 Mag7 + TSM + QQQ + SOXX，60 秒刷新一次，抓取失败会自动回退到上一次成功数据。
- **5 档建议标签**（基于分位数 + 硬过滤）：
  - `强烈试买` / `候选试买` / `持有跟踪` / `观望` / `风险减仓观察`
- **多因子打分**，每个股票可以点开看分数明细：
  - 分析师 EPS 预期修正（Zacks 方法论）
  - 真动量（1M / 3M / 6M 相对 QQQ 超额收益）
  - 盈利质量（ROE / 毛利率 / 杠杆）
  - 估值（PEG）
  - 成长（EPS / 营收 YoY）
  - 短期反转 & 回撤买点（反追高 / 逢跌加分）
  - 波动率惩罚
  - 行业相对强弱（映射到 SOXX / XLK / XLC / XLY / KWEB 等 ETF）
  - 大盘状态（QQQ 相对 200 日均线，决定是否进入"防守模式"）
- **财报日历**：每张卡片上显示 "📅 X 天后财报 · 北京时间 HH:MM"；临近财报会自动禁用"强烈试买"。
- **自选股**：在页面上输入任意美股 symbol 即可加入池子，持久化到 `data/user_watchlist.json`。
- **打分透明**：侧栏弹窗给出每个因子的得分、权重、贡献值和触发原因；首页还有一个 "评分方法论" 按钮解释整套逻辑。

---

## 技术栈

- 后端：Python 3.10+ / FastAPI / Uvicorn
- 数据源：CNBC quote webservice（行情）、yfinance（基本面、历史价、财报日）
- 前端：零依赖原生 HTML + CSS + JavaScript
- 并发：`concurrent.futures.ThreadPoolExecutor`
- 缓存：进程内 TTL 缓存 + 上次成功结果兜底

---

## 快速开始

```bash
git clone https://github.com/2718564960/us-stock-watchdog.git
cd us-stock-watchdog

python -m pip install -r requirements.txt
python -m uvicorn backend.app.main:app --reload
```

浏览器访问 <http://127.0.0.1:8000> 即可。

想用 conda：

```bash
conda create -n watchdog python=3.11 -y
conda activate watchdog
python -m pip install -r requirements.txt
```

---

## 发给朋友用（双击启动，不装环境）

如果你想把本项目打包成一个 Windows 可执行文件，送给不懂 Python 的朋友，让他**双击即用**：

```powershell
# 在项目根目录执行（只有你本人打包时需要跑一次）
.\build.ps1
```

打包完成后会在 `dist\us-stock-watchdog.exe` 生成一个**单独的 exe 文件**（约 40 MB）。把这个 exe 直接发给对方即可：

1. 对方把 exe 放到任意目录（建议新建一个文件夹，后续会生成 `data/` 存自选股）
2. 双击 `us-stock-watchdog.exe`
3. 控制台窗口会打印本地地址，**浏览器会自动打开看板**
4. 关闭控制台窗口 = 停止服务

对方**不需要安装 Python、pip、任何依赖**。自选股会保存在 exe 同级的 `data\user_watchlist.json`。

> 首次启动需要 15-30 秒（PyInstaller 会把程序解压到临时目录 + yfinance 热身），之后关闭再双击大约 10-15 秒。
>
> Windows Defender 偶尔会把 PyInstaller 单文件 exe 误报为"未知应用"，点"更多信息" → "仍要运行"即可。想彻底避免可以给 exe 做**代码签名**（需要证书），或把打包模式从"单文件"改成"文件夹"（见 `app.spec`）。

---

## 目录结构

```
backend/app/
├── main.py                       # FastAPI 入口
├── routes/watchlist.py           # API 路由
├── services/
│   ├── watchlist_config.py       # 核心关注池（带研究笔记）
│   ├── user_watchlist.py         # 用户自选股（动态配置）
│   ├── market_data.py            # CNBC 批量行情
│   ├── fundamentals.py           # EPS 修正 / Quality / Value / Growth
│   ├── momentum.py               # 真动量 / 5 日反转 / 52 周回撤 / 波动率 / 大盘 regime
│   ├── industry_rs.py            # 行业相对强弱
│   ├── earnings.py               # 下一次财报日（北京时间）
│   ├── signal_engine.py          # 打分 + 5 档标签引擎
│   ├── briefing_engine.py        # 中文 briefing 摘要
│   └── watchlist_service.py      # 编排层：拉数据 → 打分 → 排名 → 贴标签
└── static/                       # 前端页面 / 样式 / 脚本
```

---

## 可调参数

所有参数通过环境变量控制，默认值已经偏保守：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DASHBOARD_REFRESH_SECONDS` | `60` | 前端自动刷新频率 |
| `DASHBOARD_CACHE_SECONDS` | `55` | 后端 dashboard 缓存 TTL |
| `CNBC_TIMEOUT_SECONDS` | `8` | CNBC 单次请求超时 |
| `REVISIONS_CACHE_SECONDS` | `43200` | EPS 修正缓存（12 小时） |
| `MOMENTUM_CACHE_SECONDS` | `14400` | 真动量/回撤/波动率缓存（4 小时） |
| `MOMENTUM_BENCHMARK` | `QQQ` | 动量与行业 RS 的基准 |
| `USER_WATCHLIST_PATH` | `data/user_watchlist.json` | 自选股文件路径 |

想更稳：

```powershell
$env:DASHBOARD_REFRESH_SECONDS=90
$env:DASHBOARD_CACHE_SECONDS=80
python -m uvicorn backend.app.main:app --reload --port 8010
```

---

## 扩展股票

### A. 网页上直接加（推荐）

页面顶部 `我的自选股` 输入框里填 symbol（如 `AMD` / `AVGO` / `PLTR`）即可。会先做行情校验，抓不到价的会拒掉。自选股由动态因子（EPS 修正 + 真动量 + 行业 RS + 基本面）自动打分，不需要写配置。

### B. 代码里加研究笔记（核心关注池）

如果你想给某只股票加完整的中文 thesis：在 `backend/app/services/watchlist_config.py` 里新增 `StockProfile`，可以填：分组、核心逻辑、估值备注、风险备注、催化、对标基准、产业链联动标的。

---

## 评分逻辑速览

每只股票最终得分 = 各因子分数 × 权重 之和，排名按分位数分成 5 档；另加 3 条硬过滤：

1. **临近财报**（7 天内）→ 禁用"强烈试买"
2. **5 日涨幅过大**（>10%）→ 禁用"强烈试买"，避免追高
3. **大盘 bearish**（QQQ 跌破 200MA）→ 提高"强烈试买"门槛

详细公式在网页右上角 `评分方法论` 按钮，每只股票也可以点开看逐因子的明细。

---

## 路线图

- [ ] 多用户 / 登录
- [ ] Z-Score 因子标准化替代当前 clip
- [ ] 事件驱动：财报电话会摘要
- [ ] 历史标签回测

---

## 贡献

欢迎提 Issue 和 PR。如果你用这个项目做了有趣的衍生工作，很想听听。

---

## License

本项目采用 [MIT License](./LICENSE) 开源。

> 你可以自由使用、修改、分发、商用本项目的代码，**只需要在源码或文档中保留原版权声明（即 `LICENSE` 文件）即可**。这也是"注释来自哪里"最常见的做法。

如果你 fork 或借鉴了本项目，欢迎在你的 README 里加一行：

```
Based on [us-stock-watchdog](https://github.com/2718564960/us-stock-watchdog) (MIT License)
```

---

## 致谢

- 行情：[CNBC quote webservice](https://quote.cnbc.com/)
- 基本面 / 历史价 / 财报日：[yfinance](https://github.com/ranaroussi/yfinance)
- 方法论参考：Zacks Rank（EPS Revisions）、Fama–French Momentum、经典 Quality / Value / Growth 多因子框架
