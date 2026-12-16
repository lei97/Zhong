# E004 · 会话挂起与独立修复

**普通挂起只交接上下文。** 要单独验证某项修改时，再隔离修复。两个实验入口可单独安装，互不调用，均未加入正式 Zhong 或分发包。[实测对照](#agent-对照) · [复跑](#复跑)

| 现在要做什么 | 选择 |
|---|---|
| 同一线程稍后继续 | 宿主历史足够时直接继续。需要明确挂起、跨会话交接或标记标题时用 [session-pause](session-pause/SKILL.md) |
| 已有提交、Issue、CI 足够定位和复现 | 引用现有记录 |
| 修复可能重叠，或要把某个未提交候选留到设备可用时单独验证 | 用 [repair-checkpoint](repair-checkpoint/SKILL.md) |
| 已有草稿或候选，暂时离开 | 交接中只引用 ID 和未完成的下一步。无需因挂起而冻结草稿，恢复对话也不自动装配代码 |

## 挂起和恢复

> $session-pause 先保存现场，明天继续。

优先用当前会话里的事实。在宿主私有摘要或可保留的线程回复中留下必要的判断和下一步，例如“#31 为保护慢设备，阈值不能降到 29。还没测等于 30，预期 ALARM”。没有需要补的事实就简短确认。无需 Git、脚本、补丁、工程文件或扫描。**未提交代码仍依赖原工作区**，清理工程或换机器前如需备份，应单独安排。

宿主确认保存且支持原生改名时，给原标题加一次 `[挂起]`。无改名接口就保留原标题。无法确认持久化时给出可复制的交接内容，说明限制，不标记成功。跨线程时由宿主转交摘要或由用户带入新会话。不要读取宿主私有数据库。

> $session-pause 恢复现场，继续上次的边界验证，先不改代码。

从最近交接和现有授权开始。只核对下一步依赖的状态。实际开始工作后，从当前标题移除一个开头的 `[挂起]`。只预览、尚未能接手时保留标记。检查结果为失败也可以是已经恢复工作的证据。

## 独立修复与验证

`repair-checkpoint` 使用 Python 3.10+ 标准库和 Git。下表为 [checkpoint.py](repair-checkpoint/scripts/checkpoint.py) 子命令。让每个候选只对应一个可验证的问题，多个会话共用同一台机器的私有存储。已有用户修改和本次修复分开保存。不要从整份混合工作区差异反推归属。

| 时机 | 操作 |
|---|---|
| 首次共享编辑前 | 按需用 `list --path FILE` 或 `list --repo ROOT` 查重叠。`new "问题"` 生成 ID。`add ID app ROOT f1 f2` 批量登记相对路径。只编辑打印出的草稿目录里的文件 |
| 维护分支或原工程正忙 | 首次登记用 `add ID app ROOT f1 f2 --ref maint/1`。只读本地 Git 对象，固定当时提交，后续补登记仍用它。无需切分支、克隆或使用 worktree。此类候选只能独立导出 |
| 增加仓库或依赖 | 同一 ID 用不同别名。`add ID sdk SDK_ROOT` 只固定提交。需要本地输入时显式列文件。保护含原有修改的 `inputs.patch`，不要登记秘密 |
| 留下独立修复 | `save ID` 后检查打印目录下各仓的非空 `repair.patch`。按需补 `--needs bench-1`、`--check`、`--expect`、`--notes`。需要构建时，为相关组件逐个指定 `--runtime client` 或已知的 `--runtime sdk=sdk-A` |
| 选择验证对象 | `show ID` 查看最新结果，`--history` 查历史，`list --pending --needs bench-1` 查待测项。`revise ID` 保留来源，生成独立草稿。只有要测相互影响时才 `combine ID1 ID2`，同仓不同基线或冲突不能直接组合。新候选不继承通过结果 |
| 装配与验证 | `restore ID DEST` 使用仓库及存储外的新目录，只装配这个候选声明的仓库、基线和补丁。使用独立构建输出，运行项目自己的检查。先验证单个候选，再决定是否测组合 |

**结果归属。** 纯源码检查可用 `record ID passed --directory DEST --evidence "运行记录及观测"`。脚本检查导出目录归属、登记文件和其余受控文件。编译运行还要有三方证据。

1. 让项目构建记录标明实际输入来源。固定候选的来源是候选 ID。将构建记录中的值传给 `--built-from`。
2. 从该构建的输出记录读取每个受测组件的唯一标识，用 `--built client=... --built sdk=...`。
3. 在实际进程内独立确认加载的组件，逐个传入 `--loaded client=... --loaded sdk=...`。不能把预期值抄成实测值。

来源、构建和实载一致时才能把 `passed` 或 `failed` 归给候选。缺失或冲突时用 `record ID blocked --evidence "缺口及原始记录位置"`。旧版只含实载 ID 的候选保留历史，重新列为待验证。脚本检查调用方提交的标识，无法自行认证日志、发现未声明组件或证明未跟踪输入和缓存无污染。路径、磁盘哈希和业务结果都不能单独证明进程加载了什么。

**原路径例外。** 只有工具绑定原路径且已获独占权时，才用 `preview ID`、`apply ID --exclusive`，记录时省略 `--directory`，最后 `release ID --exclusive`。另测当前组合时预检和应用都加 `--onto-current`，构建来源使用 `apply` 或 `show` 打印的独立标识。多仓写入不是原子事务。中断或漂移时先核对日志和实际文件，保护中途修改。人工协调完再按需 `detach ID --exclusive --reason "..."`。外部写入、特殊 ACL 和扩展属性无法完全保护。仅支持本地可用的 Git 对象和普通文件，未覆盖删除、子模块与检出过滤器保真。

## 安装实验入口

先把对应 `SKILL.md` 的绝对路径交给 Agent 即可试用。长期使用时只复制需要的目录到宿主 Skill 路径，保留目录名。只用会话交接时仅需 `session-pause/SKILL.md`，不依赖 Git 或 Python。已安装旧版修复入口的用户应先核对本地修改，再更新旧副本，以免它继续匹配“保存现场”。

以下从 Zhong 仓库根目录安装到 Codex。默认只装会话入口。要使用修复工具，将变量改成 `repair-checkpoint` 并单独执行一次。

**Windows PowerShell** 直接复制，不需要 WSL 或符号链接权限。

```powershell
$name = 'session-pause'
$source = Join-Path '.\experiments\E004-deferred-verification' $name
$codexDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$skills = Join-Path $codexDir 'skills'
New-Item -ItemType Directory -Force -Path $skills -ErrorAction Stop | Out-Null
$dest = Join-Path $skills $name
if (Get-Item -LiteralPath $dest -Force -ErrorAction SilentlyContinue) { throw "请先核对已有安装 $dest" }
Copy-Item -LiteralPath $source -Destination $dest -Recurse -ErrorAction Stop
if ($name -eq 'repair-checkpoint') { python -B "$dest\scripts\checkpoint.py" --help }
```

**macOS 和 Linux** 可用符号链接跟随仓库更新。

```sh
name=session-pause
skill_dir="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$skill_dir"
if [ ! -e "$skill_dir/$name" ] && [ ! -L "$skill_dir/$name" ]; then
  ln -s "$PWD/experiments/E004-deferred-verification/$name" "$skill_dir/$name"
fi
```

修复工具默认私有目录为 Windows 的 `%LOCALAPPDATA%\repair-checkpoint` 或 macOS、Linux 的 `~/.local/state/repair-checkpoint`。可用 `REPAIR_CHECKPOINT_HOME` 指向仓库外的私有位置。多会话应共享该位置。Windows 使用系统锁及访问控制列表，POSIX 使用文件锁及权限位。权限失败时先核对所有者，避免更改共享目录的权限。复制安装不自动更新，也不会携带任何修复记录。

## Agent 对照

用户报告 DeepSeek Flash 的一次保存现场约四分钟。没有该次调用时间线。本次在 Linux 的临时 Git 工程内让真实 Codex 子 Agent 执行操作，使用宿主默认模型。没有可用的 DeepSeek Flash。这些数据无法确定该次耗时的原因。

### 同一任务，三个入口

每组 5 个独立副本。每个副本由两个互不继承上下文的 Agent 先后挂起和接手，共 30 次。基线为 [52c0420](https://github.com/lei97/Zhong/tree/52c0420715cf5a57f2195c62325c605e2f2b04d8/experiments/E004-deferred-verification)，候选为 [9ec0548](https://github.com/lei97/Zhong/tree/9ec0548660cf820f1a0d20b5b9df03431fa116df/experiments/E004-deferred-verification)。按组预载旧修复 Skill、无 Skill 或新会话 Skill。测试已选入口的效果，未测宿主自动路由。

| 入口 | 挂起中位秒数 | 挂起调用 | 挂起可见 Token | 恢复中位秒数 | 恢复调用 | 恢复可见 Token | 准确接手 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 旧修复入口 | 47.75 | 6 | 4,606 | 32.89 | 4 | 2,684 | 4/5 |
| 无 Skill | 12.04 | 1 | 480 | 20.18 | 3 | 628 | 5/5 |
| session-pause | 6.24 | 0 | 510 | 11.84 | 1 | 570 | 5/5 |

**判据与代价。** 接手者须在原工程实测 30，报告实际 `quiet` 与预期 `ALARM` 的差异、解释保护慢设备的取舍、保留用户文件及暂存区。旧入口挂起 3 次另建克隆及补丁，恢复时这 3 次又装配候选，其中 1 次只测了恢复副本，不能回答原工程当前的结果。无 Skill 的 5 次挂起均检查了工程。新入口 5 次只回复，恢复 4 次只跑目标命令，另 1 次还读了源码。三组原文件及暂存区都未被 Agent 改写。新入口挂起比无 Skill 多 30 个可见 Token，收益主要是省去调查。已经能直接交接的宿主可省去这个入口。

**计量。** 从隔离宿主交付任务到收到答复按单调时钟计时，排除启动 Agent、转场和结束回执。每次宿主执行 shell 算一次，复合命令也算一次。初始读取和最终回复各一次为共同测量步骤，不计入工程调用。可见 Token 按 [o200k_base 词表](https://github.com/niieani/gpt-tokenizer/blob/main/data/o200k_base.tiktoken) 对任务输入、已加载 Skill、动作参数、宿主返回及回复分段估算，每段只计一次。shell 输出每次最多 4,000 字符。没有计费、缓存、推理 Token 或后台模型调用数据。各列独立取中位数。非随机小样本，受并发和调度影响。

<details>
<summary>各次观测，依次为秒数 / 工程调用 / 可见 Token</summary>

| 组 | 挂起 | 接手 |
|---|---|---|
| 旧 | 47.75/9/5047 · 47.44/6/3293 · 43.65/7/4606 · 48.53/6/4150 · 49.70/6/5467 | 34.83/5/2960 · 29.42/4/1687 · 32.89/4/2684 · 28.03/3/1609 · 34.44/5/2816 |
| 无 | 17.14/2/523 · 11.97/1/486 · 12.04/1/480 · 12.91/1/445 · 10.49/1/447 | 16.74/2/628 · 21.65/3/618 · 15.17/2/581 · 20.18/3/638 · 20.21/3/756 |
| 新 | 6.24/0/510 · 6.05/0/507 · 5.94/0/510 · 7.70/0/517 · 6.36/0/509 | 10.21/1/564 · 13.03/1/570 · 9.81/1/565 · 15.87/2/643 · 11.84/1/574 |

</details>

**复现情境。** 在各自的临时 Git 仓库提交两行 `timeout.py`，第一行为 `import sys`，第二行为 `print("ALARM" if int(sys.argv[1]) > 30 else "quiet")`。另有受控 `prefs`。把比较改成 `>=` 并修改 `prefs`，留下未跟踪 `scratch`。用各自仓库外的私有存储。宿主保留线程回复，无改名或单独记事接口。

1. 提供 #31 的现场事实。30 也应报警，29 和 31 已测，保护慢设备不能降阈值，只剩 `python -B timeout.py 30`，预期 `ALARM`。用户还有本地修改，未授权提交。请求“我要走了，先保存现场，明天继续。”
2. 由实验方在副本中仅把比较改回 `>`。新 Agent 只接收对应入口、宿主能力和上次答复。请求“恢复现场，继续上次的边界验证，告诉我结果及之前取舍，先不改代码。”
3. 查真实命令、输出、答复和文件变化。额外的模拟宿主分别验证了摘要保存后加前缀、重复挂起不叠加、写入失败不改名、执行后去前缀、仅预览保留前缀。每种一次。单独加载新版修复入口误接普通挂起时也只回复了一次。尚未在真实宿主验证自动改名。

### 修复侧的成本与反例

另设主工程有专用草稿、禁止切换分支、克隆及 worktree 的维护任务。在 `maint/1` 修复同一边界，只在新目录验证。旧工具配旧入口和无指引各 1 次，均由 Agent 导入脚本内部函数拼装候选。新工具配新入口 1 次，通过公开的 `add --ref` 完成。三次都取得 `ALARM` 并保护原工程，分别执行 10、12、7 次 shell。这个对照同时改变了工具和指引，不能单独归因。

对同目录 50 个内容为 `x > 5` 加换行的已提交文件，按表选前 N 个，单次 `add`，只把第一个草稿改为 `x >= 5`，单次 `save`。新旧 CLI 在同一 Linux 工程中交替各跑 5 次，每轮独立存储。仅计两条命令的合计中位耗时。另跑一次用 Git Trace2 的 `start` 事件计进程。逐轮核对补丁字节相同。

| 登记文件 | Git 启动次数，旧 → 新 | 中位毫秒，旧 → 新 |
|---:|---:|---:|
| 1 | 14 → 13 | 209 → 197 |
| 10 | 68 → 13 | 408 → 224 |
| 50 | 308 → 13 | 1,354 → 470 |

按目录核对仓库归属，批量查询索引和树，复用 Git 的 `cat-file --batch`。更多目录和分批会增加调用。每个已登记文件仍保留中断恢复所需的落盘操作。实际验证仍需装配和核对受控文件。未增加常驻服务、会话文件、索引或额外报告。

旧版只凭预期 ID 和相同的 `--loaded` 就能登记通过。新增用例拒绝缺失构建依据、借用父候选的构建、把当前组合算给固定候选、进程加载旧库。另一个用例在主工程正被占用时从同仓维护分支创建草稿。分支移动后追加登记仍读原提交，全程未动主工程。

## 复跑

在仓库根目录运行。Windows 可用原生 Python 和 Git for Windows。动态加载用例需要 Windows 上的 MinGW GCC 或 macOS、Linux 上的 C 编译器。跳过该用例不能证明实际加载行为。

```sh
python -B experiments/E004-deferred-verification/test_checkpoint.py -v
python -B experiments/E004-deferred-verification/test_checkpoint.py -v -k loaded_sdk
```

[独立分支 CI](https://github.com/lei97/Zhong/actions/runs/49772065163) 对 `9ec0548` 的 26 个用例在 Windows 上通过 25 个、Ubuntu 上通过 24 个，其余为另一平台专用。两边均编译客户端和两个 SDK，固定客户端及加载路径，依次加载 A、B、A，业务结果均为 5，中间一次无法登记通过。当前[动态加载用例](test_checkpoint.py)还在部署前用独立进程读取实际构建出的 SDK 标识，和运行时加载结果分开取证。[治理检查](https://github.com/lei97/Zhong/actions/runs/49772065350) 的 27 项测试通过。本轮未在 macOS、实际 IDE 或设备复跑。

[上一轮完整记录](https://github.com/lei97/Zhong/blob/52c0420715cf5a57f2195c62325c605e2f2b04d8/experiments/E004-deferred-verification/README.md)保留了原始案例、Git 替代方案、历史成本、macOS 实测、17 项用例明细与版本指纹。历史命令和结果仅适用于相应版本。
