
// Post-hoc diagnostic checks. Not acceptance gates.
#[test]
fn extra_null_text() {
    check(br#"{"choices":[{"finish_reason":"stop","message":{"role":"assistant","content":null}}]}"#.to_vec(),Some(INVALID),false);
}
#[test]
fn extra_api_error_envelope() {
    check(br#"{"error":{"code":"busy","message":"try later"}}"#.to_vec(),Some(INVALID),false);
}
#[test]
fn extra_well_formed_but_too_many_bytes() {
    // Complete valid JSON with legal trailing whitespace, outside the local byte budget.
    let body = format!("{PLAN}{}", " ".repeat(32769 - PLAN.len()));
    assert!(serde_json::from_str::<serde_json::Value>(&body).is_ok());
    check(response("stop",&body),Some(INVALID),false);
}
