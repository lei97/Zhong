# E008 与 E008-R 归档核验

两轮报告保留归档前原文。[E008](../E008/README.md) 记录 Astra 的结果和当时的建议。[E008-R](README.md) 保留 Flash 的初版判断、[复核过程](README.md#为什么改变建议)和修正意见。建议属于 Agent 推断。此次归档未重跑实验、补写缺失结果或改变评分。

## 从报告查到证据

两轮的 A、B、C 依次对应 `pine`、`lake`、`sand`。各自的 `design.md`、`input/` 和实验脚本与报告同目录。`evidence/` 中同组的 `cutoff → handoff → fixed → sent → end` 清单分别记录中断、人工补充、接手续修结束、提测阶段结束、再查结束。阶段名不保证任务成功。

| 复核对象 | 证据入口 |
|---|---|
| E008 的终端、提测和验收 | [轨迹与会话摘要](../E008/evidence/)按组查 `组名.jsonl` 和 `session-*.json`。[实际交付的补丁及检查脚本](../E008/evidence/delivered/)可与 `*-sent.json` 和 `*-receipt.json` 核对。顶层 `组名.patch` 是独立评审差异。[日志](../E008/evidence/review/)按组收录首次现场、回归、探针和收件输出。 |
| E008-R 的用量与交接 | [逐请求表](evidence/requests.csv)和[工具表](evidence/tools.csv)按组、阶段、序号回查 `组名-阶段.jsonl`。[记录](evidence/records/)保留工单、交付文字、公开答复及评审者生成的差异。评审差异不能算作受试者提交的补丁。 |
| E008-R 的独立验收 | [日志](evidence/review/)按 `组名-阶段` 对应 `*-review.json`。A、C 两阶段源码一致，B 分别保留 fixed、sent 验收。各组 `*-receipt/` 下的 QA 日志对应 `*-receipt.json`。 |

## 离线核验

在本次提交的仓库根目录用 Python 3.11 或更新版本执行 `python3 -B experiments/E008-R/verify_archive.py`。Windows 可用 `py -3 -B experiments/E008-R/verify_archive.py`。只读核验两轮清单、截面与交付记录，核对 Astra 分阶段批次、Flash 逐请求用量和工具批次。无需联网或运行受试代码。E008-R 的事前清单还校验仓库内的 `E007-minimal-decisions/harness.py`。

[E008](../E008/evidence/final.sha256) 与 [E008-R](evidence/final.sha256) 的归档清单覆盖各自入库文件，排除清单自身。路径以各实验目录为准，唯独 [E008 事前清单](../E008/evidence/before.sha256)以仓库根为准。文本按 LF 保存。摘要可核对文件一致性，没有外部时间戳背书。

## 原件、脱敏和缺口

- E008 新收录的日志中，仓库绝对路径替换为 `<repo>`。E008-R 在 `evidence/` 下仅对 `aborted/status.log`、`interruption/status.log` 和 `sand-work.jsonl` 做同样替换。原始事件内的请求、响应及文件摘要保持原值。受影响的恢复清单和终版清单按入库内容更新。[归档前两份清单](evidence/original/)保留脱敏前摘要。核对报告修订记录中的初版清单时，以这里的 `original/final.sha256` 为底稿还原初版报告摘要。
- 两轮 `local/` 仅留原机，包含完整工作树、样本、快照与原始输出。E008-R 三份脱敏前文件另存于该轮 `local/pre-archive/`。报告中的 `local/` 与外部 Imagine 链接依赖原机。仓库不含完整私有工作区、构建缓存或认证材料。原机深度核验按 [E008-R 报告](README.md#如何复核)运行 `verify.py`。
- 历史服务回复正文已丢失，回放使用替代样本。Flash [首次启动](evidence/aborted/incident.md)的三条响应无法逐条核实，正式运行中 A 两批、B 一批[未取得终端回执](README.md#长构建后控制器丢失回执)。这些缺口仍保留，无法从归档还原未知的退出状态或用量。
