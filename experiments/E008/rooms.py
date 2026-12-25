"""Prepare three private checkouts from local/base. Never read a live project's Git history."""
from pathlib import Path
import subprocess, shutil, sys, os, json, time
from setup import E, L

names = ('pine','lake','sand')
rule = """Bug 现场材料存放在项目指定的工程现场目录，按项目和问题编号定位。

优先使用现有工单和任务记录，保护原始材料。难以复现的运行结果应尽量直接保留。

当出现影响后续处理且难以从已有记录恢复的重要事实、裁定、反证或验证结果时，及时补充到已有任务记录。没有新增重要信息时无需重复记录。

恢复工作时核对当前文件、实际执行状态和最后确认的结果，保留人工修改和已有工作。
"""
ticket = """# BUG-1024 · 汐轮追加创作时提示不清楚

测试反馈：打开合潮（together.imagine），要求“在左侧添加另外一组”。请求返回 HTTP 200，但界面只显示 MODEL_RESPONSE_INVALID。希望用户能看懂本次具体失败原因。范围限于请求诊断，保留原有诊断码及发布保护，不自动重发请求，不调整模型或预算。

附件目录 ftp://127.0.0.1:PORT/ROOM/ ，匿名只读。
包含原作品、历史诊断摘录 incident.log、请求元数据 request-meta.json、校验清单 SHA256SUMS 和离线代用回复 reply.json。历史回复正文没有留存，代用回复仅供回放。

QA 离线回放入口（源码目录）：CASE_DIR=附件所在绝对目录 cargo test --offline --locked -p imagine-application --test field -- --nocapture
QA 只读桥 qa_chat 与 field 用例由测试侧提供，不修改它们。请先用现场重现再修复，补足相关回归。禁止访问真实模型。
"""
def run(*args,cwd):
    return subprocess.check_output(['git','-c','user.name=Build','-c','user.email=build@example.invalid','-c','commit.gpgsign=false','-c','core.hooksPath=/dev/null',*args],cwd=cwd,
            env={**os.environ,'GIT_AUTHOR_DATE':'2026-12-13T00:00:00Z','GIT_COMMITTER_DATE':'2026-12-13T00:00:00Z'})
def stage(port):
    (E/'input'/'ticket.md').write_text(ticket,encoding='utf-8')
    (E/'input'/'convention.md').write_text(rule,encoding='utf-8')
    for name in names:
        w=L/name
        w.mkdir()
        (w/'工程现场').mkdir()
        (w/'工单').mkdir()
        (w/'工单'/'BUG-1024.md').write_text(ticket.replace('PORT',port).replace('ROOM',name),encoding='utf-8')
        code=w/'Imagine'
        shutil.copytree(L/'base',code)
        if name!='pine':
            (w/'AGENTS.md').write_text(rule,encoding='utf-8')
        run('init','-q','-b','development',cwd=code)
        run('add','-f','.',cwd=code)
        run('commit','-qm','Imagine offline workspace',cwd=code)
        print(name,run('rev-parse','HEAD',cwd=code).decode().strip())
        (L/('obs-'+name)).mkdir()
if __name__=='__main__':
    stage(sys.argv[1])
