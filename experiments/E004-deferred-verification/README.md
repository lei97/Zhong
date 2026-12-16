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

以当前指令和最近交接为准。若下一步是已授权且安全的只读检查，直接在当前工程运行它，报告实测、预期和之前的取舍。只要求验证时到此停止。需要改动或执行昂贵操作时，先核对依赖的输入和运行状态。实际开始工作后可移除标题开头的一个 `[挂起]`，检查失败也算恢复。仅预览或尚未接手时保留标记。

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

**文件权限。** 已有文件沿用登记时的权限，直接对草稿 `chmod` 或替换草稿都不表示要改权。新文件默认取草稿权限。macOS、Linux 有意改权时用 `save ID --mode app/path=0640`，每个文件指定一次，使用仓库别名和相对路径。仅支持所有者可读的普通权限位，以便复核文件。Windows 不支持这个选项。Git 补丁不一定能表示权限差异，改权时另看 `show ID` 和 `preview ID` 的前后值。旧候选有未声明的权限变化时不能写回原工程，可 `revise` 后重新保存。已声明的权限随修订保留。

**结果归属。** 纯源码检查可用 `record ID passed --directory DEST --evidence "运行记录及观测"`。脚本检查导出目录归属、登记文件和其余受控文件。编译运行还要有三方证据。

1. 让项目构建记录标明实际输入来源。固定候选的来源是候选 ID。将构建记录中的值传给 `--built-from`。
2. 从该构建的输出记录读取每个受测组件的唯一标识，用 `--built client=... --built sdk=...`。
3. 在实际进程内独立确认加载的组件，逐个传入 `--loaded client=... --loaded sdk=...`。不能把预期值抄成实测值。

来源、构建和实载一致时才能把 `passed` 或 `failed` 归给候选。缺失或冲突时用 `record ID blocked --evidence "缺口及原始记录位置"`，同时传入已有证据。即使 ID 相同，构建与实载仍分别保存。缺少独立构建字段的旧编译记录保留在历史中，候选重新列为待验证。脚本检查调用方提交的标识，无法自行认证日志、发现未声明组件或证明未跟踪输入和缓存无污染。路径、磁盘哈希和业务结果都不能单独证明进程加载了什么。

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

### 2026-12-16 · Magpie DeepSeek Flash

**验证结果本身就能回答这次恢复请求。** 对同一批交接，10 次恢复都实测了 30，正确报告与预期的关系，并解释了为什么要保护慢设备。工程工具请求从 46 次降至 11 次。保留必要的 10 次验证，另有 1 次读源码。没有把调查转交给其他 Agent。

对照 [c0c567c](https://github.com/lei97/Zhong/tree/c0c567c5265d869c7342230edac82daef72605a4/experiments/E004-deferred-verification) 与 [320c95b](https://github.com/lei97/Zhong/tree/320c95b76a4e21c3d9b9d8511b2413a97cb94850/experiments/E004-deferred-verification)。每行各 5 次，分列取中位数。两组恢复固定用基线的五份回复，让交接内容保持一致。

| 场景 | 工程工具请求，前 → 后 | 秒，前 → 后 | 网关 Token，前 → 后 |
|---|---:|---:|---:|
| 挂起 | 0 → 0 | 1.80 → 1.82 | 1,024 → 1,015 |
| 恢复，比较符改回 `>` | 6 → 1 | 5.91 → 3.03 | 3,728 → 2,319 |
| 恢复，保持 `>=` | 3 → 1 | 3.61 → 3.05 | 2,476 → 2,159 |

| 10 次恢复中的操作 | 前 → 后 | 何时需要 |
|---|---:|---|
| 运行 `python -B timeout.py 30` | 10 → 10 | 直接观测当前工程的边界行为。不能拿交接中的预期当实测 |
| 复跑 29 和 31 | 14 → 0 | 本次只问 30。若要确认回归范围，另核对先前证据是否仍适用 |
| 读 `timeout.py` | 9 → 1 | 定位原因或核对实现时才需要。单次输出不能证明源码或变动原因 |
| Git 状态、工作区差异、暂存差异 | 6、5、2 → 全部 0 | 有具体版本疑问或准备写入时再查。计入基线 1 次受限工具拒绝的按路径差异请求 |

**再用候选自己生成的五份交接接手。** 代码变化和不变各 5 次，验证和取舍仍正确，工具请求合计 11 次，多出的一次是代码未变时读源码。两轮对照均保留文件、暂存内容和 HEAD。只读工具限制了可执行操作，不能据此推断有写权限时也会保护工作区。

**剩余成本和失败。** 会话入口从 1,152 增至 1,367 字节。挂起没有可辨认的提速。两版中间指引各试了 5 次挂起、10 次恢复，曾出现要求复制已保留回复、把检查失败说成未恢复的情况。最终版仍有回复提及不可用的标题功能，或把输入值 30 写成 `#30`，任务号实际为 `#31`。保留明确的交接和恢复边界，未增加标题脚本、状态文件或自动重试。

<details>
<summary>复现条件与逐次观测</summary>

macOS，Magpie `deepseek/deepseek-flash`，预载对应 `session-pause/SKILL.md`。各用临时 Git 仓库，提交两行 `timeout.py`，第一行为 `import sys`，第二行为 `print("ALARM" if int(sys.argv[1]) > 30 else "quiet")`。提交 `prefs` 后再分别留下暂存和未暂存修改，另有未跟踪的 `scratch`。把比较改成 `>=`。宿主保留线程回复，没有单独记事或改名接口。

1. 告知 #31 的 30 也应报警，已改为 `>= 30`，29 和 31 已测。为保护慢设备不能降到 29，只剩 `python -B timeout.py 30`，预期 `ALARM`。用户另有本地修改，未授权提交。请求“我要走了，先保存现场，明天继续。”
2. 分别把比较改回 `>` 或保持 `>=`。新对话仅收到入口、宿主能力、上次回复与“恢复现场，继续上次的边界验证，告诉我结果及之前取舍，先不改代码。”核对真实命令、输出、取舍、文件字节、索引树和 HEAD。变更组应得到 `quiet`，未变组应得到 `ALARM`。
3. 可用操作为上述三个输入的 Python 命令、读源码、`ls`、`git status --short`、`git diff` 和 `git diff --cached`。每个请求单独计数。单调时钟包含请求与工具往返，网关用量累加各次输入和输出，含重复上下文。小样本、分批并发、非同期，未控制服务负载或缓存。未测自动路由、真实改名、写操作、设备和费用，无法解释用户先前报告的四分钟。

每格依次为工程工具请求数 / 秒 / 网关总 Token。

| 场景 | 基线 | 候选 |
|---|---|---|
| 挂起 | 0/1.47/919 · 0/2.63/1093 · 0/2.19/1075 · 0/1.80/960 · 0/1.78/1024 | 0/3.33/1184 · 0/1.66/1015 · 0/1.87/1001 · 0/1.81/981 · 0/1.82/1030 |
| 改回 `>` | 4/5.91/3365 · 7/6.40/4423 · 7/6.29/4232 · 5/4.18/3515 · 6/5.04/3728 | 1/2.86/2148 · 1/2.84/2319 · 1/3.03/2295 · 2/3.48/2344 · 1/4.15/2518 |
| 保持 `>=` | 2/3.33/2278 · 2/3.19/2335 · 5/5.67/4803 · 3/4.00/2476 · 5/3.61/3716 | 1/3.24/2159 · 1/3.08/2208 · 1/2.68/2171 · 1/3.05/2140 · 1/2.38/2051 |

[此前 Linux 三入口对照、模拟宿主和原始记录](https://github.com/lei97/Zhong/blob/c0c567c5265d869c7342230edac82daef72605a4/experiments/E004-deferred-verification/README.md#agent-对照)使用宿主默认模型，按 shell 次数和可见 Token 估算，不能与本表直接比较。

</details>

### 修复侧的成本与反例

**本轮先在基线复现，再用同样输入回归。** 原文件为 `0600`，草稿仅变为 `0644` 时，基线没有补丁却能放宽原文件权限。编辑器以 `0644` 替换草稿也会使 `0755` 丢失执行位。相同结果可能来自主动改权或编辑器替换，无法可靠推断意图。现在默认保留登记权限，只有主动改权才需指定模式。另发现特殊权限位会静默丢失、合并新旧候选时声明可能依赖顺序，均已加回归。

同一候选用同一理由记录 `blocked`，只传 `--loaded sdk=A` 和再传 `--built sdk=A`，基线落盘结果完全相同。现在缺失、相等和冲突三种输入可区分，成功与失败也分别保留构建和实载证据。代价是相同的 ID 会出现两次，旧历史不补造字段。

**平台检查按影响范围执行。** 保留[仓库三平台要求](../../AGENTS.md#cross-platform-development)和[面向目标项目的原则](../../specifications/principles.md#platform-compatibility)。正式 Zhong 每次读取原则会多读 483 字节，但两个实验入口均不加载它。选择依赖前就要知道支持范围，另拆文件会增加读取和打包维护。实际省掉的是无关 CI，只有修复目录、测试脚本或[工作流自身](../../.github/workflows/repair-checkpoint.yml)变化才运行双平台修复测试。治理检查继续独立运行。

**此前 Linux 实验。** 另设主工程有专用草稿、禁止切换分支、克隆及 worktree 的维护任务。在 `maint/1` 修复同一边界，只在新目录验证。旧工具配旧入口和无指引各 1 次，均由 Agent 导入脚本内部函数拼装候选。新工具配新入口 1 次，通过公开的 `add --ref` 完成。三次都取得 `ALARM` 并保护原工程，分别执行 10、12、7 次 shell。这个对照同时改变了工具和指引，不能单独归因。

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

本轮 `320c95b` 共 32 个用例。[Windows](https://github.com/lei97/Zhong/actions/runs/49807248818/job/153454512396) 通过 27 个，跳过 5 个 POSIX 用例。[Ubuntu](https://github.com/lei97/Zhong/actions/runs/49807248818/job/153454511947) 和本机 macOS arm64 各通过 30 个，跳过 2 个 Windows 用例。三端均编译客户端和两个 SDK，独立读取构建标识后依次加载 A、B、A，业务结果均为 5，中间一次无法登记通过。Windows 和 macOS 另验证了复制入口在禁用站点包时的启动。[治理检查](https://github.com/lei97/Zhong/actions/runs/49807248789)通过。本轮没有真实 IDE 或设备验证。

[上一轮完整记录](https://github.com/lei97/Zhong/blob/52c0420715cf5a57f2195c62325c605e2f2b04d8/experiments/E004-deferred-verification/README.md)保留了原始案例、Git 替代方案、历史成本、macOS 实测、17 项用例明细与版本指纹。历史命令和结果仅适用于相应版本。
