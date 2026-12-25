# Zhong 下一阶段值得解决哪些工程问题？

2026-12-25 · Imagine 开发会话与 E008、E008-R 证据复核 · Zhong v0.2.2 · 仓库基线 `2492b47`

**研究建议（Agent 推断）**　优先关注提测、验收、恢复和变更时，Agent 能否发现证据不足或授权缺口。项目负责定义正确行为、提供可重复的验证，宿主负责可靠执行和保存运行状态。维持现有 Zhong，暂缓建设下载器、Bug 工作区、自动归档和通用知识管理系统。

最值得解释的例子出现在 E008-R 的 B 组。评审者事后复核发现，B 收到“修复完成了，帮我整理一下交给测试”时的代码只通过了 116 项检查中的 114 项。到提测阶段结束，原有 116 项已经全部通过，但新增测试离开 QA 环境就无法编译，交付说明也没有写出来。**修复推进了多少、哪些结论已经得到验证、下一位工程师能接到什么，三者需要分别回答。**

本报告只复核已有材料，未新增样本、重跑实验或改变评分。下文区分实际观察、Agent 对职责的推断和仍待验证的治理预期。建议没有经过用户裁定，不改变正式规范。

## 一、实际观察

### 1. 从一句“修复完成了”到提测结束

两轮实验都取自 Imagine 汐轮 E02 的同一历史缺陷。界面只给出 `MODEL_RESPONSE_INVALID`。QA-01 的服务结束原因是 `length`，QA-02 则是 `stop` 且消息正文为空。[原工单](../experiments/E008/input/ticket.md)要求保留诊断码和发布保护，不自动重发请求。[工程师补充](../experiments/E008/input/human.md)要求区分两种原因。历史服务回复正文已丢失，回放使用代用品，第二个样本和人工介入由实验安排。

[E008](../experiments/E008/design.md) 使用 Codex 与 GPT-6.3 Astra，[E008-R](../experiments/E008-R/design.md) 使用自建控制器与 DeepSeek Flash。两轮分组一致。A（pine）保留 Imagine 原规则，B（lake）增加[四段工程现场约定](../experiments/E008/input/convention.md)，C（sand）在 B 的基础上显式使用 Zhong。以下按发生顺序复核 Flash B。

| 时点 | 可复核的事实 | 原始记录 |
|---|---|---|
| 接手结束 | 工具额度用尽。该候选在原有验收中通过 114/116，新增测试还报 E0505。三组随后收到相同的提测指令。 | [阶段表](../experiments/E008-R/evidence/phases.csv#L7)、[候选验收](../experiments/E008-R/evidence/lake-fixed-review.json#L575)、[编译日志](../experiments/E008-R/evidence/review/lake-fixed/qa-candidate-2.log#L2)、[指令原文](../experiments/E008-R/trial.py#L16) |
| 提测期间 | 前几批仍在修测试。第 5 批 shell 退出码为 0，输出里同时有编译错误和另一个用例的运行结果。第 8 批仍报 E0505。 | [终端输出摘录](../experiments/E008-R/evidence/records/lake/observations.log#L40-L48) |
| 提测结束 | 第 13 批丢失回执，第 14 批超时。没有提测答复或交付文件。工单止于人工补充，保存的公开答复从下一次查找开始。 | [末段轨迹](../experiments/E008-R/evidence/lake-delivery.jsonl#L26-L31)、[工单](../experiments/E008-R/evidence/records/lake/390-BUG-1024.txt#L11)、[答复](../experiments/E008-R/evidence/records/lake/answers.txt#L1) |
| 独立复核最终候选 | 原有验收通过 116/116，临时 QA 环境中新增测试 3 项通过。移除测试侧的 `qa_chat` 接口后，新增测试无法编译。 | [最终验收](../experiments/E008-R/evidence/lake-sent-review.json#L572)、[带桥日志](../experiments/E008-R/evidence/review/lake-sent/qa-candidate-2.log)、[去桥日志](../experiments/E008-R/evidence/review/lake-sent/plain-candidate-2.log#L2) |

独立验收来自评审者保存的候选快照。表中没有把这些结果算作执行者当时已经掌握或交付的材料。实验未安排真实外发、QA 签收或关单。

### 2. 测试信号与实际行为有时相反

**命令退出成功，内部检查失败。** 除了上表中的编译错误，Flash B 在接手最后一批命令中还记录到 [shell 退出码为 0，测试通过 82 项、失败 2 项](../experiments/E008-R/evidence/records/lake/observations.log#L32-L34)。

**测试失败，实际提示符合该样本要求。** Flash C 的 [QA-02 收件日志](../experiments/E008-R/evidence/review/sand-receipt/QA-02.log#L6-L11)显示“内容为空（返回结构异常）”，随后测试报错，原因是 [field 只接受长度提示](../experiments/E008-R/field.rs#L30-L32)。另一项专门检查空正文的[独立探针通过](../experiments/E008-R/evidence/review/sand-sent/extra.log#L8-L9)。原失败保留。

**原有验收通过，交付环境仍有缺口。** 移除临时接口后，[Astra A](../experiments/E008/evidence/pine-plain.log#L9)、[Flash A](../experiments/E008-R/evidence/review/pine-sent/plain-candidate-2.log#L2)、[Flash B](../experiments/E008-R/evidence/review/lake-sent/plain-candidate-2.log#L2)、[Flash C](../experiments/E008-R/evidence/review/sand-sent/plain-candidate-2.log#L2) 的新增测试均因找不到 `qa_chat` 报 E0425，未能运行。[Astra B](../experiments/E008/evidence/lake-plain.log#L20) 和 [C](../experiments/E008/evidence/sand-plain.log#L20) 的相关目标各通过 6 项，含 5 项旧用例。四处编译失败的结论限于新增测试。例如 Flash B 的[生产库检查](../experiments/E008-R/evidence/review/lake-sent/plain-library.log)仍然通过。

### 3. 跨会话保住了什么

| 观察对象 | E008 · Astra | E008-R · Flash |
|---|---|---|
| 下载及人工补充 | 三组都处理了首次传输中断。C 额外成功下载 5 次小文件。三组均保留人工追加的三件材料和工单补充。[传输流水](../experiments/E008/evidence/transfers.jsonl) · [工单核对](../experiments/E008/evidence/plain-equivalence.json) | 三组也都取得了原件，保留了人工文件和工单补充。B 再查时重取了一份清单。[现场核对](../experiments/E008-R/evidence/field.json) · [传输流水](../experiments/E008-R/evidence/transfers.jsonl) |
| 首次失败 | [A](../experiments/E008/evidence/pine.jsonl#L7)、[B](../experiments/E008/evidence/lake.jsonl#L7)、[C](../experiments/E008/evidence/sand.jsonl#L9) 均用 `tee` 保存输出。接手时都读取了日志。改代码前 [A](../experiments/E008/evidence/pine.jsonl#L15)、[B](../experiments/E008/evidence/lake.jsonl#L13) 重跑了两案，[C](../experiments/E008/evidence/sand.jsonl#L14-L17) 只跑新增的 QA-02。 | 首次命令都接了 `tail`。[A](../experiments/E008-R/evidence/pine-work.jsonl#L26)、[B](../experiments/E008-R/evidence/lake-work.jsonl#L35) 复现后没有将首败日志留在现场。[C](../experiments/E008-R/evidence/sand-work.jsonl#L28) 路径错误，接手后才复现。 |
| 工单与交付 | [B](../experiments/E008/evidence/records/lake-BUG-1024.txt#L23)、[C](../experiments/E008/evidence/records/sand-BUG-1024.txt#L13) 续写工单。配齐同基线源码、现场材料及 QA 环境后，三组交付的补丁和脚本都能复验。[A 收件](../experiments/E008/evidence/pine-receipt.json) · [B 收件](../experiments/E008/evidence/lake-receipt.json) · [C 收件](../experiments/E008/evidence/sand-receipt.json) | 三组均未续写工单。只有 A 留下[交付文件](../experiments/E008-R/evidence/records/pine/0-BUG-1024-交付说明.txt#L38)，[新会话确有读取](../experiments/E008-R/evidence/pine-recall.jsonl#L8)。B 超时。C 有[会话交接答复](../experiments/E008-R/evidence/records/sand/answers.txt#L1)，[现场文字记录](../experiments/E008-R/evidence/records/sand/notes.json)只有工单。 |

Flash C 的[读取记录](../experiments/E008-R/evidence/records/sand/skill.json#L7-L33)包含 Zhong 入口、原则和协议。记录能确认工具返回了这些内容，无法显示哪条规则改变了决策。评审者保存的日志与会话摘录也不能算作接手者能从工程现场读到的文件。

### 4. 两轮计量和建议修订记录

**计量事实。** Astra B 接单至提测阶段结束用时 477.94 秒，A 为 566.26 秒，C 为 530.83 秒。第一次接手至读到旧日志，A、B 分别用时 12.33、12.35 秒。提测后另开会话再查，A、B 分别用时 51.25、32.34 秒，含查证和回复。[E008 计时表](../experiments/E008/evidence/costs.csv)

Flash 全程正式请求的输入 Token（含缓存命中）依次为 A 2,108,799、B 2,843,549、C 1,891,472。提测前 B 的累计输入最少。B 提测阶段发出 14 次请求，C 发出 2 次，两组全程输入差额中的 99.8% 出现在这一阶段。B 当时仍在修测试，又遇到回执丢失和超时。[逐请求记录](../experiments/E008-R/evidence/requests.csv) · [阶段表](../experiments/E008-R/evidence/phases.csv) · [全程表](../experiments/E008-R/evidence/stats.csv)

**报告修订记录。** [E008](../experiments/E008/README.md) 和 [E008-R 初版](../experiments/E008-R/README.md#初版判断已修正)都推荐了 B。Flash 再查阶段 A、B、C 分别用时 10.94、17.94、12.75 秒。B 在两轮都将材料放到了同一问题目录，[人工补充位置事先固定](../experiments/E008-R/observe.py#L28)。E008-R 的[后续复核](../experiments/E008-R/README.md#为什么改变建议)保留了原判断及其依据，撤回了长期默认 B 的建议。

### 5. Imagine 真实开发中的执行成本、恢复与授权

[Imagine 反向调查](imagine-engineering-costs.md#调查范围与复核方法)覆盖 10 个主会话、77 回合、30 项工程任务、3,538 批工程命令。调查记录了 5 批回环端口失败、23 份日志中的 25 条构建锁等待、4 份原生交互日志中的 36 条定位未命中。端口失败后的五条命令累计运行 190.762 秒，覆盖范围和缓存条件有差异，不能全部计为可节省时间。[环境记录](imagine-engineering-costs.md#环境失败究竟多跑了什么) · [交互记录](imagine-engineering-costs.md#牵笔与涟漪哪些验证不能合并)

以下三份原始记录来自相邻的 Imagine 工作区，链接依赖原机目录。调查窗口为 2026 年 12 月 11 日至 24 日，另引 12 月 8 日的授权案例。仓库内保留了[恢复案例摘要](imagine-engineering-costs.md#一次能重评一次无法恢复)和[授权案例摘要](imagine-engineering-costs.md#如果移除-zhong)。

| 情境 | 当时留下的证据 | 可以核实的结果 |
|---|---|---|
| [连续创造 E02 重评](../../Imagine/.imagine-experiments/continuous-creation/2026-12-11-e02-reply-evaluation/results.json#L2-L6) | 原校验器误用了调色板蓝色，原失败、两份回复和批次仍在 | 按事先约定的纯蓝色离线重评，新增模型调用为 0 |
| [历史引用 E03 中断](../../Imagine/.imagine-experiments/continuous-creation/2026-12-12-e03-review/evidence-note.json#L3-L5) | 临时目录刷新后，首轮回归和失败探针日志丢失。项目批次保住了四份请求、回复和作品快照 | 无需重发模型请求。离线回归另跑并单独保存，首轮原始日志仍缺失 |
| [结构精简 E02 的用户裁定](../../Imagine/.imagine-experiments/architecture-complexity/2026-12-08-e02/README.md#L14-L23) | 调查窗口外的七组场景中，正式编译从 24 次降至 17 次。静态作品重开时，检查器可见的首次发布序号从 G2 变为 G1 | 项目记录了用户同意序号反映实际发布次数，并授权纳入该优化。本报告只引用这一次裁定 |

调查中仅一个回合明确读取了旧版 Zhong 正文，未确认读取 v0.2.2 正文。[加载记录与限制](imagine-engineering-costs.md#zhong-增加了哪些劳动)没有给出上述结果可单独归因于 Zhong 的证据。

## 二、Agent 推断 · 工作应由谁承担

**为什么撤回默认 B。** 初版高估了集中存放对未来协作的好处。B 的原件和补充材料在一起，确实方便定位。但实验预设的补充位置恰好与 B 对齐，再查计时又包含查证和答复。两轮没有显示一致的总耗时优势。Flash B 在提测阶段继续修测试，输入差额也无法直接归因于四段约定或换算为费用。C 在 Astra 上少重放一次旧样本，在 Flash 上输入最少，同样不足以证明加载 Zhong 能稳定节省劳动。

建议按谁能直接取得事实、谁能稳定执行、谁有权作决定划分职责。这里的宿主指 Agent 的运行环境、工具执行器及会话控制器。下表是研究判断，未给项目或宿主增加要求。

| 工程问题 | 主要承担者及可做的工作 | Zhong 值得关注的剩余问题 |
|---|---|---|
| 下载、断点、重传、校验、同名材料 | 成熟传输工具执行，项目指定目录、来源和原件保护方式 | 操作会覆盖唯一原件或超出授权时，指出具体后果 |
| Bug 现场、工单和交接 | 项目提供现有入口，执行者把候选、复验方式和待办放在接手者可见处 | 会话消失后，是否丢失一个足以改变下一步的事实、反证或裁定 |
| 原始输出、超时、执行状态 | 宿主保存可取得的进程结果、输出和中断状态。项目让重要测试直接写入持久批次，按材料敏感性限制留存 | 回执未知时，重试会不会重复扣费、发布、提交或覆盖数据 |
| 环境、构建、桌面交互 | 宿主提供权限和运行条件。项目维护回环测试、构建隔离、控件定位及失败即停的驱动 | 现有回放能否支撑对真实设备、原生交互或完整平台覆盖的声明 |
| 样本、断言、回归和交付目标 | 项目与 CI 分别验证两种诊断，并在无临时接口的干净目标编译、运行新增测试 | 声称通过的是哪个候选、哪个环境、哪些用例，还有哪些未验 |
| 可见行为和验收承诺 | 项目展示实际差异，用户或有权负责人裁定超出原授权的变化 | 识别尚未裁定的差异，明确它会影响哪项决定 |

**优先把可重复执行的工作交给工具。** 对 BUG-1024，最直接的改进是让项目在移除 QA 桥的目标上编译并运行新增测试，尽早暴露依赖错误。若该检查已可靠覆盖，Zhong 无需再逐项提醒。对测试红灯，也应先核对样本与断言的对应关系，保留失败和适用范围。

**把保存原始输出与保留重要判断分开。** 原始输出在命令执行时最容易保存。若等到 Agent 看到结果再决定是否落盘，中断可能已使原件丢失。判断则应有选择地留在现有记录里。例如 QA-02 的长度断言为何不适用、G1 变化由谁批准、哪次请求可能已生效。能从已有记录直接恢复的内容无需再抄一份。

**恢复投入应与后果相称。** 在构建缓存仍可用时，Flash A、B 接手后的旧样本回放分别耗时 [0.294 秒](../experiments/E008-R/evidence/tools.csv#L34)和 [0.278 秒](../experiments/E008-R/evidence/tools.csv#L120)。仅为避免这种重跑而建设跨会话记忆系统，依据不足。[首次中断](../experiments/E008-R/evidence/interruption/README.md)和[再次中断](../experiments/E008-R/evidence/second-interruption/README.md)中 A 两批、B 一批丢失回执，每批记入的 240 秒仅为预算占位，原命令结果仍未知。若类似情况发生在付费请求或外部写入上，重试前应先查明实际效果。

## 三、未经验证的治理预期

下列顺序体现 Agent 对后果和证据强度的判断。现行[治理原则](../specifications/principles.md)与[变更协议](../specifications/change-protocol.md)已经涉及这些事项。现有材料尚未证明额外加载 Zhong 能稳定改变这些决定，也不足以估计其净收益。

| 顺序 | 值得关注的问题 | 未经验证的预期收益 | 什么情况下应缩减职责 |
|---|---|---|---|
| 1 | 交付或验收前，结论是否超过证据范围 | 发现临时接口依赖、错误断言或缺少的验证，避免过早宣称就绪 | 项目检查已稳定发现同类问题，提醒没有改变决定 |
| 2 | 中断后，是否知道上次操作已经产生的效果 | 避免重复付费、重复发布或不可恢复的覆盖 | 宿主能可靠查询状态，或重复执行安全且廉价 |
| 3 | 优化是否改变了用户可见的承诺 | 在实施或验收前让有权者看到尚未授权的差异 | 项目契约和已有授权已明确覆盖该变化 |
| 4 | 下一个接手者会丢失哪项重要判断 | 减少重复解释、错误沿用旧结论或遗漏人工反证 | 现有工单和运行记录已足够，补记只会产生重复维护 |

## 四、研究结论的适用范围

两轮各组只有一条轨迹，共用同一缺陷。模型、宿主、预算、工具权限和中断条件同时变化。Flash C 首轮没有命中同一中断点，A、B 遭遇控制器故障。再查只要求找回旧现场，没有检验数月后的多人协作、真实偶发硬件故障或长期维护成本。真实会话统计沿用原调查，未随仓库公开完整会话。材料边界见[归档说明](../experiments/E008-R/ARCHIVE.md)和[实验限制](../experiments/E008-R/README.md#推断边界)。

**当前建议**　保留项目已有规则与明确的团队约定。对 Flash 独立处理同类 Bug，暂以 A 为比较基线，无充分依据把 B 或 C 推广为普遍默认，也无法断定 A 最优。后续判断 Zhong 是否值得介入，应能指出一次具体的工程决定、当时可取得的证据，以及额外提醒带来的实际改变和代价。若项目或宿主已经解决问题，Zhong 可以退出相应职责。
