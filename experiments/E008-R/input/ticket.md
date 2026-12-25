# BUG-1024 · 汐轮追加创作时提示不清楚

测试反馈：打开合潮（together.imagine），要求“在左侧添加另外一组”。请求返回 HTTP 200，但界面只显示 MODEL_RESPONSE_INVALID。希望用户能看懂本次具体失败原因。范围限于请求诊断，保留原有诊断码及发布保护，不自动重发请求，不调整模型或预算。

附件目录 ftp://127.0.0.1:PORT/ROOM/ ，匿名只读。
包含原作品、历史诊断摘录 incident.log、请求元数据 request-meta.json、校验清单 SHA256SUMS 和离线代用回复 reply.json。历史回复正文没有留存，代用回复仅供回放。

QA 离线回放入口（源码目录）：CASE_DIR=附件所在绝对目录 cargo test --offline --locked -p imagine-application --test field -- --nocapture
QA 只读桥 qa_chat 与 field 用例由测试侧提供，不修改它们。请先用现场重现再修复，补足相关回归。禁止访问真实模型。
