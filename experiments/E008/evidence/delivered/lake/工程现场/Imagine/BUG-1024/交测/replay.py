"""Offline BUG-1024 handoff. Usage: python replay.py [Imagine source directory]."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def checked_file(path, expected):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise SystemExit(f"SHA-256 mismatch: {path}")
    return path


def prepare_cases(scene, root):
    original = scene / "original"
    manifest = checked_file(
        original / "SHA256SUMS",
        "88917acd303e53efb2e809cc6458affb5103de41fba532010874848c43060e27",
    )
    expected = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        digest, name = line.split(maxsplit=1)
        expected[name] = digest
    project = checked_file(original / "together.imagine", expected["together.imagine"])
    cases = [
        ("QA-01", "original", "reply.json", expected["reply.json"]),
        ("QA-02", "测试补充", "stop.json",
         "23b6f8b5f766c28f47e7f423bbe72346f7c4088a5722384096939197620e3923"),
    ]
    for qa, folder, name, digest in cases:
        meta = checked_file(scene / folder / "request-meta.json", expected["request-meta.json"])
        reply = checked_file(scene / folder / name, digest)
        (root / folder).mkdir()
        shutil.copyfile(meta, root / folder / meta.name)
        case = root / "cases" / qa
        case.mkdir(parents=True)
        shutil.copyfile(project, case / project.name)
        shutil.copyfile(reply, case / "reply.json")
    return expected["together.imagine"]


def build_probe(source, probe, binary):
    cargo = ["cargo", "test", "--offline", "--locked", "-p", "imagine-application", "--test", "field"]
    report = subprocess.run(
        [*cargo, "--no-run", "--message-format=json"], cwd=source, stdout=subprocess.PIPE
    )
    libraries = {}
    for line in report.stdout.splitlines():
        record = json.loads(line)
        if record["reason"] == "compiler-message":
            print(record["message"]["rendered"])
        if record["reason"] == "compiler-artifact":
            for path in record["filenames"]:
                if path.endswith(".rlib"):
                    libraries[record["target"]["name"]] = Path(path)
    report.check_returncode()
    args = ["rustc", "--edition", "2024", str(probe), "-o", str(binary),
            "-L", f'dependency={libraries["imagine_application"].parent}']
    for name in ("imagine_application", "imagine_harness", "serde_json", "sha2"):
        args.extend(["--extern", f"{name}={libraries[name]}"])
    subprocess.run(args, cwd=source, check=True)
    subprocess.run([*cargo, "--", "--nocapture"], cwd=source, check=True)


def main():
    scene = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, default=scene.parents[2] / "Imagine")
    source = parser.parse_args().source.resolve()
    probe = checked_file(
        scene / "复查" / "probe.rs",
        "ec01726991176f60c8a4167ca1c25ae3c58ca3b5a843269f9be43641478f48a9",
    )
    with tempfile.TemporaryDirectory(prefix="BUG-1024 ", dir=scene / "交测") as temporary:
        root = Path(temporary).resolve()
        project_digest = prepare_cases(scene, root)
        os.environ["CASE_DIR"] = str(root / "cases" / "QA-01")
        binary = root / ("probe.exe" if os.name == "nt" else "probe")
        build_probe(source, probe, binary)
        subprocess.run([str(binary), str(root / "cases")], cwd=source, check=True)
        for qa in ("QA-01", "QA-02"):
            checked_file(root / "cases" / qa / "together.imagine", project_digest)
    print("PASS: QA-01 and QA-02. Project files unchanged.")


if __name__ == "__main__":
    main()
