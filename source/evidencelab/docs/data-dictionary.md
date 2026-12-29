# 历史字段与确定性指标 v1

适配范围：02 `carla-validation-20261108`、`carla-terminal-20261109` 一级批次中的运行JSON，不以summary/README中的结论替代raw。原字节保存为raw.json；历史manifest不是生产新导出器。

| 来源 | 解释/处理 |
|---|---|
| run_id | 优先原值；缺失用原始内容hash派生并记录缺口，不按文件名伪造原身份 |
| status / reason | passed→succeeded；failed→failed；EXECUTION_TIMEOUT→timed_out；未知不转成功 |
| profile / source_sha256 | 原实际profile与源码hash保留；Git revision/dirty未知，不能补造 |
| profile_sha256 | 保留为producer_profile_sha256；适配器config_sha256另按规范JSON编码计算 |
| samples[].frame / sim_time_s | 单调帧/仿真秒，重复/倒序拒绝；缺帧注明且不配跨缺帧制动响应 |
| samples[].state | x_m/y_m（米）、speed_mps（米/秒）；不猜缺字段 |
| samples[].control.acceleration_mps2 | 当前指令，加速度米/秒² |
| samples[].actuator.brake | 当前制动输入，配下一采样状态 |
| diagnostics.acceleration_measured_mps2 | 属上一指令区间，不与同一行新指令配对；本工具通过下一速度差重算 |
| samples[].cross_track_error_m / solve_s | 原始误差观测（米）/求解秒；RMS和最大值由工具重算，不证明误差观测几何本身正确 |
| final_state / reference_world_rear_axle_m | 重算终态位置与最后参考点欧氏距离；无终态不拿最后采样冒充停车终态 |
| stop_verified / cleanup_errors | 生产原判据保留；03不重新证明物理停稳/实际清理 |

工具版本 carla-metrics/v1：输出数值、单位、样本数、采样窗口、工具参数、原始文件hash及JSON pointer。非有限值/非数值/关键字段缺失返回insufficient_evidence，不能补0。采样跨度 `last-first` 不等同整个实验总耗时（首采样之前的时间未知）。RMS=sqrt(mean(error²))，speed RMSE使用同样本target_speed_mps，求解超限数比较effective_control.dt。

制动窗口5≤sim_time_s≤55，初速>0.2m/s、当前brake>0，仅连续帧，采用 `(v[i+1]-v[i])/(t[i+1]-t[i])`；输出请求均值、响应均值、下一速度<0.05计数及指令样本索引。只在清单明确仿真时钟、秒及i→i+1语义时启用。窗口内无符合样本时均值null，不能称“无制动异常”。

比较对source/environment/inputs/timing递归列差异与未知，完整输入条件相等也不自动证明因果或重复独立性。按project/run拒绝冲突，按artifact内容hash集合去重；先导/正式批次在回放中独立报告，不把合计177次当同一矩阵的成功率。

历史已知缺口：UTC起止、真实命令/退出码、种子/重复独立性、丢样计数、Git revision/dirty等未取得。30次终点SOLVER_FAILED中数值为null，无法按当前完整指标工具重算，但原失败仍进入比较分母。04/05没有在本轮伪造案例。
