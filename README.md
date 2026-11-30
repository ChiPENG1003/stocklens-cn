<p align="center">
  <img src="docs/readme-assets/banner.svg" width="100%" alt="择股 StockLens：一句话说出选股想法，逐只核对入选依据">
</p>

<p align="center">
  <a href="https://chipeng1003.github.io/stocklens-cn/"><b>在线试用 →</b></a> <sub>无需登录</sub>
  &nbsp;·&nbsp; <a href="#快速开始">本地运行</a>
  &nbsp;·&nbsp; <a href="data/SOURCES.md">数据口径</a>
  &nbsp;·&nbsp; <a href="docs/TESTING.md">测试说明</a>
  &nbsp;·&nbsp; <a href="docs/AI-VERIFICATION.md">AI 使用与验证记录</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-62d9ac?style=flat-square&labelColor=1b2533" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/%E8%BF%90%E8%A1%8C%E6%97%B6%E4%BE%9D%E8%B5%96-%E4%BB%85%E6%A0%87%E5%87%86%E5%BA%93-62d9ac?style=flat-square&labelColor=1b2533" alt="运行时依赖：仅标准库">
  <img src="https://img.shields.io/badge/%E5%9F%BA%E7%A1%80%E6%A8%A1%E5%BC%8F-%E6%97%A0%E9%9C%80%E5%AF%86%E9%92%A5-62d9ac?style=flat-square&labelColor=1b2533" alt="基础模式无需密钥">
  <img src="https://img.shields.io/badge/LLM-OpenAI%20%7C%20Claude%20%7C%20DeepSeek%20%7C%20Doubao-62d9ac?style=flat-square&labelColor=1b2533" alt="可选的四家模型服务">
  <img src="https://img.shields.io/badge/%E6%95%B0%E6%8D%AE%E5%BF%AB%E7%85%A7-2026--11--27-f1bf77?style=flat-square&labelColor=1b2533" alt="数据快照：2026-11-27">
</p>

用一句中文描述想找的 A 股，确认可以执行的筛选条件，再逐只查看入选、排除或无法判定的依据。改动一个阈值，就能在同一份数据上看到哪些股票进出名单。

> **当前演示数据：** 12 只沪深 A 股，2026-11-27 收盘的历史快照，不是实时行情。线上演示使用内置解析；大模型辅助需要在自己的服务端配置密钥后启用。

投资者常说“经营改善、估值合理、走势相对稳定”，筛选引擎却只认指标、比较符和阈值。择股在两者之间加了一层看得见、改得了的翻译：模糊的说法由用户确认口径，确认后的条件交给确定性引擎执行，每个结论都能追溯到原始字段、数据时点和来源。

<p align="center">
  <img src="docs/readme-assets/screenshots/overview.png" width="100%" alt="择股工作台：顶部选择解析模型，左侧输入选股意图，右侧编辑筛选条件，下方是带依据的筛选结果">
</p>

| 想做什么 | 从这里开始 |
| :--- | :--- |
| 直接试用 | [快速体验](#快速体验) · [从一句话到一组条件](#从一句话到一组条件) · [大模型辅助](#大模型辅助) |
| 判断结果能不能信 | [出问题时，不假装正常](#出问题时不假装正常) · [数据](#数据) · [已知边界](#已知边界与未做事项) |
| 了解设计与实现 | [产品选择](#产品选择) · [职责边界](#ai筛选引擎与数据的职责边界) · [测试](#测试) · [AI 使用](#ai-使用) |
| 自己部署 | [快速开始](#快速开始) · [启用服务端模型](#启用服务端模型) |

## 快速体验

打开 [在线工作台](https://chipeng1003.github.io/stocklens-cn/)（无需登录），保留首页条件，点击 **运行筛选**。把滚动市盈率上限从 **35 倍**改成 **40 倍**，再运行一次。

<p align="center">
  <img src="docs/readme-assets/screenshots/threshold-impact.png" width="100%" alt="阈值从 35 倍改到 40 倍后，恒瑞医药进入名单">
</p>

| 筛选条件 | 首次运行 | 调整后 |
| :--- | :--- | :--- |
| 营业收入同比 | ≥ 5% | ≥ 5% |
| 滚动市盈率 | > 0 倍，且 ≤ 35 倍 | > 0 倍，且 **≤ 40 倍** |
| **筛选结果** | **入选 3** · 排除 9 · 无法判定 0 | **入选 4** · 排除 8 · 无法判定 0 |
| **入选名单** | 招商银行、工商银行、宁德时代 | **新增恒瑞医药** · 移出 0 只 |

点击 **恒瑞医药** 或该行的 **查看依据**，可以核对每条条件和数据来源：

| 筛选依据 · 恒瑞医药 `600276.SH` | 实际值 | 数据时点 | 判定 |
| :--- | ---: | :--- | :--- |
| 营业收入同比 ≥ 5% | 5.26% | 2026-09-30 财报期末 | 两次均通过 |
| 滚动市盈率 > 0 倍 | 36.51349629 倍 | 2026-11-27 收盘 | 两次均通过 |
| 滚动市盈率上限 35 → 40 倍 | 36.51349629 倍 | 2026-11-27 收盘 | **未通过 → 通过** |

详情保留参与比较的完整精度，并可展开原始字段与计算输入。恒瑞医药的营收同比取自三季报，滚动市盈率由收盘价、普通股股数和滚动归母净利润计算。 [快照原始字段](data/snapshot.json) · [计算口径](data/SOURCES.md#字段定义) · [实际数据复验](docs/TESTING.md#实际数据复验)

## 从一句话到一组条件

<p align="center">
  <img src="docs/readme-assets/workflow.svg" width="100%" alt="主链路：说出想法 → 确认口径 → 编辑条件 → 确定性筛选 → 核对证据">
</p>

在 **选股意图** 中输入「经营改善、估值合理、走势相对稳定」，点击 **解析意图**。下面四张截图来自这次真实运行。

<table>
  <tr>
    <td width="50%" valign="top">
      <b>① 确认口径</b><br>
      <sub>三个模糊表达各给出 2–3 个可量化方案。系统不替用户决定“估值合理”是 20 倍还是 30 倍。</sub><br><br>
      <img src="docs/readme-assets/screenshots/clarify.png" alt="三个模糊表达分别给出可选口径">
    </td>
    <td width="50%" valign="top">
      <b>② 编辑条件</b><br>
      <sub>选定口径后生成 5 条条件，指标、比较符、阈值都能改，单位跟着指标走。</sub><br><br>
      <img src="docs/readme-assets/screenshots/conditions.png" alt="生成的 5 条可编辑筛选条件">
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <b>③ 查看结果</b><br>
      <sub>12 只样本中 3 只入选、9 只排除。结果上方说明这份名单和上一次筛选相比有什么变化。</sub><br><br>
      <img src="docs/readme-assets/screenshots/results.png" alt="筛选结果：入选、排除、无法判定三栏">
    </td>
    <td width="50%" valign="top">
      <b>④ 核对证据</b><br>
      <sub>点开任意一只股票，可以看到每条规则用到的字段值、数据时点、原文页码、公开日期和来源链接。</sub><br><br>
      <img src="docs/readme-assets/screenshots/evidence.png" alt="招商银行逐条规则的证据卡片">
    </td>
  </tr>
</table>

还可以试试这几句：

| 试试这句 | 工作台会显示什么 |
| :--- | :--- |
| 营收同比大于 5% 且只看银行股 | 招商银行（5.34%）和工商银行（8.74%）入选。宁德时代营收同比 56.19%，行业标签为电池，因此排除。 |
| 近 20 日平均振幅不超过 10% | 10 只入选。比亚迪和宁德时代因两家来源的当日最高价不一致，显示**无法判定**，可查看冲突来源。 |
| 市盈率大于 20 倍且不超过 20 倍 | 两个条件没有交集，页面在运行前指出冲突。 |

筛选后可以勾选股票，在 **对比股票** 中并排查看指标。点击 **保存策略** 可留存条件，也可 **转为监控**，之后手动检查，页面会记录检查时的快照日期和版本。策略与监控记录存放在当前浏览器。

<p align="center">
  <img src="docs/readme-assets/screenshots/compare.png" width="70%" alt="两只股票的指标并排对比">
</p>

## 大模型辅助

内置解析识别不了的说法，可以交给大模型再试一次。大模型只负责“听懂”，不参与计算：它返回原句里的片段和语义类别，或者从引擎已经核对过的证据里挑出相关条目。阈值、数值、日期和判定始终来自筛选引擎，模型给出的口径也要用户点选才会生效。

**线上演示没有启用这项功能。** 要使用它，请按[启用服务端模型](#启用服务端模型)在本地或自己的服务器上配置 OpenAI、Claude、DeepSeek 或豆包任一家的密钥。

<table>
  <tr>
    <td colspan="2" valign="top">
      <b>选择模型</b><br>
      <sub>页面顶部选择模型后，服务端先发一次验证请求，通过检测的才列为可用。随时可以切回内置解析，已有的条件和结果不受影响。</sub><br><br>
      <img src="docs/readme-assets/screenshots/ai-model.png" alt="模型选择栏：所选模型已通过连接检测">
    </td>
  </tr>
  <tr>
    <td colspan="2" valign="top">
      <b>听懂内置解析识别不了的说法</b><br>
      <sub>输入「营收同比超过 5%，股价每天走得不那么颠簸」，点 <b>用 AI 辅助解析</b>。明确的营收条件直接进入条件区；“不那么颠簸”被识别为走势稳定，程序给出波动率和振幅两类口径，由用户选择。</sub><br><br>
      <img src="docs/readme-assets/screenshots/ai-intent.png" alt="AI 辅助解析：保留营收条件，并为模糊短语给出波动率口径">
    </td>
  </tr>
  <tr>
    <td colspan="2" valign="top">
      <b>解读一只股票的依据</b><br>
      <sub>在 <b>查看依据</b> 中点 <b>用 AI 解读筛选依据</b>，先列出决定结论的那条规则。恒瑞医药被排除，是因为滚动市盈率 36.51 倍超过了 35 倍上限。</sub><br><br>
      <img src="docs/readme-assets/screenshots/ai-stock.png" width="75%" alt="恒瑞医药的 AI 解读：市盈率未通过">
    </td>
  </tr>
</table>

<sub>以上三张截图使用本地模拟模型生成，没有调用外部服务。模拟模型只做与真实模型相同的选择（语义类别或证据条目），画面上的文字都由程序根据数据快照生成。调用超时、拒答或返回无效内容时，工作台会提示并回退到内置解析或引擎整理的证据。</sub>

## 出问题时，不假装正常

金融筛选最怕的是缺了数据还给出“通过”。择股把下面三种情况都放在明处：

<table>
  <tr>
    <td width="33%" valign="top">
      <b>条件自相矛盾</b><br>
      <sub>“市盈率高于 30 倍，市盈率低于 20 倍”在执行前就被指出，不会返回一个空名单让人猜原因。</sub><br><br>
      <img src="docs/readme-assets/screenshots/conflict.png" alt="条件冲突提示">
    </td>
    <td width="33%" valign="top">
      <b>数据来源冲突</b><br>
      <sub>比亚迪 11-27 的最高价在两个行情源之间相差超过 0.01 元，振幅条件显示“无法判定”并给出原因，不默认通过。</sub><br><br>
      <img src="docs/readme-assets/screenshots/unknown-evidence.png" alt="比亚迪振幅因数据源冲突显示无法判定">
    </td>
    <td width="33%" valign="top">
      <b>越过合规边界</b><br>
      <sub>“明天必涨”“帮我买入”这类请求在解析入口就停下，并提示改写成可以用历史数据检验的条件。</sub><br><br>
      <img src="docs/readme-assets/screenshots/compliance.png" alt="预测与买卖指令被拦截">
    </td>
  </tr>
</table>

每只股票最终落在三种状态之一：

| 状态 | 含义 |
| --- | --- |
| 入选 | 全部条件都有可用数据且都满足 |
| 排除 | 至少一条条件已知不满足（即使其他条件缺数据，也能确定排除） |
| 无法判定 | 没有已知不满足的条件，但有条件因缺失、过期、来源冲突、单位不符或依赖来源失败而无法计算 |

## 产品选择

几个关键取舍，以及背后的理由：

- **模糊词不自动填阈值。** “估值合理”可以是 PE ≤ 20，也可以是 PB ≤ 3。自动填一个数等于替用户改了意图，所以这里只给候选口径，由用户点选或跳过。明确写出的数值条件（“市盈率低于 20 倍”）则直接进入条件区。
- **“无法判定”单独成一类。** 把缺数据的股票并进“排除”会掩盖数据问题，并进“入选”更危险。单独列出来，用户才知道哪些结论还不能下。
- **阈值影响只在同一份快照上比较。** 如果数据和条件同时变了，名单的变化就说不清是哪个造成的。工作台只在数据版本（SHA-256 指纹）相同时解释阈值变化，监控复查则明确标注数据日期和版本。
- **大模型只“听懂”和“挑证据”，不算数。** 让模型直接给出阈值或结论，结果无法复核，还可能编出数字。所以模型只返回原句片段、语义类别或证据 ID，程序逐项校验后才使用；明确写出的条件按原句提取，不经过模型。不配置模型时，产品照样完整可用。
- **同一套筛选代码支持两种运行环境。** 本地使用 Python WSGI 服务，公开网页在浏览器 Web Worker 中使用 Pyodide 0.29.3。配置可选的模型服务后，网页会在用户点击时发出辅助请求。

## AI、筛选引擎与数据的职责边界

<p align="center">
  <img src="docs/readme-assets/architecture.svg" width="100%" alt="职责边界：合规检查后，规则解析生成明确条件；内置分类器或可选大模型只产出待确认口径；筛选引擎依据数据快照计算；可选的证据解读只挑选引擎已有的证据">
</p>

| 环节 | 输入与产出 |
| --- | --- |
| 内置意图模型<br><sub>`stocklens/intent_model.py`</sub> | 用中文字符 n-gram 对标注短语做相似度匹配，必要时弃权。匹配分数表示文本相似度。 |
| LLM 意图代理<br><sub>`stocklens/llm.py`</sub> | 可选。接收合规检查后仍待澄清的片段，返回原句片段、类别、方向与用户给出的时间窗。 |
| 规则解析与分类校验<br><sub>`stocklens/intent.py`</sub> | 提取明确的指标、比较符、数值和单位。核对模型返回的片段与语义，再将可用标签映射到待用户确认的口径。检查冲突、未覆盖范围和合规边界。 |
| 筛选引擎<br><sub>`stocklens/engine.py`</sub> | 在同一份快照上逐股计算 AND 条件。每条规则输出值、阈值、判定与原因，并核对单位、数据时效及派生指标依赖的来源。 |
| LLM 证据代理<br><sub>`stocklens/llm.py`</sub> | 可选。使用独立提示词，从服务端重算后提供的证据中选择已有 ID。工作台用这些 ID 显示已验证的摘要。 |
| 数据快照<br><sub>`data/snapshot.json`</sub> | 提供历史字段原值、单位、统计窗口、交易日、报告期、披露日和来源链接。 |

## 支持的筛选条件

| 指标 | 单位 | 口径 |
| --- | --- | --- |
| 营业收入同比 | % | 2026 年 1–9 月对上年同期，取自三季报 |
| 归母净利润同比 | % | 2026 年 1–9 月对上年同期，取自三季报 |
| 滚动市盈率 | 倍 | 估算总市值 ÷ TTM 归母净利润，净利润非正时显示不适用 |
| 市净率 | 倍 | 估算总市值 ÷ 9 月末归母权益 |
| 净资产收益率 | % | 1–9 月加权平均，非年化 |
| 总市值 | 亿元 | 11-27 A 股收盘价 × 9 月末总股本 |
| 近 20 日波动率 | % | 20 个日收益率的样本标准差，未年化 |
| 近 20 日涨跌幅 | % | 11-27 收盘价对 10-30 收盘价 |
| 近 20 日平均振幅 | % | 每日（最高 − 最低）÷ 前一日收盘，取平均 |
| 行业 | 类别 | 项目按核心业务给出的演示标签 |

完整公式、原文页码和复算方法见 [数据口径](data/SOURCES.md)。

**暂不支持、会明确提示的：** 扣非净利润、股息率、市销率、换手率、成交量 / 成交额、资金流向、毛利率 / 净利率、负债率、现金流、最大回撤、指数成分（如沪深 300）、连续多期财报条件、OR 逻辑，以及“不等于”。

## 数据

| 项目 | 说明 |
| --- | --- |
| 快照交易日 | 2026-11-27（北京时间）收盘，2026-11-29 整理与交叉核对 |
| 股票范围 | 12 只沪深 A 股，覆盖银行、保险、家电、白酒、电池、汽车、通信运营、公用事业、光伏、医药 |
| 财务数据 | 巨潮资讯、深交所披露的 2026 年三季报和 2025 年年报（合并口径），每个来源记录公开日期 |
| 行情数据 | Stock Analysis 不复权日线（10-30 至 11-27），每只股票的 21 个收盘价都用第二个公开页面（老财富或 Investing.com）核对 |
| 时效规则 | 行情时点须与快照日相同；财报期末距快照日不超过 183 天，且快照日前已披露 |

**关于扶摇和 iFinD：** 扶摇 API 需要用同花顺账号签发 `X-api-key`，iFinD MCP 需要授权连接，本次开发环境两者都没有可用凭据，所以演示使用可以逐项追溯的公开来源。网页的“数据口径”弹窗会标明数据模式和授权状态。部分公开行情的再发布许可仍待确认。

## 快速开始

基础模式使用 Python 3.11+ 标准库，直接启动即可。

```sh
git clone https://github.com/ChiPENG1003/stocklens-cn.git
cd stocklens-cn
python3 -m stocklens.server
```

打开 <http://127.0.0.1:4173/> 即可使用。

### 环境变量

| 变量 | 默认值 | 作用 |
| --- | --- | --- |
| `HOST` | `127.0.0.1` | 本地服务监听地址 |
| `PORT` | `4173` | 本地服务端口 |
| `STOCKLENS_SNAPSHOT` | `data/snapshot.json` | 指定你持有授权的同格式快照文件。会经过同一套来源与口径校验，只对本地服务生效 |
| `STOCKLENS_LLM_ALLOWED_ORIGIN` | 未设置 | 允许跨域访问模型辅助接口的单个网页来源，例如 `https://chipeng1003.github.io` |

指定其他快照的启动方式如下。

```sh
STOCKLENS_SNAPSHOT=/path/to/snapshot.json python3 -m stocklens.server
```

### 启用服务端模型

仓库只提交空值模板 [`.env.example`](.env.example)。把它复制为 `.env`，只填写准备使用的服务；部署到服务器时，把密钥放进平台的 Secrets 或环境变量。

```sh
cp -n .env.example .env
chmod 600 .env
```

`.env` 和 `.env.local` 都已被 Git 忽略，不会被提交。需要临时覆盖时可以再建一个 `.env.local`。读取顺序为：进程环境变量 > `.env.local` > `.env`，前者留空时会继续使用后者的值。请不要把密钥写进 `.env.example`：GitHub Pages 会公开发布仓库根目录的文件，测试也会检查这份模板是否保持空值。

| 页面选项 | 本地配置项 | 服务端接口 |
| --- | --- | --- |
| ChatGPT（OpenAI） | `OPENAI_API_KEY` | Responses `POST /v1/responses` |
| Claude（Anthropic） | `ANTHROPIC_API_KEY` | Messages `POST /v1/messages` |
| DeepSeek | `DEEPSEEK_API_KEY` | Responses `POST /responses` |
| 豆包（火山方舟） | `ARK_API_KEY` | Chat Completions `POST /api/v3/chat/completions` |

要指定各供应商的模型，可在私有配置中分别使用 `STOCKLENS_OPENAI_MODEL`、`STOCKLENS_CLAUDE_MODEL`、`STOCKLENS_DEEPSEEK_MODEL`、`STOCKLENS_DOUBAO_MODEL`。其中方舟可按账号已开通的模型或推理接入点填写 ID。服务端 API 未指定 `modelId` 时，兼容配置使用 `STOCKLENS_LLM_PROVIDER` 和 `STOCKLENS_LLM_MODEL`。

保存后启动或重启 `python3 -m stocklens.server`，再打开 <http://127.0.0.1:4173/>。Python 服务从仓库根目录读取 `.env.local` 和 `.env`，平台注入的同名配置优先。页面默认使用 **内置解析**。选中在线模型时，服务器用配置的凭据发起一次验证请求。页面显示 **尚未配置**、**待检测**、**可用**或**不可用**，并在 **当前可用模型** 中列出内置解析和通过检测的模型。可以用 **重新检测** 查询当前模型的状态，后端会短时缓存检测结果。若所选模型不可用，后端还会检查已配置的候选模型，供用户另选。

模型可用后，可以用同一选择运行 **用 AI 辅助解析** 和 **用 AI 解读筛选依据**。**解析意图** 始终使用内置解析。切换模型时，现有筛选条件和结果继续保留。模型调用超时、拒答或返回无效内容时，工作台提示回退，并使用内置解析或筛选引擎整理的证据。

GitHub Pages 默认在浏览器中运行内置解析。要启用相同的在线模型选项，把 Python 服务部署到 HTTPS 地址，并将供应商密钥放到部署平台的 Secrets。设置 `STOCKLENS_LLM_ALLOWED_ORIGIN` 为 Pages 的准确来源，在发布的 `index.html` 中把 `stocklens-llm-api-base` 的 `content` 填为后端服务基地址，例如 `https://stocklens.example.com`。页面向该服务的 `/api/workbench` 请求模型目录，双方使用同一份数据快照。

### 接口

工作台通过 `POST /api/workbench` 发送操作名 `method` 和参数 `payload`。本地确认配置和试跑方式如下。

```sh
curl -sS http://127.0.0.1:4173/api/workbench \
  -H 'Content-Type: application/json' -d '{"method":"capabilities"}'
```

| 操作 | 用法 |
| --- | --- |
| `capabilities`、`initialize` | 返回 `llmModels` 和 `llmAvailable`。初始化同时返回工作台数据。 |
| `checkModel` | 在 `payload.modelId` 传入从 `llmModels` 取得的模型标识，发起该服务的可用性探测。返回 `selected` 和更新后的 `llmModels`。 |
| `parseIntent` | `payload.text` 为选股意图，传入 `useLLM: true` 和 `modelId` 请求指定模型辅助解析。返回的 `intentMode` 记录本次采用的模式。 |
| `explainEvidence` | 传入 `question`、已运行的 `conditions`、`snapshotId` 和 `modelId`。逐股解释传 `stockId`，比较两次筛选传 `previousConditions`。返回 `mode`、`explanation` 和已验证的 `facts`。 |
| `refresh`、`runScreen`、`checkMonitor` | 重读快照、运行筛选与复查监控。 |

### 测试与构建

```sh
python3 -m unittest discover -s tests -v   # 主链路与模型接口回归测试
python3 scripts/build.py                   # 生成静态站点到 dist/
python3 scripts/build.py --bootstrap-only  # 只更新首页预计算示例 data/bootstrap.json
```

公开网页（GitHub Pages）先显示构建时预计算的示例，同时在后台加载 Pyodide；首次加载需要访问 jsDelivr。JavaScript 只负责表单、渲染、对比和浏览器本地保存，意图解析和筛选都由 Python 执行。

## 项目结构

```text
stocklens-cn/
├── .env.example              # 密钥配置项的空值模板（复制为 .env 使用）
├── index.html                # 工作台页面
├── src/
│   ├── app.js                # 界面交互、渲染、对比、本地保存
│   ├── runtime.js            # 选择运行方式：本地 API 或浏览器 Worker
│   ├── python-worker.js      # 在 Web Worker 中运行 Pyodide
│   └── styles.css
├── stocklens/
│   ├── intent_model.py       # 中文意图分类模型（AI）
│   ├── intent.py             # 规则解析、语义映射、合规检查、条件校验
│   ├── llm.py                # 供应商协议、服务端提示词与响应校验
│   ├── model_registry.py     # 模型目录、配置选择与可用性探测
│   ├── assistance.py         # 组织待澄清片段与已验证证据
│   ├── engine.py             # 确定性筛选引擎与证据生成
│   ├── workbench.py          # 本地与浏览器共用的业务入口
│   └── server.py             # 本地 WSGI 服务
├── data/
│   ├── snapshot.json         # 2026-11-27 数据快照
│   ├── bootstrap.json        # 首页预计算示例
│   └── SOURCES.md            # 数据来源、字段口径与复算方法
├── tests/                    # 单元、主链路及模型接口测试
├── scripts/
│   ├── build.py              # 静态站点构建
│   └── mlp_feasibility.py    # MLP 分类器可行性实验（仅开发时使用）
└── docs/
    ├── TESTING.md            # 测试说明
    └── AI-VERIFICATION.md    # AI 使用与验证记录
```

## 测试

86 项自动化测试覆盖主链路、模型协议、回退行为、数据异常、合规边界和密钥模板安全。模型协议测试使用模拟传输，配置自己的服务端密钥后可进行实际服务验收。

| 测试文件 | 覆盖内容 |
| --- | --- |
| `test_intent.py` | 澄清、条件结构化、单位、取值冲突、未覆盖范围、OR 语义、合规拦截 |
| `test_intent_model.py` | 独立释义样本、弃权边界、分类输出约束 |
| `test_llm_provider.py`、`test_llm_intent.py` | 模型请求、片段校验、受支持口径、无效响应 |
| `test_model_registry.py` | 多家模型的配置读取与优先级、可用性探测、缓存与候选模型 |
| `test_repository.py` | 提交的密钥模板保持空值，本地密钥文件被 Git 忽略 |
| `test_engine.py` | 比较符边界、时点、单位、缺失、过期、依赖来源失败、阈值变化 |
| `test_runtime.py` | 本地 API、模型启用与回退、证据重算、跨域来源、快照版本和名单差异 |
| `test_snapshot.py` | 来源与可用日期、估值和走势复算、冲突字段 |
| `test_workflow.py` | 真实快照上确认意图后筛选、阈值影响、判定精度、无法判定 |

浏览器手动复核步骤、真实数据复算（以美的集团为例）和异常场景见 [测试说明](docs/TESTING.md)。

## 已知边界与未做事项

- **样本规模：** 只覆盖 12 只股票的单期截面数据，不是全市场，也不是实时行情。
- **回测：** 没有实现。当前只有一个历史截面，做不了点时（point-in-time）回测；现阶段只能比较同一份快照上条件变化带来的名单差异。
- **监控：** 需要打开页面手动复查，没有后台定时任务和提醒。
- **保存：** 策略和监控任务存在当前浏览器里，不能跨设备同步。
- **条件逻辑：** 只支持 AND。输入 OR 会提示暂不支持，不会悄悄改成 AND 执行。
- **意图模型：** 训练语料 155 条。在另写的 24 条释义测试中，16 条分类正确、8 条弃权、0 条误分类；12 条边界短语全部弃权。测试短语也是项目自己写的，结果只代表这组测试集。
- **数据接入：** 扶摇和 iFinD 尚未接入（原因见“数据”一节）。部分公开行情的再发布许可待确认。
- **大模型辅助：** 线上演示没有接入模型服务，需要自行部署并配置密钥。自动化测试使用模拟传输，仓库中还没有四家服务真实请求的联测记录。模型只覆盖 8 类语义（估值、增长、盈利、波动、振幅、动量、ROE、规模）；同一句话多次请求，模型的识别结果可能不同，但最终条件都要用户确认，筛选本身可复现。
- **转折连词：** 内置解析暂不能在“但 / 不过”处拆分句子。例如“市盈率低于20倍但波动别太大”会整句进入待确认，明确的市盈率条件不会自动生成。改用逗号分隔（“市盈率低于20倍，波动别太大”）后，市盈率条件会正常生成，内置解析识别不了的“波动别太大”也会明确提示，而不是被忽略。
- **可能的改进：用 MLP 修正内置分类器（已验证可行，未上线）。** 用同样的 155 条短语和同样的特征训练一个小型神经网络（单隐层 MLP），在项目原有的 24 条释义测试中答对 18–24 条（10 个随机种子，中位数 20；现有模型 16 条），没有错误分类。代价是边界短语的弃权从 12/12 降到 10–11/12，例如“股价最近走得稳一点 也偏好大盘股”这类一句两意的说法会被判为单一意图。训练只在开发时使用 scikit-learn，导出的权重约 380 KB，可以用纯 Python 推理，运行时仍只需标准库。上线前需要扩充标注数据、补强多意图拆分和合规拦截。方法、完整结果和前提条件见 [AI 使用与验证记录](docs/AI-VERIFICATION.md#可能的改进用-mlp-修正意图分类器)，复现命令为 `python3 scripts/mlp_feasibility.py`。

## AI 使用

**产品运行时：** 内置中文意图分类器始终可用；可选接入 OpenAI、Claude、DeepSeek 或豆包，执行“语义识别”和“证据选择”两套提示词，模型输出都要经过程序校验（见[运行时的两套模型提示词](docs/AI-VERIFICATION.md#运行时的两套模型提示词)）。

**开发过程：** 使用 OpenAI Codex 辅助界面和功能实现、编写分类训练短语、设计测试与迁移 Python；使用 Claude 通读项目、复核文档中的数字、截取产品截图、重做网页样式并整理这份 README。人工复核后修正过的具体问题包括：行业条件被解析器遗漏、派生市盈率在年报来源失效后仍判定通过、接近阈值的数字在详情中被舍入成相同文本。完整记录见 [AI 使用与验证记录](docs/AI-VERIFICATION.md)。

---

<sub>仅供研究与产品演示。筛选结果只表示指定条件在对应数据时点的匹配情况，不构成投资建议，也不预测涨跌或承诺收益。</sub>
