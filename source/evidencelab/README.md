# EvidenceLab 0.1.1

仿真实验证据诊断 CLI 基线。只读导入显式证据包，确定性重算指标，通过实际 LangGraph 输出事实、未验证假设、反证、未知与下一实验。**当前诊断是规则基线，真实模型调用为0**；不是自动控制、参数优化或微调产品。

## 安装与检查

当前优先完成软件基线。统一离线验收、锁定安装、恢复与复原说明见[基线运行手册](docs/baseline.md)。

在本目录执行，Python 3.12；依赖安装到本项目 `.venv`，缓存 `.uv-cache`，精确版本见 `uv.lock`。首次 `uv sync` 需网络下载公开 Python 包，不下载模型。

```powershell
uv sync --locked --python 3.12
$env:PYTHONUTF8='1'
uv run --locked python -m unittest discover -s tests -v
uv run --locked ruff check src tools tests
uv run --locked evidencelab --help
uv run --locked --offline python tools/verify_baseline.py --output artifacts/baseline-0.1.1
```

## 使用

`<包根>` 指包含 manifest.json 的目录。输入与输出工作区必须互不包含；请将产物放在03项目自有目录。所有命令 stdout 输出 JSON。

```powershell
uv run --locked evidencelab schema
uv run --locked evidencelab --workspace artifacts/demo import <包根>
uv run --locked evidencelab --workspace artifacts/demo compare <包A> <包B>
uv run --locked evidencelab --workspace artifacts/demo diagnose <包A> <包B> --question '为什么超时或退化？'
# 从上一条JSON读取task_id，不把占位符当真实ID。
uv run --locked evidencelab --workspace artifacts/demo status <task_id>
uv run --locked evidencelab --workspace artifacts/demo report <task_id>
uv run --locked evidencelab --workspace artifacts/demo resume <task_id> --max-steps 10 --wall-seconds 120
uv run --locked evidencelab --workspace artifacts/demo cancel <task_id>
```

报告在 `artifacts/demo/reports/<task_id>/report.json` 和 `report.md`。`--queue` 只登记任务，使用 resume 执行；CLI不启动后台服务。预算按已完成节点数累计，默认10步/本次调用120秒；墙钟为节点间协作检查，不强制杀进程。取消可从另一终端执行，当前节点不接纳迟到结果。缺包/坏包进入 waiting_input，修正输入后恢复；通过验证后不再替换输入。已完成任务恢复不重算，篡改报告或输入快照会被检测。

## 历史适配与复现

只接受显式指定的 `carla-validation-20261108` 或 `carla-terminal-20261109` 报告根，扫描其一级批次内 JSON；不导入/运行兄弟源码。原始字节复制到03旁置包，身份缺失保留 unknown。`mpc-final` 等目录名不参与成功判定。

```powershell
$reports='D:\CyberLeo\project-hub\projects\02-autoware-carla-mpc\development\vehicle-execution\reports'
uv run --locked evidencelab adapt-history "$reports\carla-validation-20261108" --output artifacts/history
uv run --locked python tools/replay_history.py "$reports\carla-validation-20261108" "$reports\carla-terminal-20261109" --output artifacts/acceptance-20261118
uv run --locked python tools/verify_replay.py artifacts/acceptance-20261118
```

上述路径为本工作区实际已验证来源；其他机器需显式替换，不把兄弟项目路径写进运行依赖。适配结果 `adaptation.json` 的 packages 列出可用包根。回放保留各批次分母、源hash、指标、缺口和任务报告；产物在被忽略的 artifacts 内。输入限制：单文件32MiB、包128MiB、最多128项artifact、任务最多256个包。

## 边界

- 支持 experiment-evidence/v1 证据语义及显式 `carla-p1-json/v1` 指标适配；其他raw可导入但指标返回证据不足。
- 实际 LangGraph + LangChain结构化工具 + SQLite checkpoint；没有真实模型推理、训练、UI/API或设备调用。
- BM25 只检索工作区 `cases.json` 中明确 reviewed 的异族同模型/控制器案例；默认无审核案例，返回空结果。检索结果不是根因证据，不自动加入训练。
- 真实历史回放不等于新生产导出联合验收；人工金标准和最终审核待完成。
- 不持久化凭据，不执行日志中的命令。默认禁用CLI远程追踪；使用Python API时也应保持环境追踪关闭。

[接口与状态](docs/interface.md) · [字段/指标](docs/data-dictionary.md) · [验收记录](docs/acceptance.md)
