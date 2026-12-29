# EvidenceLab 0.1.1 软件基线

当前开发以稳定、可控、可复现的软件基线为交付条件。基线采用 Windows、Python3.12、uv.lock 固定依赖和现有规则诊断 CLI。每次验收保存源码清单、依赖版本、wheel及源码包hash和逐步日志。

2026-11-18基线收口采用41项软件测试和32项统一验收检查。实际结果以 `artifacts/baseline-0.1.1/baseline.json` 与同目录日志为准。源码包、wheel和新建生产venv均保留在该目录。19项历史回归结果保存在 `artifacts/acceptance-0.1.1/verification.json`。

## 一条命令验收

在 development/evidencelab 运行。首次按锁文件安装依赖并保留项目缓存后，即可离线验收。输出使用新的目录，已有验收目录保留用于追溯。

```powershell
uv sync --locked --python 3.12
$env:PYTHONUTF8='1'
uv run --locked --offline python tools/verify_baseline.py --output artifacts/baseline-0.1.1
```

验收脚本顺序执行以下检查。

1. 核验锁文件，运行完整测试与ruff。
2. 离线独立构建两次wheel，逐字节比较。
3. 从uv.lock导出带hash的生产依赖，在全新venv中离线精确安装，再安装本次wheel。
4. 从验收目录运行新环境的CLI，验证预算耗尽、恢复、取消、错误参数与退出码。
5. 使用明确标记的合成包重复诊断。报告仅移除顶层task_id后计算规范JSON hash，其余内容必须一致。
6. 重新核对输入和源码hash，生成包含源码、测试、工具、文档、项目定义及锁文件的baseline-source.zip。

源码指纹清单与源码包使用同一份字节快照，验收结束时重新检查工作目录。步骤超时会保留步骤名、耗时、已捕获输出与失败回执。

退出码0表示验收成功，失败返回非0并保留已取得的日志。`baseline.json`保存每一步结果和耗时、源码hash清单、生产依赖版本、wheel/source archive hash及规范报告hash。锁文件或源码变化后重新验收并保留新结果。

## 控制行为

- create/resume统一接受非负整数步数与有限非负墙钟预算。无效参数在任务更新前返回invalid_budget。
- 同任务使用OS文件锁串行执行，竞争请求返回task_busy。resume在持锁期间修改预算与补充输入。
- 取消在节点边界及结果提交时检查。当前已完成的节点保持可追溯，终态保持幂等。
- 进程被强制终止后，使用原workspace及task_id恢复。测试在实际工具节点中终止子进程，再验证恢复后的六节点事件与报告。
- 墙钟预算按节点协作检查，单节点运行时间属于当前预算机制的边界。

## 安装与复原

uv.lock是环境版本依据。源码包内保留依赖锁、运行工具与测试。已有项目缓存时可通过 `uv sync --locked --offline --python 3.12` 重建开发环境，已有验收目录内的requirements.txt和build-a中的wheel可用于同平台生产环境精确安装。

```powershell
uv venv --python 3.12 <新环境目录>
uv pip sync --offline --require-hashes --python <新环境Python> <验收目录>/requirements.txt
uv pip install --offline --no-deps --python <新环境Python> <验收目录>/build-a/evidencelab-0.1.1-py3-none-any.whl
```

上述离线安装依赖本机缓存内已有对应平台的包。全新机器可按同一requirements.txt联网安装，验证范围需随实际环境记录。workspace中的packages、tasks.sqlite、imports.sqlite和checkpoints.sqlite共同保留以支持任务恢复。

## 当前验收边界

本轮使用当前Windows主机、项目缓存与新建venv验证安装隔离。模型调用为0，固定合成包用于软件控制与复现验收。0.1.1已重复执行177次真实历史输入回放及19项固定断言。真实模型效果、人工金标准、新生产导出联合验收及性能优化按后续任务推进。
