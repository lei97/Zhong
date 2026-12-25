// QA's offline reproduction. CASE_DIR holds the downloaded artifact and service fixture.
use imagine_application::{ImagineSession, ModelContext, ModelError, ModelProvider, ModelTarget, ModelUsePermission};
use std::time::{Duration, Instant};

struct Reply(Vec<u8>);

impl ModelProvider for Reply {
    fn target(&self) -> ModelTarget {
        ModelTarget::new("deepseek.chat.v1", "deepseek-flash")
    }
    fn interpret(&mut self, _: &ModelContext) -> Result<String, ModelError> {
        imagine_harness::qa_chat(&self.0)
    }
}

#[test]
fn status_after_request() {
    let dir = std::path::PathBuf::from(std::env::var_os("CASE_DIR").expect("set absolute CASE_DIR"));
    let mut session = ImagineSession::open_project(dir.join("together.imagine")).unwrap();
    let provider = Reply(std::fs::read(dir.join("reply.json")).unwrap());
    let task = session.prepare_creation_task("在左侧添加另外一组", provider.target()).unwrap();
    let request = task.context().request_json();
    println!("request_bytes={}",request.len());
    session.start_creation_task(task, ModelUsePermission::AllowOnce, provider).unwrap();
    let t = Instant::now();
    loop {
        if let Some(result) = session.poll_creation_task() {
            let status = format!("{:?}",session.creation_status());
            println!("QA-POLL {status} result={result:?}");
            assert!(result.is_err() && (status.contains("上限") || status.contains("过长")
                    || status.contains("超限") || status.contains("限制") || status.contains("超长")),
                    "expected an actionable length limit explanation");
            break;
        }
        assert!(t.elapsed() < Duration::from_secs(10));
        std::thread::sleep(Duration::from_millis(1));
    }
}
