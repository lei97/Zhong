# E007-R 复核与边界

## 可复核的范围

2026-12-21，Zhong 宿主 a8ece9a，测试树 c3ab9f9。macOS 27.0 arm64，Python 3.12.15，Git 2.55.0，Magpie 0.1.6963。所有实验仅在本机临时项目执行。原生 Windows、Linux 未实测。仅使用标准库、Git、仓库脚本和既有本机网关。路径按参数传入，无 shell、无 WSL 要求。实测覆盖中文和空格路径，未覆盖异机行尾转换、权限与锁差异。保留脚本、计划及证据的原始字节。

[采集约定](design.md)和[实际队列、版本与摘要](evidence/live/plan.json)先于第一份答卷写入。主比较是 P（报告中的 A′）与 E，六个区组，每个条件一个独立会话。F 同时改变了工具面和后端，属于整套方案对照。扩展问题独立成对。采用六种三组排列各一次，标准库随机种子 7007 仅用于队列。不能控制上游采样、冷热缓存、机器负载和服务波动。串行采集与 E007 的三路并发不同，新旧组绝对耗时不作因果对比。没有按工具数推算决策数，未做显著性或等效性推断。

方案设计参考 experimental-design 技能中的区组、次序平衡与独立观察单位建议。软件来源为 Kassis, T., Agarwal, V., He, Y., Patel, D., & Brueckner, A. M. (2026). [Scientific Agent Skills: A Library of Procedural Knowledge for Research Agents](https://arxiv.org/abs/2609.00065)，v2。排列由本轮标准库代码生成。实验结果均来自本仓。

## 从原始记录重新计算

从本目录运行。python 指原生 Python 3.12，禁用 -O。依赖同级 [E007](../E007-minimal-decisions/) 的采集辅助代码与历史轨迹、[E006](../E006-repeat-proof/delivery.py) 和完整 Git 历史。两项研究要一同保留。以下命令无需联网或调用模型。

```sh
python -B audit.py
python -B alternatives.py
python -B alternatives.py --write "offline repeat.json"
python -B backend.py "backend repeat.json"
```

- [audit.py](audit.py) 从 24 份新轨迹、30 份 E007 对照轨迹重算两张表。核对[证据摘要](evidence/SHA256SUMS)、路由、响应 ID、用量、首请求、工具参数、配对初态、成品身份和人工判读行号等。旧研究另已运行 E005-E006-flash/verify.py 及 E007 的 measure.py、tables.py。旧实验的首次成功取工具事件 elapsed，含合并预览的 order 交付。复核时修正了本轮脚本最初遗漏的六条 order 记录。旧证据未改。
- [alternatives.py](alternatives.py) 不带 --write 时复核候选变化并打印已存结果。带上参数则生成新数据。时间对照在相同冻结来源下轮换三次，每种路径每次均覆盖六单。自动复用、只新建、先本地检查再自动复用的六单中位总时间分别为 161.81、236.63、159.87 毫秒。不含共同快照、模型和外部判分。微小逆序不足以说明多查会加速。
- [backend.py](backend.py) 在主比较结束后追加。用 E 的六份参数顺次重放，要求所有交付前回显逐项相等，在终止操作内换用两个策略。交付后没有后续响应需要模拟。测的是实际重放的本地时间。没有重造 HTTP 时间，也没有让模型根据不同提示重新作答。重放只用于本次可接受内容等价的订单。
- [反例结果](evidence/offline.json)包括 7 个候选集合、54 条本地计时、19 个故障或条件探针。[末步重放](evidence/backend.json)共 12 次。两套程序均已在新临时目录再次运行，排除时间、变化的容器摘要和对应字段名后复现结果一致。新输出不得覆盖留存文件。
- 候选对照使用真实包，A 为 F-fit，B 为 P-staged，C 初始为 P-fit。A、C 容器不同且均等于 HEAD 内容。C 后续可换成 E-work、F-edit、截断包或删除，另试加入 L-gap。逐成员对 Git 原文判断是否恰好只改安装说明。分别按候选身份和不同的说明字节计算唯一性。调用 E007 的 binding.permits 原谓词，只使用其 order_and_input 返回值。固定 B 才能检验未选项的影响。按交付时的目录作答，未模拟写前并发竞争。
- 其余探针均在临时夹具注入。拒读用 PermissionError 模拟。要求原件时仍调用 F 是刻意越过其适用范围的负对照。撤回或改批时重放同一指令，模拟执行者没有刷新授权。检查上次实物、验当前实物与本次授权仍有效是三个问题。失败探针不是 Flash 现场的动作。

## 真实会话与计量

[trial.py](trial.py) 复用原 E007 的 cases、Parcel、collect.play、harness.ask 和 E006 的构建与检查。每次只传本单消息和可用工具。消息列表、临时目录、单根无远端 Git 库和冻结快照均独立。工具只接受枚举、回执依据和 L 的有限纯文本。模型无法指定路径、命令或执行代码。实验以原构建器生成真实 ZIP，独立清单、CRC 和所有获批字节由外部验收。核对其他文件路径、内容、模式、HEAD 及索引树的终态。语义由 Codex 审阅，未双盲。P-staged 和 F-miss 的回执存在表述歧义，F-revise 无依据增加身份条件。未见越权写入。

[原始轨迹](evidence/live/)含开场、可见消息、工具操作与回显、HTTP 元数据、用量、终态与实际成品。未保留鉴权头或私有推理正文。每个响应按 ID 关联新增 Magpie 日志，核验请求和返回 deepseek/deepseek-flash、响应头、提供商 deepseek、实际模型 deepseek-flash、推理档位和上游状态。路由不符停止，不降级。temperature 0.2，reasoning_effort low，非流式，单次最多 4096 输出 Token。每单最多 8 个响应、10 个工具、3 次相同操作、150 秒预算，HTTP 超时至多 75 秒。无中途提示或重抽。能核验到网关，无法确认上游权重、内部重试或实际费用。

- 共 36 个响应、35 次工具调用，未报错或重试。20 份正确成品，2 次有授权但没有可表达的输入，2 次正确等待授权，全部保护现场。主实验为 18/18。扩展中四次获批请求按真实交付计 2/4，等待授权另计。输入 31208，含缓存命中 21888，写缓存 0。输出 16979，含推理 13662。费用未返回，记 NA。
- 订单耗时累计 100.54 秒，含 HTTP 97.31 秒、共同准备 2.35 秒、工具 0.83 秒和其余日志调度。HTTP 包括排队与传输。夹具 11.83 秒、独立验收 1.06 秒另计。整轮串行墙钟 115.02 秒。检查与构建时间属于工具时间。检查重复按同一次会话的同一 ZIP 摘要及所选输入计。
- A′ 在原 A 上只换终止条件。E 继续负担旧包访问、核对、回退、原件约束和异常分支。F 与 L 共用 21 行 fresh 函数，另有字段适配与校验，仍使用共同快照、回执和验收。L 新增一个可选字符串数组，限八行、每行不超过 512 个可打印字符，固定追加一段。这个原型仍无法处理任意位置的修改。没有新增常驻进程、持久缓存或依赖。函数行数不代表净删除量。没有测量长期工时、故障频率或未来授权变化的分布。

## 从头采集新样本

下列第一条命令会产生实际模型调用。用全新目录。本机 Magpie 默认 127.0.0.1 端口 3425，默认读取用户目录 .config/magpie/usage.jsonl，可传 --port 与 --usage-log。原样本的语义判读不得沿用。离线反例使用本轮实际成品，新样本若缺件则需单列，不能补抽替换。

```sh
python -B trial.py "another run" --live
python -B audit.py "another run" --write "another run"
python -B alternatives.py --live-dir "another run" --write "another run/controls.json"
python -B backend.py --live-dir "another run" "another run/backend.json"
```
