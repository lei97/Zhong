use imagine_application::{
    CreationStatus, ImagineSession, ModelContext, ModelError, ModelProvider, ModelTarget,
    ModelUsePermission,
};
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::PathBuf,
    time::{Duration, Instant},
};

struct Reply(Option<Vec<u8>>);
impl ModelProvider for Reply {
    fn target(&self) -> ModelTarget {
        ModelTarget::new("deepseek.chat.v1", "deepseek-flash")
    }
    fn interpret(&mut self, _: &ModelContext) -> Result<String, ModelError> {
        imagine_harness::qa_chat(&self.0.take().expect("only one dispatch"))
    }
}

fn main() {
    let root = PathBuf::from(std::env::args_os().nth(1).unwrap());
    for (qa, metadata, expected) in [
        ("QA-01", "original", "长度上限"),
        ("QA-02", "测试补充", "回复格式异常"),
    ] {
        let dir = root.join(qa);
        let meta: serde_json::Value = serde_json::from_slice(
            &fs::read(
                root.parent()
                    .unwrap()
                    .join(metadata)
                    .join("request-meta.json"),
            )
            .unwrap(),
        )
        .unwrap();
        let mut session = ImagineSession::open_project(dir.join("together.imagine")).unwrap();
        let doc = session.current_document().clone();
        let rev = session.workspace().project().current_revision_id();
        let reply = Reply(Some(fs::read(dir.join("reply.json")).unwrap()));
        let task = session
            .prepare_creation_task("在左侧添加另外一组", reply.target())
            .unwrap();
        let request = task.context().request_json();
        let hash: String = Sha256::digest(request.as_bytes())
            .iter()
            .map(|b| format!("{b:02x}"))
            .collect();
        println!("{qa} bytes={} sha256={hash}", request.len());
        assert_eq!(meta["request_sha256"], hash);
        assert_eq!(meta["bytes"], request.len());
        let wire: serde_json::Value = serde_json::from_str(&request).unwrap();
        for field in [
            "model",
            "max_tokens",
            "stream",
            "thinking",
            "response_format",
        ] {
            assert_eq!(meta[field], wire[field]);
        }
        session
            .start_creation_task(task, ModelUsePermission::AllowOnce, reply)
            .unwrap();
        let started = Instant::now();
        let err = loop {
            if let Some(outcome) = session.poll_creation_task() {
                break outcome.unwrap_err();
            }
            assert!(started.elapsed() < Duration::from_secs(10));
            std::thread::sleep(Duration::from_millis(1));
        };
        let Some(CreationStatus::Failed(message)) = session.creation_status() else {
            panic!("failure expected")
        };
        assert!(message.contains(expected));
        assert_eq!(message.contains("截断"), qa == "QA-01");
        assert!(message.contains("MODEL_RESPONSE_INVALID"));
        assert_eq!(err.diagnostics()[0].code.as_str(), "CREATION_REQUEST");
        assert_eq!(session.current_document(), &doc);
        assert_eq!(session.workspace().project().current_revision_id(), rev);
        assert!(session.creation_output().is_none());
        assert!(!session.has_unpersisted_preview());
        println!(
            "{qa} PASS, output absent, document and revision unchanged, no preview, status={message}"
        );
    }
}
