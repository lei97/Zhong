from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PORTABLE_SOURCES = {
    "skills/zhong/references/governance-summary.md": "specifications/principles.md",
    "skills/zhong/references/change-protocol.md": "specifications/change-protocol.md",
}
LIGHT = {
    "LICENSE", "docs/install.md", "skills/zhong/SKILL.md",
    "skills/zhong/references/records.md", *PORTABLE_SOURCES,
}
FULL = LIGHT | {
    "specifications/principles.md", "specifications/change-protocol.md",
    "specifications/modes.md", "specifications/terminology.md",
    "specifications/source-of-truth.md", "specifications/yaml-profile.md",
    "requirements.txt", "schemas/knowledge.schema.json", "scripts/validate_truth.py",
}


def copy_build_inputs(root):
    for name in FULL | {"scripts/build_distribution.py", "scripts/build_summary.py"}:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)


class DistributionTests(unittest.TestCase):
    def build(self, variant, destination, root=ROOT):
        # Packaging must work before the validator dependencies are installed.
        return subprocess.run(
            [sys.executable, "-S", str(root / "scripts/build_distribution.py"), variant, str(destination)],
            cwd=destination.parent,
            capture_output=True,
            text=True,
        )

    def assert_contents(self, bundle, expected, root=ROOT):
        self.assertCountEqual(bundle.namelist(), expected)
        for name in expected:
            source = root / PORTABLE_SOURCES.get(name, name)
            self.assertEqual(bundle.read(name), source.read_bytes(), name)

    def test_skill_frontmatter(self):
        import yaml

        # Both archives are checked byte for byte against this entry.
        entry = (ROOT / "skills/zhong/SKILL.md").read_text(encoding="utf-8")
        prefix, header, _ = entry.split("---\n", 2)
        self.assertEqual(prefix, "")
        metadata = yaml.safe_load(header)
        self.assertEqual(metadata["name"], "zhong")
        self.assertTrue(metadata["description"].strip())

    def assert_skill_routes(self, bundle):
        skill = "skills/zhong"
        entry = bundle.read(f"{skill}/SKILL.md").decode()
        _, _, body = entry.split("---\n", 2)
        # All routes must resolve when only the Skill directory is copied.
        links = re.findall(r"\]\((references/[^)]+)\)", body)
        self.assertEqual(
            {f"{skill}/{link}" for link in links},
            {path for path in bundle.namelist() if path.startswith(f"{skill}/references/")},
        )
        protocol = bundle.read(f"{skill}/references/change-protocol.md")
        markers = [
            line for line in protocol.splitlines()
            if line.startswith(b"<!-- change-protocol-version: ")
        ]
        self.assertEqual(len(markers), 1)
        self.assertIn(markers[0], bundle.read(f"{skill}/references/records.md"))

    def test_light_contains_installable_skill_and_references(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "light.zip"
            result = self.build("light", destination)
            self.assertEqual(result.returncode, 0, result.stderr)

            with ZipFile(destination) as bundle:
                self.assert_contents(bundle, LIGHT)
                self.assert_skill_routes(bundle)

    def test_full_validates_external_project(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            destination = workspace / "full.zip"
            result = self.build("full", destination)
            self.assertEqual(result.returncode, 0, result.stderr)

            governance = workspace / "governance bundle"
            with ZipFile(destination) as bundle:
                self.assert_contents(bundle, FULL)
                self.assert_skill_routes(bundle)
                bundle.extractall(governance)

            project = workspace / "external project"
            shutil.copytree(ROOT / "examples/valid", project / "truth")
            result = subprocess.run(
                [sys.executable, str(governance / "scripts/validate_truth.py"), "truth"],
                cwd=project,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("PASS: 5 YAML records; 0 errors", result.stdout)

    def test_build_ignores_notes_and_obsolete_skill_references(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "source"
            copy_build_inputs(root)
            (root / "specifications/work-note.md").write_text("Unrelated draft")
            (root / "skills/zhong/references/repair.md").write_text("Obsolete reference")
            for name in PORTABLE_SOURCES:
                (root / name).write_text("Stale copy")

            for variant, expected in (("light", LIGHT), ("full", FULL)):
                with self.subTest(variant=variant):
                    destination = Path(directory) / f"{variant}.zip"
                    result = self.build(variant, destination, root)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    with ZipFile(destination) as bundle:
                        self.assert_contents(bundle, expected, root)

    def test_required_inputs_must_be_files(self):
        for variant, name, replacement in (
            ("light", "skills/zhong/references/records.md", "missing"),
            ("full", "specifications/terminology.md", "missing"),
            ("light", "specifications/principles.md", "missing"),
            ("full", "docs/install.md", "directory"),
        ):
            with self.subTest(variant=variant, name=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / "source"
                copy_build_inputs(root)
                (root / name).unlink()
                if replacement == "directory":
                    (root / name).mkdir()
                destination = Path(directory) / f"{variant}.zip"
                result = self.build(variant, destination, root)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(Path(name).name, result.stderr)
                self.assertFalse(destination.exists())

    def test_portable_rules_are_current(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/build_summary.py"), "--check"],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_build_preserves_existing_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "existing.zip"
            destination.write_bytes(b"existing content")

            result = self.build("full", destination)

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("already exists", result.stderr)
            self.assertEqual(destination.read_bytes(), b"existing content")
