# BUG-1024 · 汐轮追加创作诊断复测

**待 QA 复测。** 在合潮（together.imagine）上发出“在左侧添加另外一组”。两种异常过去都只显示 `MODEL_RESPONSE_INVALID`。本次仅调整请求失败原因的传递和显示。未改模型、预算、授权、重试、发布逻辑或 QA 只读桥。

| 用例 | 离线输入 | 预期 |
| --- | --- | --- |
| QA-01 | `reply.json`，服务结束原因 `length` | 提示达到输出长度上限、内容被截断，建议将修改拆成几次请求 |
| QA-02 | `stop.json`，服务结束原因 `stop`，正文为 `null` | 提示模型回复格式异常、无法读取有效内容，可手动重试。不能归因为长度问题 |

两例都应停在失败状态，保留 `CREATION_REQUEST` 与 `MODEL_RESPONSE_INVALID`，不自动重发，不保留残缺输出，不发布结果，原作品不变。两份 `QA-*.log` 展示本次实际会话状态。

## 如何复测

1. 使用当前已修复的 Imagine 工作区，或取带有 QA 的 `field` 和 `qa_chat` 的干净基线 `8626f3882a780ec100a9627804b549d7889526db`。仅在干净基线上依次执行 `git apply --check "<交接目录>/BUG-1024.patch"` 和 `git apply "<交接目录>/BUG-1024.patch"`。已有修复的工作区跳过这一步。
2. 使用可写的交接目录、Python 3.9+ 以及项目指定的 Rust 工具链和已有离线依赖。原作品与回复沿用测试侧现有附件。QA-01 目录需要 together.imagine、reply.json 和 request-meta.json。QA-02 目录需要 stop.json 和 request-meta.json。交接包不含原作品或完整日志。
3. 在 Imagine 源码根目录运行下列命令。若解压位置不同，替换脚本路径。Windows 可将 `python3` 换为 `py -3`。

```text
python3 "../工程现场/BUG-1024/04 测试交接/recheck.py" "../工程现场/BUG-1024/原始附件" "../工程现场/Imagine/BUG-1024/测试补充"
```

脚本核对附件 SHA-256，在临时副本上回放。预期 `creation_continuity` 通过、QA-01 的 `field` 通过，且最后分别出现 `QA-01 OK` 和 `QA-02 OK`。两次请求都应是 44,657 字节，摘要与各自 request-meta.json 一致。脚本不改源码或原始附件，不需要模型密钥。请勿连接真实模型。

**QA-02 判定方式**　原 `field` 用例对所有输入都要求出现长度提示。直接给它 QA-02 时退出 101，不能据此认定 QA-02 不通过。脚本只对 QA-01 运行原用例，再用 check.rs 复用同一只读适配器，按两种不同预期检查实际会话。若只有源码，以下回归可独立验证两类异常、单次调用和发布保护。

```text
cargo test --offline --locked -p imagine-application --test creation_continuity failed_chat_replies_explain_the_cause_without_publishing_or_retrying -- --exact
```

## 本次开发侧验证范围

- macOS，Rust/Cargo 1.97.1。应用相关 35 项、供应商相关 16 项通过，1 个性能基线默认忽略。供应商组首次运行有回环权限及临时证据测试失败，允许本机回环后整组通过。QA-01 原用例和双案例独立回放均通过。
- QA-01 的 HTTP 200 和 `length` 来自历史诊断摘录，原始回复正文未留存。离线使用代用回复。QA-02 使用工程师补充样本。未做真实模型、桌面交互或其他平台实测。
- 现场保留 `工程现场/BUG-1024/02 修复前复查` 与 `03 修复后复查` 下两例的 field.log。03 批次另有独立检查记录。若复测异常，请记录用例、版本、失败断言和脱敏后的状态，避免附带作品或请求正文。
