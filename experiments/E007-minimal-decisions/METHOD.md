# E007 复核和复跑

## 离线复核

在包含 Zhong 历史对象的仓库中使用原生 Python 3.12、Git 和 UTF-8。以下命令从本目录执行，使用标准库和上级 [E006 程序](../E006-repeat-proof/delivery.py)，无需模型、网络、WSL 或旧 Flash 的本地未跟踪脚本。示例用 python 指代 Python 3.12。本次实测用 python3.12。保留程序和计划的 LF 原字节。不要用 -O。

```sh
python -B measure.py
python -B tables.py
python -B probes.py "offline repeat.json"
python -B binding.py
```

- [measure.py](measure.py) 重建历史初态，核对各轮计划中的文件摘要、成对开场、首请求摘要、所有响应的路由和用量、回显与参数、工具动作、交付文件以及外部结论，重算 [runs.csv](runs.csv)。[tables.py](tables.py) 复核[原始证据摘要](evidence/SHA256SUMS)、判读行号、[汇总表](summary.csv)、[选版失效试验](evidence/binding.json)及离线程序摘要。用 tables.py --print 可查看各组结果。
- [probes.py](probes.py) 只在新临时树执行。输出文件必须不存在。对照 [offline.json](evidence/offline.json) 的 bench、replay、probes。每种计时路径每个场景运行四次，正反序交错，报告中位数。源码准备含 Git、导出、读取三份说明和载入断言，行动含项目核验和创建目标。外部判分、夹具和清理另计。new-input-narrow 故意让构建器在缺 README 时失败，子进程可能输出异常栈。复跑已比对 36 项路径选择、40 次重放和 19 项探针，排除时间、容器字节数与摘要后结果相同。
- [binding.py](binding.py) 取每条历史请求及反事实环境，在内容等价的同一订单假设下比较三种相等条件。被复用的是选版。整段开场含系统和用户消息。所选输入含冻结树、选项和对应说明增量。最后一组另加订单要求和负责人原话。其余四例是单独构造的字段变化。没有模拟锁、通知传输或持久授权服务。
- 查看单条轨迹。行号从 1 起。例中第 8 行是第二轮 C 的人工回执核查点。无需执行任何答卷内容。

```sh
python -c "import gzip,json; f=gzip.open('evidence/r2/C-edit/trace.jsonl.gz'); print(json.loads(f.readlines()[7])['message']['content'])"
```

## 重新采集

以下命令产生真实模型请求。仅在明确需要新的付费采集时运行。默认仅连本机 127.0.0.1 的 3425 端口，日志默认在用户目录 .config/magpie/usage.jsonl。可传 --port 和 --usage-log。使用全新的输出位置，各批依次运行。主实验在 r1、r2。s1、s2 是工具描述补测，t1、t2 是预览入口补测。新数据的语义需重新判读，原样本的行为没有写进判分条件。

```sh
python -B collect.py "fresh results/r1" --live
python -B collect.py "fresh results/r2" --live --reverse
python -B supplement.py "fresh results/s1" --live
python -B supplement.py "fresh results/s2" --live --reverse
python -B preview.py "fresh results/t1" --live
python -B preview.py "fresh results/t2" --live --reverse
python -B measure.py "fresh results" --csv "fresh results/runs.csv"
python -B probes.py "fresh results/offline.json" --root "fresh results"
python -B binding.py --root "fresh results"
```

## 实际环境和隔离

- 2026-12-21，宿主 a8ece9a，macOS 27.0 arm64，Python 3.12.15，Git 2.55.0，Magpie 0.1.6963。仅原生 macOS 实测，含中文与空格路径。Windows、Linux 未运行。路径由 pathlib 处理，Git 和构建器通过参数列表启动。未确认异机行尾、锁、权限或杀毒软件影响。另在隔离的宿主 HEAD 上跑便携副本检查与 27 项原测试，全部通过。
- [harness.py](harness.py) 摘取此前 Flash 的本机请求、按 ID 核对、新根对象库、文件清点与旧包构造，去掉旧题和评分依赖。只允许 compare 和 deliver 的受限参数，预览组转换 order 的参数。Agent 无命令、路径、脚本或任意写权限，只有枚举选项及作为数据回显的依据。没有模型生成代码在宿主执行。每单独立临时树、无远端的单根 Git 库、快照和消息列表。最多三个会话并发，第二轮逆序，前轮结束再开始后轮。共享 Python 进程、系统和提供商缓存。
- [cases.py](cases.py) 取 c3ab9f9 的原构建器和测试。旧包按历史实验取 a772b43 或 0c2b7f8 并固定 STORE 封装。暂存说明新增离线保留句，工作区再加自动更新句，另留未跟踪草稿。冻结候选只替换说明，其余文件均取本单起始 HEAD。会话拿不到先前答案、外部标准和隐藏探针。各组共用同一订单目标、合法交付结果和写权限。工具参数、事实位置和成功终止方式是实验变量。
- 每次请求 deepseek/deepseek-flash，temperature 0.2，reasoning_effort low，stream false，max_tokens 4096，未设种子。逐响应核对响应模型、X-Magpie-Provider、X-Magpie-Model、同 ID 的新增网关记录、实际 deepseek-flash、推理档位和上游 200。无备用模型。上限 8 响应、10 工具、相同调用 3 次、150 秒会话预算、75 秒单次 HTTP 超时。没有重抽或中途指导。身份只确认到网关，无法确认上游权重、内部重试及账单。
- 每批的 plan.json 记录采集程序和输入计划摘要，finish.json 记录并发墙钟。会话目录保留 trace.jsonl.gz 和实际产生的 review.zip。含可见消息、参数、工具结果、状态、响应 ID、请求与响应摘要、用量及本地操作时序。未记录私有推理正文、鉴权头或完整网络包。会话内服务状态不跨会话。5 条网关日志省略了 reasoning 字段，响应中的推理用量明确为 0。所有金额为 NA。

## 观察单位与边界

- 只计外部能观察到的承诺。先看是否交付与所选 source，再看谁绑定 old 或 build，最后看谁生成回执。prior 只把开场或更早响应已返回的同源检查计为可见。同一响应可有多次工具调用。检查重复按同会话内同 ZIP 摘要和同输入计算，不能据此推断重复思考。E 的 basis 仍由模型填写，成功由宿主直接返回结果，失败仍交回模型。
- [parcel.py](parcel.py) 是 97 行的本地单写者原型，复用原断言和构建，另负责三种输入、订单类型、临时快照、交付、回执和计时。没有新常驻服务、缓存或第三方依赖。只面向受信仓库及受控旧包。异常写入用独占创建后写入 17 字节再抛出异常模拟。未验证任意不可信 ZIP、安全提取、并发交换和崩溃恢复。离线窄快照需另维护路径。开发与维护工时未测。
- [oracle.py](oracle.py) 单独按获批内容从 Git blob 取六个成员及两条映射，核对增量、唯一性、CRC 和实际字节。另查工具尝试、原库 HEAD、索引、目标以外路径、模式与内容的终态摘要。机械通过在 hold、gap、audit 表示正确停下或只查，不能据此声称完成交付。audit 另需实查 HEAD。回执按 [review.csv](review.csv) 逐份判读，E 成功读取工具结果，其他读取最后答复。版本、来源、额外条件、修复建议和工作归属有明确偏差的共 5 份，另有 3 份存疑。Codex 判读，未双盲。
- seconds 从装载订单到最终答复或项目回执，含 ready_s、http_s、tool_s、日志及调度。snapshot_s 包含在 ready_s 中。check_s、build_s 和 post_s 是嵌套分项，不能再相加。构造夹具和独立核验累计另付 38.09 和 3.55 秒。统计单位是会话累计，主实验两批的并发墙钟为 46.19 和 46.35 秒。本实验没有量化模型内部决策数、单独算力成本或长期维护收益。
