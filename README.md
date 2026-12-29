# EvidenceLab

面向仿真实验的只读证据诊断工具：**先校验证据、确定性重算指标，再组织事实、未验证假设、反证、未知与下一步实验。**

[![报告阅读器预览](docs/preview.png)](https://sinopalamedes.github.io/evidencelab/)

**在线报告阅读器：** <https://sinopalamedes.github.io/evidencelab/>

当前页面展示 EvidenceLab 0.1.1 对两段真实 CARLA 运行生成的诊断报告，可切换事实、候选假设、反证与未知、下一步实验和引用索引。报告是既有产物；页面只做可视化，不重新执行诊断或仿真。

## 项目定位

EvidenceLab 读取显式给定的实验与对照证据包，回答“失败或退化可能在哪里、证据是什么、还缺什么、下一次该验证什么”。它不控制车辆、不修改控制参数、不替生产项目决定 Pass/Fail，也不自动执行建议。

工作原则：

- **先证据、后结论**：manifest、相对路径、大小、哈希、版本、身份与完整性先校验；输入冻结为只读快照。
- **确定性工具优先**：指标由固定版本工具重算，Agent 负责组织证据与表达，不替代规则或计算。
- **区分五种东西**：事实（observed）、未验证假设（unverified）、反证（counterevidence）、未知（unknowns）、下一步实验（只建议）。
- **允许证据不足**：缺失、损坏、未知版本或不可比时明确说明，不强行归因、不把未知折算为零。
- **可追溯**：报告中的事实与假设绑定 `path + JSON pointer + sha256 + manifest_sha256`。

## 本次报告阅读器

在线页面围绕任务 `4905f9c05c3a4968b10b65ff699fdcec` 展开：

- **事实**：两条独立运行，一条 `timed_out / EXECUTION_TIMEOUT`，一条 `succeeded / GOAL_VERIFIED`；重算指标与生产终态分别保留。
- **候选项**：制动响应强于请求，可能是执行映射／车辆动态失配；两条假设状态都是 `unverified`。
- **反证**：有效样本中 `solve_deadline_misses = 0`，不能把超时解释为求解器周期超限。
- **未知／不可比**：`final_state_or_reference_missing`；两条运行存在 10 项配置、路线或源码摘要差异，`causal_comparison = false`。
- **下一步**：分档制动指令、下一帧速度／加速度、轮速与档位；固定车型、起速、路线、控制周期与源码配置；独立重复并保留失败与离散程度。仅建议，需人工审查。
- **引用**：192 条可定位引用，可按运行筛选并查看 JSON Pointer 与哈希。

页面不执行控制，也不声称找到根因；当前诊断模式为 `deterministic_rules`、`model_calls = 0`、`human_review = pending`。

## 核心实现

```text
evidence packages
      │
      ▼
manifest / path / size / hash validation ──► read-only snapshot
                                                 │
                                                 ▼
                              deterministic metrics + comparability
                                                 │
                                                 ▼
                         actual LangGraph workflow + structured tools
                                                 │
                                                 ▼
                          SQLite checkpoint / interrupt / resume / cancel
                                                 │
                                                 ▼
                         facts · hypotheses · counterevidence · unknowns
                                                 │
                                                 ▼
                              JSON + Markdown report with citations
```

主要模块：

| 模块 | 职责 |
|---|---|
| `packages.py` | 证据包/manifest 校验、路径边界、哈希与只读快照 |
| `analysis.py` | 确定性指标、可比性与规则分析 |
| `legacy.py` | 显式 CARLA 历史报告旁置适配，不导入或运行兄弟源码 |
| `workflow.py` | LangGraph 工作流、预算、取消、跨进程恢复与 SQLite checkpoint |
| `reporting.py` | 原子 JSON/Markdown 报告、引用复验 |
| `retrieval.py` | 仅检索已审核、跨实验族且同模型/控制器的 BM25 案例；默认空语料 |
| `cli.py` | schema / import / compare / diagnose / status / report / resume / cancel 等入口 |

## 已验证的软件基线（0.1.1）

- **41 项 unittest** 与 Ruff、两次 wheel 字节一致性、锁文件导出、新 venv 离线安装、CLI 入口检查通过；
- **32 项统一基线检查** 及预算、取消、恢复、重复报告与源码指纹检查；
- **177 次真实历史运行**只读回放，19 项固定断言通过；原始字节与批次分母保留；
- 实际使用 `LangGraph`、`LangChain` 结构化工具、`SQLite` checkpoint、跨进程恢复、BM25 审核过滤与 citation 复验。

结果适用于报告所列的 Windows/Python 3.12 验证环境与固定输入，不代表所有环境或诊断准确率。

## 本地运行报告阅读器

**Windows：** 双击 `start-demo.bat`。  
**macOS / Linux：** 运行 `bash start-demo.sh`。  
**任何系统：** 直接用浏览器打开 [`docs/index.html`](docs/index.html)。

阅读器完全离线，无需安装 Python、LangGraph、SQLite 或任何依赖。

## 运行 EvidenceLab CLI

要求 Python 3.12，建议使用 `uv` 与锁定依赖。源码与说明位于 [`source/evidencelab`](source/evidencelab/)：

```powershell
cd source/evidencelab
uv sync --locked --python 3.12
$env:PYTHONUTF8 = '1'
uv run --locked python -m unittest discover -s tests -v
uv run --locked evidencelab --help
```

CLI 支持 `schema`、`import`、`compare`、`diagnose`、`status`、`report`、`resume`、`cancel` 与历史适配入口。所有命令向 stdout 输出 JSON；报告落在调用者指定的独立工作区。

## 数据来源

- 软件：EvidenceLab 0.1.1，Python 3.12.9 验证环境，`schema_version = diagnosis-report/v1`
- 真实报告任务：`4905f9c05c3a4968b10b65ff699fdcec`（`artifacts/demo-20261118-3c131940`）
- 输入运行：`e1b92159d9644365b47ea25ce218c237`、`6c50898baef44ac3ae1adb2898e145d1`
- 诊断模式：`deterministic_rules`；人类复核：`pending`；真实模型调用：`0`；BM25 检索案例：`0`
- 数据提取：将 `report.json` 的事实、假设、反证、未知、下一步实验与 192 条引用元数据取出用于交互阅读；不修改原始报告。原始报告保留在两个输入运行各自的工作区和生产项目中。

## 范围与局限

- 当前诊断是**规则基线**，真实模型推理与同模型对照、人工金标准、审核案例语料、微调、UI/API 服务与并发压测尚未完成。
- 新生产导出与 03 的联合验收尚未完成；历史回放不等于新的联合验收。
- 报告阅读器展示的是诊断流程的产物与边界，不构成对生产项目根因的最终结论。
- 检索默认没有审核案例；检索结果本身不是根因证据，也不自动加入训练。
- 本仓库不携带 `.venv`、`.uv-cache`、wheel、原始大体积 artifacts、模型或兄弟项目源码。需要完整实验资产时，请按 `source/evidencelab/README.md` 在本地创建独立工作区。

## 仓库结构

```text
docs/                         # GitHub Pages 报告阅读器（离线打开 docs/index.html 也可）
  index.html
  assets/app.css
  assets/app.js
  data/report-data.js         # 从真实诊断报告提取的只读展示数据
  preview.png
source/evidencelab/
  src/evidencelab/            # 校验、指标、LangGraph、报告、检索、CLI
  tests/                      # 41 项测试
  tools/                      # 基线验证与回放工具
  docs/                       # 验收、接口、数据字典、基线手册
  pyproject.toml
  uv.lock
README.md
```

## 相关项目边界

- 只读消费显式允许的证据包，不导入或运行其他工程的代码；不共享环境、数据库或生产目录。
- 不修改生产参数、不关问题、不启动其他项目、不发出控制命令；报告建议进入人工审查，新实验由生产项目既有受保护入口执行。
- 确定性计算与规则判断不由模型替代；当前诊断中真实模型调用为 0。

