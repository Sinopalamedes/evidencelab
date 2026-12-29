# EvidenceLab 软件验收记录

## 0.1.1 稳定、可控、可复现基线

2026-11-18按用户优先级收敛软件基线。统一验收覆盖41项测试、ruff、两次wheel字节一致性、锁文件带hash导出、新venv离线安装、普通CLI入口、预算/恢复/取消、重复结构化报告与源码包指纹。验收脚本保留32项检查及日志，运行入口见[基线手册](baseline.md)，实际结果在artifacts/baseline-0.1.1/baseline.json。

本轮修复恢复参数更新早于加锁、Windows竞争读取锁文件、无效/超大预算等控制边界。增加实际工具节点内强制终止子进程再恢复的回归。验收工具补齐超时日志，源码包与指纹清单使用同一字节快照。

新鲜只读审查未复现Important/Critical问题，提出的三个小边界均已处理，预算及超时回归红→绿。0.1.1历史回放保留177次运行，19项固定断言通过。当前验证环境为本机Windows/Python3.12.9与已有公开依赖缓存，干净安装采用新venv。

## 0.1.0 MVP 历史验收

2026-11-18，Windows、Python3.12.9。本记录是Agent执行的工程验证，人工最终验收/金标准尚未代签。

## 范围与当前结果

初版已实现：严格Manifest/路径/大小/hash检查、只读快照与重复身份保护、两个真实历史族旁置适配、确定性指标与可比性分析、实际LangChain工具/StateGraph/SqliteSaver、interrupt与跨进程恢复、节点/墙钟预算、协作取消、BM25审核过滤及同族隔离、引用复验、原子JSON/Markdown报告、9个CLI命令。

| 检查 | 实测结果 |
|---|---|
| unittest | 37项通过；含CLI子进程、跨进程checkpoint恢复、预算/补充输入、运行中取消、输入/输出篡改 |
| ruff | src/tools/tests通过 |
| 历史固定回归 | 19项断言全部通过；不是独立人工金标准或泛化评估 |
| 输入只读 | 177次原始运行及批次JSON读取前后hash一致；未执行兄弟源码或新仿真 |
| 独立审查 | 1次新鲜只读代码审查，4项Important全部复现并修复；无延期Minor |

完整本地产物：`artifacts/acceptance-20261118-final/replay.json`、`verification.json`、两族的 `metrics.json/summary.json`、`adapted/` 和 `workspace/`（SQLite、快照及13份任务报告）。这些含本机路径的运行产物保持本地并忽略入Git。可审查摘要见同目录 [acceptance-summary.json](acceptance-summary.json)；机器schema见 [experiment-evidence.schema.json](experiment-evidence.schema.json)。

## 真实回放

| 历史族 | 原始运行 | 生产终态（分批次保留） | 指标可重算 |
|---|---:|---|---:|
| carla-validation-20261108 | 25 | 16成功、9超时 | 25 |
| carla-terminal-20261109 | 152 | 108成功、38失败、6超时 | 122；另30证据不足 |

上述合计不是统一实验成功率。纵向正式brake-regression-01为6/9通过，先导brake-probe-01为1次单独记录。原expanded-01/reverse-slow-1重算：5～55s、制动>0且初速>0.2m/s，i→i+1共59对，平均请求−0.2950186222m/s²，下一周期平均响应−5.2945788877m/s²，59次下一速度均<0.05m/s；复现原报告数值。

终点mpc-final、stanley-final各15次SOLVER_FAILED全部保留，因数值null不能完整重算，各报告为insufficient_evidence，未填0或称通过。stanley-01/02各12成功、3超时，未被最终verified批次覆盖；mpc-verified/stanley-verified各15成功。批次间场景/配置/源码差异和未知显式输出，不把候选局部改善升级为全局修复。

## 审查修复与设计裁决

- 回放顶层输出与任意输入相互包含时，在任何写入前拒绝；覆盖历史summary的回归红→绿。
- 输出祖先/文件统一拒绝symlink/Junction，覆盖reports/packages/locks；Windows Junction实测红→绿。
- raw顶层数组、缺status/reason、非法嵌套结构转为证据缺口，不能产生不可发布的正常分析。
- 稳定范数/均值及派生有限性验证，极大有限值/极小正时间差不发布inf/NaN。
- 补输入=工作区的初始化只读保护、清单/raw终态冲突保护和工具中途取消丢弃迟到结果。

裁决：项目根无Git，采用新独立目录隔离，不初始化Git、不伪造提交/工作树。若需版本发布，应将新目录及文档纳入用户选定仓库。采用规则诊断使本轮可离线复现；其代价是尚未验证真实模型的诊断收益。默认BM25语料为空，避免把未经审核历史结论作为独立佐证；其代价是暂未证明真实检索质量。墙钟为节点间协作预算，不承诺强制抢占正在计算的节点。

## 复现

在development/evidencelab执行：

```powershell
uv sync --locked --python 3.12
$env:PYTHONUTF8='1'
uv run --locked python -m unittest discover -s tests -v
uv run --locked ruff check src tools tests
$reports='D:\CyberLeo\project-hub\projects\02-autoware-carla-mpc\development\vehicle-execution\reports'
uv run --locked python tools/replay_history.py "$reports\carla-validation-20261108" "$reports\carla-terminal-20261109" --output artifacts/acceptance-20261118-final
uv run --locked python tools/verify_replay.py artifacts/acceptance-20261118-final
```

安装精确版本保存在uv.lock；关键版本：LangGraph1.2.22、LangChain-core1.8.1、langgraph-checkpoint-sqlite3.1.3、Pydantic2.14.3、rank-bm25 0.2.2。首次联网安装已在本机完成；当前测试/回放不调用模型、不下载权重。

## 尚未完成

真实模型推理与同模型对照、人工审核案例语料/金标准、生产新导出包联合验收、04/05案例、微调、UI/API、并发服务压测及SQLite跨版本迁移均未验收。W4/upstream未改动且未重跑其测试。历史缺UTC/退出码/种子/dirty/丢样计数等元数据，partial状态保留。MVP完成不代表S0—S8全部完成。
