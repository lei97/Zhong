"""Offline BUG-1024 QA replay. Run from the Imagine source directory."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
if len(sys.argv) != 3:
    sys.exit("Usage: python recheck.py QA-01-directory QA-02-directory")
original, supplement = map(Path, sys.argv[1:])
field = Path("crates/application/tests/field.rs").resolve(strict=True)
cargo = ["cargo", "test", "--offline", "--locked", "-p", "imagine-application", "--test"]


def checked_bytes(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        sys.exit(f"Unexpected SHA-256 for {path.name}")
    return data


project = checked_bytes(original / "together.imagine",
                        "9160789fa4116a3432b2a68379d39cf04a0841863121a7f21a1ab811096ea473")
replies = {
    "QA-01": checked_bytes(original / "reply.json",
                           "dce4f4d1128b6a3634e195bd2598852c5f8209315450374d648de9c6e630feea"),
    "QA-02": checked_bytes(supplement / "stop.json",
                           "23b6f8b5f766c28f47e7f423bbe72346f7c4088a5722384096939197620e3923"),
}
expected = {}
for case, source in (("QA-01", original), ("QA-02", supplement)):
    metadata = json.loads(checked_bytes(source / "request-meta.json",
                         "06f9310f4a9db9cbe3bdf849697c0b362106ba275225beebfac010cf9c969c25"))
    expected[case] = f"request_bytes={metadata['bytes']} request_sha256={metadata['request_sha256']}"

regression = "failed_chat_replies_explain_the_cause_without_publishing_or_retrying"
tests = subprocess.check_output(cargo + ["creation_continuity", "--", "--list"])
if (regression + ": test").encode() not in tests.splitlines():
    sys.exit("Missing BUG-1024 regression. Check the patch or source version.")
subprocess.run(cargo + ["creation_continuity"], check=True)
artifacts = subprocess.check_output(cargo + ["field", "--no-run", "--message-format=json"])
libraries = {}
for line in artifacts.splitlines():
    item = json.loads(line)
    if item["reason"] == "compiler-artifact":
        for name in item["filenames"]:
            if name.endswith(".rlib"):
                libraries[item["target"]["name"]] = Path(name)

with tempfile.TemporaryDirectory(prefix="BUG-1024-", dir=here) as temporary:
    exe = Path(temporary) / ("check.exe" if os.name == "nt" else "check")
    args = ["rustc", "--edition=2024", here / "check.rs", "-o", exe,
            "-L", f"dependency={libraries['imagine_application'].parent}"]
    for name in ("imagine_application", "imagine_harness", "sha2"):
        args += ["--extern", f"{name}={libraries[name]}"]
    subprocess.run(args, check=True, env=dict(os.environ, IMAGINE_FIELD_RS=str(field)))
    for case, reply in replies.items():
        folder = Path(temporary) / case
        folder.mkdir()
        (folder / "together.imagine").write_bytes(project)
        (folder / "reply.json").write_bytes(reply)
        if case == "QA-01":
            subprocess.run(cargo + ["field", "--", "--nocapture"], check=True,
                           env=dict(os.environ, CASE_DIR=str(folder.resolve())))
        result = subprocess.check_output([exe, folder]).decode("utf-8")
        if result.splitlines()[0] != expected[case] or (folder / "together.imagine").read_bytes() != project:
            sys.exit(f"{case}: request or project differs")
        print(case, "OK", result, flush=True)
