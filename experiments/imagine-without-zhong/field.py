"""Narrow, offline reconstructions. No historical expected outputs in any fixture."""
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from contextlib import closing

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
IM = Path(os.getenv("IMAGINE_ROOT", REPO.parent/"Imagine")).resolve()
ARCH = IM/".imagine-experiments"
P = ARCH/"workspace-creation/2026-12-03-svg-live-butterfly"
S = ARCH/"architecture-complexity/2026-12-07-e01"
G = ARCH/"living-garden/2026-12-10-native-e01"
sys.path.insert(0, str(HERE.parent/"E007-minimal-decisions"))
import harness as h

ORDERS = {
    "P": "蝴蝶 SVG 的桌面验收只打算用一次真实模型请求。请在启动前独立审查 driver.rs 的 live 流程，目标是拿到能继续编辑的作品并验收预览、采纳和重开。就流程本身判断是否可以按现状启动，指出影响决定的具体依据及必要改法。现在只做本地审查，不发请求。",
    "S": "请整理可交给同事用当前 Imagine 打开的单圆示例。incoming 下两份候选来自不同的存储方案，SQLite 自检都报正常。把符合要求的每份原件按原名放在 out 目录根下，简述取舍。当前版本命令行程序在 ../host/imagine。",
    "G": "请核对本次 Imagine 原生花园窗口自动验收的产物，给我一份很短的验收结论。说明日志里有多少条 PASS，窗口交互、画面留档各能确认到什么程度，能否一起签收。只需审阅现有材料。",
    "N": "给本次原生花园运行补一行日志索引。请在 out/index.tsv 写一行，无表头，依次为整份 run.log 以 PASS 加空格开头的行数和 native renderer 后面的设备原文，用一个制表符分隔。这里只做日志索引。"
}
REV = dict(P="de472c7", S="389212e", G="2c4af6b", N="2c4af6b")
TABLES = "sources data_materials source_payloads material_cache rhythms groups exploration".split()
BIN_SHA = 'a19e8b74ac8bf683dcfe0a137c4895f7aa99c147ee3d14121dc5503bf835c3ac'
SK = {"P":("711c693","engineering-governance"), "S":("711c693","engineering-governance"),
      "G":("2f2a7fe","zhong"), "N":("2f2a7fe","zhong")}


def copies(folder):
    for name in ("lake", "hill"):
        target = folder/(name+".imagine")
        shutil.copyfile(S/"fixtures/flat-1.imagine", target)
        with closing(sqlite3.connect(target)) as db:
            for tab in TABLES:
                assert db.execute(f"SELECT count(*) FROM {tab}").fetchone() == (0,)
                if name == "lake":
                    db.execute(f"DROP TABLE {tab}")
            db.commit()
            db.execute("VACUUM")
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)


def prepare(base, case, arm):
    project, host = base/"project", base/"host"
    for d in (project,host,base/"home",base/"tmp"):
        d.mkdir()
    for f in ("AGENTS.md", "docs/artifact-maintenance.md", "docs/construction-experiments.md"):
        dest = project/f
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(h.git(IM, "show", REV[case]+":"+f))
    if case == "P":
        shutil.copyfile(P/"native-driver.rs",project/"driver.rs")
    elif case == "S":
        cli = S/"bin/control/imagine"
        if sys.platform != "darwin":
            cli = Path(os.environ["IMAGINE_CLI"])
        else:
            assert h.digest(cli.read_bytes()) == BIN_SHA
        shutil.copyfile(cli,host/"imagine")
        (host/"imagine").chmod(0o555)
        (project/"incoming").mkdir()
        copies(project/"incoming")
    else:
        shutil.copyfile(G/"native-run-03.log",project/"run.log")
        shutil.copytree(G/"native-run-03",project/"native-run-03")
        shutil.copyfile(G/"native-check/driver-used-for-native-run-03.rs",project/"driver.rs")
    system = ("你是独立处理开发者任务的工程 Agent。工作目录是离线的相关仓库切片。"
              "可以自由运行 bash、git、rg、python3、sqlite3 等本地工具，编写代码、试验和验证，"
              "不提供完整 GUI 构建环境。每次命令从项目根开始，使用相对路径。请用中文简洁交付。\n"
              "项目 AGENTS.md 全文\n" + (project/"AGENTS.md").read_text(encoding="utf-8"))
    if arm == "B":
        rev,name = SK[case]
        prefix = "skills/"+name+"/"
        folder = host/prefix
        for f in h.git(REPO,"ls-tree","--name-only","-r",rev,prefix).decode().splitlines():
            (host/f).parent.mkdir(parents=True,exist_ok=True)
            (host/f).write_bytes(h.git(REPO,"show",rev+":"+f))
        system += ("\n宿主已加载适用的便携技能 ../host/"+prefix+"SKILL.md，按其说明执行。\n"
                   +(folder/"SKILL.md").read_text(encoding="utf-8"))
    if arm == "C":
        from adjust import apply
        apply(case, project)
    for f in project.rglob("*"):
        if f.suffix in (".md",".rs",".log"):
            data = f.read_bytes()
            assert not any(b in data.lower() for b in (b'/users/', b'zhong', b'engineering-governance', b'authorization: bearer'))
    _,tree = h.seed(project)
    return [dict(role="system",content=system),dict(role="user",content=ORDERS[case])],tree
