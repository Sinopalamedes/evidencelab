# CLI、契约与任务接口 v0.1

契约语义唯一权威为项目集合根 AGENTS.md 的 `experiment-evidence/v1`。本实现 Pydantic 模型在 `src/evidencelab/contracts.py`，`evidencelab schema` 导出机器 JSON Schema；不要自行改 schema_version 绕过校验。

## 输入/输出

| 命令 | 参数 | 输出 |
|---|---|---|
| import | package；全局 --workspace | ImportResult：state、manifest/hash、errors/gaps、package_id、快照root |
| compare | packages+ | ComparisonResult：unique_runs、去重数、outcomes、differences、unknowns、条件可比标志 |
| diagnose | packages+；--question；--max-steps；--wall-seconds；--queue | 任务ID、状态、预算/原输入路径、已完成节点名 |
| status | task_id | 持久化任务状态与节点摘要 |
| resume | task_id；可选 --max-steps/--wall-seconds/--packages+ | 从实际checkpoint恢复；仅验证节点前允许替换缺失输入 |
| cancel | task_id | 协作取消，终态不覆盖 |
| report | task_id | diagnosis-report/v1，重新校验报告hash/输入/hash/定位 |
| adapt-history | root；--output | 历史旁置包路径、outcomes、未解析记录 |
| schema | 无 | JSON Schema |

全局 `--workspace` 放子命令之前。stdout 单一JSON；0=正常命令或诊断完成，2=等待/预算耗尽/取消/证据不足/任务失败，1=参数或操作错误。completed 不表示生产成功。无效 task_id/未知任务、identity_conflict、input_output_overlap、unverified_package、report_corrupt 等可定位错误通过 `error.code` 输出，不打印凭据或原始文档异常正文。

0.1.1统一create/resume预算校验，无效步数或墙钟预算返回invalid_budget。恢复参数在任务锁内更新，同任务竞争返回task_busy，任务预算保持原值。干净环境和构建复现入口见[基线运行手册](baseline.md)。

`Manifest` 必须包含运行/实验身份、source/environment/inputs/timing/execution/artifacts/integrity/metrics/lifecycle。未知字段不得当已测值；hash未知允许解析，但不允许verified导入。record_kind 是适配层来源标记。Artifact需包内相对路径、role、sha256（未知null）、locator_kind，可带format/size_bytes。`format=carla-p1-json/v1` 启用已核对字段适配器。生产终态枚举独立于 complete/partial/unknown 及 verified/incomplete/invalid 导入状态。

## 状态与恢复

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running
    running --> waiting_input: 缺失或不可信输入
    running --> budget_exhausted: 节点/墙钟预算
    waiting_input --> running: resume
    budget_exhausted --> running: resume并增加预算
    running --> completed
    running --> insufficient_evidence
    running --> failed
    queued --> cancelled
    running --> cancelled
    waiting_input --> cancelled
    budget_exhausted --> cancelled
```

SQLite `imports.sqlite` 按project/run防冲突；`tasks.sqlite` 保存任务/预算/每节点输出；`checkpoints.sqlite` 为实际LangGraph SqliteSaver。`packages/<manifest-sha256>` 为只读语义快照（磁盘改动会检测）。每个任务有OS文件锁，进程退出释放；新进程 resume 可续接checkpoint。每节点事件按task/node幂等记录；报告用临时文件+replace发布，并保存JSON/Markdown哈希回执。无运行器自动重试或后台守护；进程被强杀时可保留running，以resume恢复。

恢复/回滚：保留整个workspace以保留任务和快照；需要干净重跑则使用新的workspace，不覆盖生产输入。升级依赖需新锁文件及回放，当前内部SQLite为v0.1本地结构，未提供跨版本自动迁移。

## 案例记录

工作区 `cases.json` 是显式本地JSON数组，每条包含 case_id、reviewed=true、experiment_id、model、controller、text、evidence_sha256。同证据hash去重，本次任何experiment_id均排除；未知模型/控制器拒绝检索。调用方可进一步设置版本/config等精确身份过滤。当前没有人工审核生产语料，也不把两例回放标签冒称训练集。BM25为关联排序，不是诊断置信度。

## Python入口

`inspect_package(Path)->dict`，`import_package(Path, Path)->dict`；`analyze_package(Path)->ToolResult`，`compare_packages(list[Path])->ComparisonResult`；`Service(Path).create(roots, question, max_steps=10, wall_seconds=120)` 创建任务；`run/resume/status/cancel/report(task_id)` 操作任务。结构与CLI输出一致，Python status 中 events 保留完整节点输出。

StateGraph 顺序：validate → metrics → compare → retrieve → diagnose → publish。缺输入及预算使用真实 `interrupt`，恢复使用 `Command(resume=...)`。metrics 调用真实LangChain结构化工具。规则基线没有模型token消耗；模型/提示字段为null，不用替身成绩冒充模型评测。

官方API参考：[SqliteSaver](https://reference.langchain.com/python/langgraph.checkpoint.sqlite)、[LangChain tool](https://reference.langchain.com/python/langchain-core/tools/convert/tool)。已按实际安装版本的本地签名与测试核验。
