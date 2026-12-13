from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

import yaml


ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "scripts/build_distribution.py"


class DistributionTests(unittest.TestCase):
    def build(self, variant, destination):
        return subprocess.run(
            [sys.executable, str(BUILDER), variant, str(destination)],
            cwd=destination.parent,
            capture_output=True,
            text=True,
        )

    def assert_installable_skill(self, bundle):
        skill = "skills/zhong"
        entry = bundle.read(f"{skill}/SKILL.md").decode()
        prefix, header, body = entry.split("---\n", 2)
        self.assertEqual(prefix, "")
        metadata = yaml.safe_load(header)
        self.assertEqual(metadata["name"], "zhong")
        self.assertTrue(metadata["description"].strip())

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
        for portable, canonical in (
            ("governance-summary.md", "principles.md"),
            ("change-protocol.md", "change-protocol.md"),
        ):
            self.assertEqual(
                bundle.read(f"{skill}/references/{portable}"),
                (ROOT / "specifications" / canonical).read_bytes(),
            )

    def test_light_contains_installable_skill_and_references(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "light.zip"
            result = self.build("light", destination)
            self.assertEqual(result.returncode, 0, result.stderr)

            with ZipFile(destination) as bundle:
                self.assert_installable_skill(bundle)
                self.assertEqual(set(bundle.namelist()), {
                    "LICENSE", "docs/install.md", "skills/zhong/SKILL.md",
                    "skills/zhong/references/governance-summary.md",
                    "skills/zhong/references/change-protocol.md",
                    "skills/zhong/references/records.md",
                })

    def test_full_validates_external_project(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            destination = workspace / "full.zip"
            result = self.build("full", destination)
            self.assertEqual(result.returncode, 0, result.stderr)

            governance = workspace / "governance bundle"
            with ZipFile(destination) as bundle:
                self.assert_installable_skill(bundle)
                for name in ("principles", "change-protocol", "source-of-truth", "yaml-profile"):
                    path = f"specifications/{name}.md"
                    self.assertEqual(bundle.read(path), (ROOT / path).read_bytes())
                self.assertIn("requirements.txt", bundle.namelist())
                schema = "schemas/knowledge.schema.json"
                self.assertEqual(bundle.read(schema), (ROOT / schema).read_bytes())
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
