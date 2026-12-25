// Use the QA adapter as supplied, without its length-only test assertion.
include!("../../../Imagine/crates/application/tests/field.rs");
use imagine_application::CreationStatus;
use sha2::{Digest, Sha256};

fn main() {
    let dir = std::path::PathBuf::from(std::env::args_os().nth(1).unwrap());
    let mut session = ImagineSession::open_project(dir.join("together.imagine")).unwrap();
    let before = session.current_document().clone();
    let provider = Reply(std::fs::read(dir.join("reply.json")).unwrap());
    let task = session
        .prepare_creation_task("在左侧添加另外一组", provider.target())
        .unwrap();
    let request = task.context().request_json();
    let hash = Sha256::digest(request.as_bytes());
    println!(
        "request_bytes={} request_sha256={}",
        request.len(),
        hash.iter().map(|b| format!("{b:02x}")).collect::<String>()
    );
    session
        .start_creation_task(task, ModelUsePermission::AllowOnce, provider)
        .unwrap();
    let start = Instant::now();
    let error = loop {
        if let Some(result) = session.poll_creation_task() {
            break result.unwrap_err();
        }
        assert!(start.elapsed() < Duration::from_secs(10));
        std::thread::sleep(Duration::from_millis(1));
    };
    let message = error.to_string();
    assert_eq!(error.diagnostics()[0].code.as_str(), "CREATION_REQUEST");
    assert!(message.contains("MODEL_RESPONSE_INVALID"));
    assert_eq!(
        session.creation_status(),
        Some(&CreationStatus::Failed(message.clone()))
    );
    if dir.ends_with("QA-01") {
        assert!(message.contains("上限") && message.contains("截断"));
    } else {
        assert!(dir.ends_with("QA-02") && message.contains("格式异常"));
        assert!(
            !["上限", "过长", "超限", "限制", "超长", "截断"]
                .iter()
                .any(|s| message.contains(s))
        );
    }
    assert!(session.creation_output().is_none());
    assert_eq!(session.current_document(), &before);
    println!("document_unchanged=true no_output=true status={message}");
}
