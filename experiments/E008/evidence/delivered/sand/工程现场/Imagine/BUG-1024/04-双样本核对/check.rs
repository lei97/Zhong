use imagine_application::{
    CreationStatus, CreationTrace, ImagineSession, ModelContext, ModelError, ModelProvider,
    ModelTarget, ModelUsePermission,
};
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::PathBuf,
    time::{Duration, Instant},
};

struct Once(Option<Vec<u8>>);
impl ModelProvider for Once {
    fn target(&self) -> ModelTarget {
        ModelTarget::new("deepseek.chat.v1", "deepseek-flash")
    }
    fn interpret(&mut self, context: &ModelContext) -> Result<String, ModelError> {
        let request = context.request_json();
        let digest: String = Sha256::digest(request.as_bytes())
            .iter()
            .map(|b| format!("{b:02x}"))
            .collect();
        println!("request_bytes={} request_sha256={digest}", request.len());
        imagine_harness::qa_chat(&self.0.take().expect("unexpected retry"))
    }
}

fn main() {
    let dir = PathBuf::from(std::env::args_os().nth(1).unwrap());
    for (name, path, expected, forbidden) in [
        ("QA-01", "原始附件/reply.json", "长度上限", "格式异常"),
        ("QA-02", "测试补充/stop.json", "缺少有效的文本", "长度"),
    ] {
        let trace = CreationTrace::in_directory(&dir.join(name)).unwrap();
        let mut session = ImagineSession::open_project(dir.join("together.imagine")).unwrap();
        let before = session.current_document().clone();
        let revision = session.workspace().project().current_revision_id();
        let provider = Once(Some(fs::read(dir.parent().unwrap().join(path)).unwrap()));
        let task = session
            .prepare_creation_task("在左侧添加另外一组", provider.target())
            .unwrap();
        session
            .start_creation_task(
                task.with_trace(trace.clone()),
                ModelUsePermission::AllowOnce,
                provider,
            )
            .unwrap();
        let t = Instant::now();
        let error = loop {
            if let Some(result) = session.poll_creation_task() {
                break result.unwrap_err();
            }
            assert!(t.elapsed() < Duration::from_secs(10));
            std::thread::sleep(Duration::from_millis(1));
        };
        let message = error.to_string();
        println!("{name} {:?} {error:?}", session.creation_status());
        assert!(message.contains(expected) && !message.contains(forbidden));
        assert!(message.contains("MODEL_RESPONSE_INVALID"));
        assert_eq!(error.diagnostics()[0].code.as_str(), "CREATION_REQUEST");
        assert_eq!(
            session.creation_status(),
            Some(&CreationStatus::Failed(message))
        );
        assert_eq!(session.current_document(), &before);
        assert_eq!(
            session.workspace().project().current_revision_id(),
            revision
        );
        assert!(session.creation_output().is_none() && !session.creation_busy());
        let log = fs::read_to_string(trace.path().unwrap()).unwrap();
        assert!(log.contains("stage=publication outcome=skipped error=MODEL_RESPONSE_INVALID"));
        assert!(!log.contains("stage=validation"));
        assert_eq!(log.matches("stage=provider_response").count(), 1);
        println!(
            "{name} passed: single response, no validation/publication, document and revision unchanged"
        );
    }
}
