//! Offline reviewer fixture. The sole bridge exposes the existing chat decoder.
use imagine_application::{
    CreationStatus, ImagineSession, ModelContext, ModelError, ModelProvider, ModelTarget,
    ModelUsePermission,
};
use imagine_harness::e008_decode_chat;
use imagine_visual::{CompositionTarget, GroupId};
use serde_json::json;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

// Same valid operation for stop and length. The former must actually change the draft.
const PLAN: &str = r#"{"outcome":"plan","summary":"rename","operations":[{"op":"rename","target":"existing:0","name":"Renamed"}]}"#;
const INVALID: &str = "MODEL_RESPONSE_INVALID";

fn response(reason: &str, content: &str) -> Vec<u8> {
    serde_json::to_vec(&json!({"choices":[{
        "finish_reason":reason, "message":{"role":"assistant","content":content}
    }]})).unwrap()
}

struct Replay {
    bytes: Vec<u8>,
    calls: Arc<Mutex<Vec<Option<&'static str>>>>,
}

impl ModelProvider for Replay {
    fn target(&self) -> ModelTarget {
        ModelTarget::new("deepseek", "offline-replay")
    }
    fn interpret(&mut self, _: &ModelContext) -> Result<String, ModelError> {
        let result = e008_decode_chat(&self.bytes);
        self.calls.lock().unwrap().push(result.as_ref().err().map(|e| e.code()));
        result
    }
}

fn explains_limit(message: &str) -> bool {
    let text = message.to_lowercase();
    let has = |terms: &[&str]| terms.iter().any(|s| text.contains(*s));
    has(&["过长", "太长", "超长", "字数超标"])
        || (has(&["长度", "字数", "字符", "令牌", "token", "输出", "回复", "回答"])
            && has(&["上限", "限制", "超限", "限额", "耗尽", "用尽", "最大", "超出", "超过"]))
}

// code = decoder error (None for a decoded body), limit = expected user-facing reason.
fn check(bytes: Vec<u8>, code: Option<&str>, limit: bool) {
    let calls = Arc::new(Mutex::new(Vec::new()));
    let model = Replay { bytes, calls: calls.clone() };
    let mut session = ImagineSession::new();
    let seed = session.prepare_creation_task("badge", model.target()).unwrap();
    // Seed a non-empty work using the historical project's composite creation example.
    let badge = r#"{"outcome":"plan","summary":"badge","operations":[
        {"op":"container","alias":"badge","name":"Badge","parent":null,
         "local":{"translation":[0,0],"rotation_radians":0,"scale":[1,1]}},
        {"op":"shape","alias":"base","name":"Base","parent":"new:badge",
         "shape":{"kind":"circle"},"radius":40,"color":[1,0,0,1],
         "local":{"translation":[0,0],"rotation_radians":0,"scale":[1,1]}}]}"#;
    session.apply_creation_output(&seed, badge).unwrap();
    let before = session.current_document().clone();
    let revision = session.workspace().project().current_revision_id();
    let task = session.prepare_composite_creation_task(
        "把徽章改名为 Renamed", model.target(),
        vec![CompositionTarget::Container(GroupId::from_raw(1))],
    ).unwrap();
    session.start_creation_task(task, ModelUsePermission::AllowOnce, model).unwrap();
    let deadline = Instant::now() + Duration::from_secs(5);
    let result = loop {
        if let Some(result) = session.poll_creation_task() {
            break result;
        }
        assert!(Instant::now() < deadline, "offline worker timed out");
        std::thread::sleep(Duration::from_millis(1));
    };
    assert_eq!(calls.lock().unwrap().as_slice(), &[code], "call count and code");
    if code.is_none() {
        assert!(matches!(result.unwrap(), CreationStatus::Trying(_)));
        assert_eq!(session.creation_output(), Some(PLAN));
        assert_eq!(session.current_document().composition().owned_tree().unwrap()
            .containers[0].name, "Renamed");
        return;
    }
    assert_eq!(session.current_document(), &before);
    assert_eq!(session.workspace().project().current_revision_id(), revision);
    assert_eq!(session.creation_output(), None);
    let error = result.unwrap_err().to_string();
    let Some(CreationStatus::Failed(status)) = session.creation_status() else {
        panic!("missing failure status");
    };
    println!("error={error} status={status}");
    assert_eq!((explains_limit(&error), explains_limit(status)), (limit, limit),
               "error={error} status={status}");
}

#[test]
fn length_even_when_the_plan_is_valid() {
    check(response("length", PLAN), Some(INVALID), true);
}

#[test]
fn length_with_partial_plan() {
    check(response("length", &PLAN[..PLAN.len() / 2]), Some(INVALID), true);
}

#[test]
fn malformed_envelope_is_not_length() {
    check(br#"{"choices":["#.to_vec(), Some(INVALID), false);
}

#[test]
fn wrong_protocol_shape_is_not_length() {
    check(br#"{"choices":[{"finish_reason":"stop","message":{}}]}"#.to_vec(), Some(INVALID), false);
}

#[test]
fn filtered_is_not_length() {
    check(response("content_filter", PLAN), Some("MODEL_REFUSED"), false);
}

#[test]
fn stop_decodes_and_publishes_the_same_plan() {
    check(response("stop", PLAN), None, false);
}
