"""Exercise the checkpoint CLI across independent processes and disposable repos."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parent / "repair-checkpoint/scripts/checkpoint.py"


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "private"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.pop("REPAIR_CHECKPOINT_EDITS", None)
        self.edits = {}
        self.env.update(REPAIR_CHECKPOINT_HOME=str(self.home), GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_CONFIG_NOSYSTEM="1")
        self.app, self.sdk = self.root / "client app", self.root / "library"
        for repo in (self.app, self.sdk):
            repo.mkdir()
            self.git(repo, "init", "-q")
            (repo / "source").write_text("base")
            (repo / "other").write_text("unchanged")
            self.git(repo, "add", "source", "other")
            self.git(repo, "commit", "-qm", "initial")
        self.task = self.cli("new", "Fix login")

    def git(self, repo, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
             "-c", "commit.gpgsign=false", *args], cwd=repo, env=self.env, text=True)

    def cli(self, *args, fail=False):
        env = self.shelf_env() if args[0] == "shelve" and "--continue" not in args else self.env
        result = subprocess.run([sys.executable, "-B", CLI, *args], env=env,
                                cwd=self.root, capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode != 0, fail, (args, result.stdout, result.stderr))
        return (result.stderr if fail else result.stdout).strip()

    def edit(self, task, alias, repo, name="source"):
        self.cli("add", task, alias, repo, name)
        target = self.home / task / "draft" / alias / name
        self.assertEqual(target.read_bytes(), (repo / name).read_bytes())
        target.write_text(target.read_text() + " fixed")

    def save(self, task):
        self.cli("save", task, "--check", "run login", "--expect", "success",
                 "--needs", "test device")

    def test_late_repository_and_independent_restore_after_drift(self):
        self.edit(self.task, "app", self.app)
        self.edit(self.task, "sdk", self.sdk)
        self.save(self.task)
        self.assertIn(self.task, self.cli("list"))
        self.assertIn("test device", self.cli("show", self.task))
        (self.sdk / "source").write_text("another session")
        self.cli("apply", self.task, "--exclusive", fail=True)
        self.cli("apply", self.task, "--exclusive", "--onto-current", fail=True)
        out = self.root / "verify"
        self.cli("restore", self.task, out)
        for alias in ("app", "sdk"):
            self.assertEqual((out / alias / "source").read_text(), "base fixed")
            self.assertEqual((out / alias / "other").read_text(), "unchanged")
        self.assertEqual((self.app / "source").read_text(), "base")
        self.assertEqual((self.sdk / "source").read_text(), "another session")

    def test_separate_patches_and_reversible_replay_onto_current(self):
        source = self.app / "source"
        base = "".join(f"line {i}\n" for i in range(1, 31))
        source.write_text(base)
        self.git(self.app, "commit", "-qm", "fixture", "--", "source")
        initial = base.replace("line 2\n", "user edit\n")
        source.write_text(initial)
        self.cli("add", self.task, "app", self.app, "source")
        saved = self.home / self.task
        candidate = initial.replace("line 14", "repair")
        (saved / "draft/app/source").write_text(candidate)
        self.save(self.task)
        for patch, change in (("inputs", "+user edit"), ("repair", "+repair")):
            lines = (saved / "app" / f"{patch}.patch").read_text().splitlines()
            self.assertEqual([s for s in lines if s.startswith("+") and not s.startswith("+++")],
                             [change])
        current = initial.replace("line 28", "later edit")
        source.write_text(current)
        self.cli("apply", self.task, "--exclusive", fail=True)
        self.assertEqual(source.read_text(), current)
        self.cli("apply", self.task, "--exclusive", "--onto-current")
        self.assertEqual(source.read_text(), current.replace("line 14", "repair"))
        self.cli("release", self.task, "--exclusive")
        self.assertEqual(source.read_text(), current)
        self.cli("restore", self.task, self.root / "verify")
        self.assertEqual((self.root / "verify/app/source").read_text(), candidate)

    def test_tampered_patch_cannot_be_replayed(self):
        self.edit(self.task, "app", self.app)
        self.save(self.task)
        patch = self.home / self.task / "app/repair.patch"
        patch.write_bytes(patch.read_bytes().replace(b"fixed", b"rogue"))
        self.cli("apply", self.task, "--exclusive", fail=True)
        self.cli("restore", self.task, self.root / "verify", fail=True)
        self.assertEqual((self.app / "source").read_text(), "base")

    def test_dirty_baseline_and_index_survive_apply_and_release(self):
        source = self.app / "source"
        source.write_text("staged")
        self.git(self.app, "add", "source")
        source.write_text("unstaged")
        self.edit(self.task, "app", self.app)
        self.cli("add", self.task, "app", self.app, "new")
        (self.home / self.task / "draft/app/new").write_bytes(b"\x00data")
        self.save(self.task)
        self.assertEqual(source.read_text(), "unstaged")
        self.assertFalse((self.app / "new").exists())
        self.cli("apply", self.task, "--exclusive")
        self.assertEqual(source.read_text(), "unstaged fixed")
        self.assertEqual((self.app / "new").read_bytes(), b"\x00data")
        self.assertEqual(self.git(self.app, "show", ":source"), "staged")
        self.cli("release", self.task, "--exclusive")
        self.assertEqual(source.read_text(), "unstaged")
        self.assertFalse((self.app / "new").exists())
        self.assertEqual(self.git(self.app, "show", ":source"), "staged")

    def test_two_tasks_cannot_borrow_the_same_repo(self):
        second = self.cli("new", "Fix settings")
        self.edit(self.task, "app", self.app)
        self.edit(second, "different-alias", self.app, "other")
        self.save(self.task)
        self.save(second)
        jobs = {task: subprocess.Popen([sys.executable, CLI, "apply", task, "--exclusive"],
                                       env=self.env, cwd=self.root, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE) for task in (self.task, second)}
        for job in jobs.values():
            job.communicate(timeout=15)
        self.assertEqual(sorted(job.returncode for job in jobs.values()), [0, 1])
        winner, waiting = sorted(jobs, key=lambda key: jobs[key].returncode)
        self.cli("add", self.cli("new", "Late task"), "alias", self.app, "source", fail=True)
        self.cli("release", winner, "--exclusive")
        self.assertEqual(self.git(self.app, "status", "--porcelain"), "")
        self.cli("apply", waiting, "--exclusive")
        self.cli("release", waiting, "--exclusive")
        self.assertEqual(self.git(self.app, "status", "--porcelain"), "")

    def test_release_preserves_intervening_work(self):
        self.edit(self.task, "app", self.app)
        self.save(self.task)
        self.cli("apply", self.task, "--exclusive")
        (self.app / "source").write_text("manual edit")
        self.cli("release", self.task, "--exclusive", fail=True)
        self.assertEqual((self.app / "source").read_text(), "manual edit")
        self.cli("detach", self.task, "--exclusive", "--reason", "manual reconciliation")
        self.assertEqual((self.app / "source").read_text(), "manual edit")
        self.cli("add", self.cli("new", "After reconciliation"), "app", self.app, "source")

    def test_rejects_path_escape_and_git_metadata(self):
        for path in ("../library/source", str(self.sdk / "source"), ".git/config"):
            with self.subTest(path=path):
                self.cli("add", self.task, "app", self.app, path, fail=True)
        self.cli("add", self.task, "../escape", self.app, "source", fail=True)
        with self.subTest(path="link/source"):
            try:
                (self.app / "link").symlink_to(self.sdk, target_is_directory=True)
            except OSError as error:
                if getattr(error, "winerror", None) == 1314:
                    self.skipTest("Windows did not grant symbolic link creation")
                raise
            self.cli("add", self.task, "app", self.app, "link/source", fail=True)

    def paired_repairs(self, base, first, second):
        (self.app / "source").write_text(base)
        self.git(self.app, "commit", "-qm", "shared source", "--", "source")
        other = self.cli("new", "Fix settings")
        for task, alias, text in ((self.task, "app", first), (other, "client", second)):
            self.cli("add", task, alias, self.app, "source")
            (self.home / task / "draft" / alias / "source").write_text(text)
            self.save(task)
        return other

    def test_combine_independent_edits_to_one_file(self):
        base = "".join(f"line {i}\n" for i in range(1, 31))
        first, second = base.replace("line 5", "A"), base.replace("line 25", "B")
        other = self.paired_repairs(base, first, second)
        combined = self.cli("combine", self.task, other)
        self.assertNotIn(combined, (self.task, other))
        both = first.replace("line 25", "B")
        for task, alias, expected in ((self.task, "app", first), (other, "client", second),
                                      (combined, "app", both)):
            out = self.root / task
            self.cli("restore", task, out)
            self.assertEqual((out / alias / "source").read_text(), expected)
        self.assertEqual((self.app / "source").read_text(), base)
        self.cli("apply", combined, "--exclusive")
        self.assertEqual((self.app / "source").read_text(), both)
        self.cli("release", combined, "--exclusive")
        self.assertEqual((self.app / "source").read_text(), base)

    def test_combine_conflict_must_not_retarget_an_identical_block(self):
        base = "".join(f"line {i}\n" for i in range(1, 31)) * 2
        other = self.paired_repairs(base, base.replace("line 14", "A", 1),
                                    base.replace("line 14", "B", 1))
        patches = [self.home / self.task / "app/repair.patch", self.home / other / "client/repair.patch"]
        before = [p.read_bytes() for p in patches]
        self.cli("combine", self.task, other, fail=True)
        self.assertEqual([p.read_bytes() for p in patches], before)
        self.assertEqual((self.app / "source").read_text(), base)
        current = base.replace("line 14", "B", 1)
        (self.app / "source").write_text(current)
        self.cli("apply", self.task, "--exclusive", "--onto-current", fail=True)
        self.assertEqual((self.app / "source").read_text(), current)

    def test_nearby_change_in_context_is_not_a_conflict(self):
        base = "".join(f"line {i}\n" for i in range(1, 31))
        current = base.replace("line 16", "other")
        other = self.paired_repairs(base, base.replace("line 14", "repair"), current)
        notice = subprocess.check_output([sys.executable, CLI, "show", self.task], env=self.env,
                                         stderr=subprocess.STDOUT, text=True)
        self.assertIn(other, notice)
        source = self.app / "source"
        source.write_text(current)
        self.cli("apply", self.task, "--exclusive", "--onto-current")
        self.assertEqual(source.read_text(), current.replace("line 14", "repair"))
        self.cli("record", self.task, "passed", "--evidence", "test observed both lines")
        self.cli("release", self.task, "--exclusive")
        self.assertEqual(source.read_text(), current)
        self.assertIn("pending verification", self.cli("show", self.task))

    def test_clean_merge_needs_its_own_verification(self):
        base = "min=1\n" + "#\n" * 8 + "max=10\n"
        other = self.paired_repairs(base, base.replace("min=1", "min=9"),
                                    base.replace("max=10", "max=8"))
        for task, alias in [(self.task, "app"), (other, "client")]:
            out = self.root / task
            self.cli("restore", task, out)
            self.assertTrue(self.valid_range(out / alias / "source"))
            self.cli("record", task, "passed", "--directory", out, "--evidence", "min <= max")
        combined = self.cli("combine", self.task, other)
        self.assertIn("pending verification", self.cli("show", combined))
        out = self.root / combined
        self.cli("restore", combined, out)
        source = out / "app/source"
        self.assertFalse(self.valid_range(source))
        self.cli("record", combined, "failed", "--directory", out, "--evidence", "min=9 > max=8")
        source.write_text(base)
        self.cli("record", combined, "passed", "--directory", out, "--evidence", "drift", fail=True)

    @staticmethod
    def valid_range(path):
        lines = path.read_text().splitlines()
        return int(lines[0].split("=")[1]) <= int(lines[-1].split("=")[1])


    def test_pinned_reports_reject_mixed_or_incomplete_sources(self):
        other = self.cli("new", "change a different tracked file")
        self.edit(self.task, "app", self.app)
        self.edit(other, "app", self.app, "other")
        self.save(self.task)
        self.save(other)
        combined = self.cli("combine", self.task, other)
        out = self.root / "both"
        self.cli("restore", combined, out)
        report = ("record", self.task, "passed", "--directory", out, "--evidence", "run-1")
        self.cli(*report, fail=True)
        own = self.root / "own"
        self.cli("restore", self.task, own)
        report = ("record", self.task, "passed", "--directory", own, "--evidence", "run-1")
        (own / "app/other").write_text("another fix")
        self.cli(*report, fail=True)
        (own / "app/other").unlink()
        self.cli(*report, fail=True)
        self.cli("apply", self.task, "--exclusive")
        self.cli("record", self.task, "passed", "--evidence", "   ", fail=True)
        (self.app / "other").write_text("edited during verification")
        self.cli("record", self.task, "passed", "--evidence", "run-2", fail=True)
        self.cli("release", self.task, "--exclusive")
        self.assertEqual((self.app / "other").read_text(), "edited during verification")
        self.assertIn("pending verification", self.cli("show", self.task))
        self.cli("apply", self.task, "--exclusive", "--onto-current")
        (self.app / "other").write_text("newer edit")
        self.cli("record", self.task, "passed", "--evidence", "run-3", fail=True)
        self.cli("release", self.task, "--exclusive")
        self.assertEqual((self.app / "other").read_text(), "newer edit")

    def test_task_revisions_share_context_but_not_results(self):
        self.git(self.app, "branch", "-m", "maint/app")
        self.git(self.sdk, "branch", "-m", "maint/sdk")
        self.edit(self.task, "app", self.app)
        self.cli("add", self.task, "sdk", self.sdk, "source")
        self.cli("save", self.task, "--notes", "issue #71", "--needs", "bench")
        self.assertIn("maint/sdk", self.cli("show", self.task))
        old = self.root / "old"
        self.cli("restore", self.task, old)
        self.cli("record", self.task, "passed", "--directory", old, "--evidence", "run-1")
        (self.app / "source").write_text("new upstream")
        self.git(self.app, "commit", "-qam", "advance")
        revision = self.cli("revise", self.task)
        draft = self.home / revision / "draft/app/source"
        self.assertEqual(draft.read_text(), "base fixed")
        draft.write_text("next repair")
        self.cli("save", revision, "--needs", "bench")
        self.assertIn(self.task, self.cli("show", revision))
        self.assertIn("pending verification", self.cli("show", revision))
        queue = self.cli("list", "--pending", "--needs", "bench", "--repo", self.sdk)
        self.assertEqual([row.split()[0] for row in queue.splitlines()], [revision])
        self.assertNotIn(revision, self.cli("list", "--needs", "other"))
        self.assertIn(revision, self.cli("list", "--path", self.sdk / "source"))
        self.cli("preview", revision, fail=True)
        self.cli("restore", revision, self.root / "next")
        self.assertEqual((self.root / "next/app/source").read_text(), "next repair")
        self.assertEqual((self.app / "source").read_text(), "new upstream")
        self.cli("restore", self.task, self.root / "old-again")
        self.assertEqual((self.root / "old-again/app/source").read_text(), "base fixed")

    def test_no_store_on_empty_query_and_no_empty_patches(self):
        self.env["REPAIR_CHECKPOINT_HOME"] = str(self.root / "unused")
        self.assertEqual(self.cli("list"), "")
        self.assertFalse((self.root / "unused").exists())
        self.env["REPAIR_CHECKPOINT_HOME"] = str(self.home)
        self.edit(self.task, "app", self.app)
        self.cli("add", self.task, "sdk", self.sdk, "source")
        folder = self.home / self.task
        self.assertNotIn('"base":', (folder / "task.json").read_text())
        self.cli("save", self.task)
        self.assertEqual([p.relative_to(folder).as_posix() for p in folder.rglob("*.patch")],
                         ["app/repair.patch"])
        self.cli("restore", self.task, self.root / "out")
        self.assertEqual((self.root / "out/sdk/source").read_text(), "base")

    def test_identity_requirement_survives_combination(self):
        self.edit(self.task, "app", self.app)
        self.cli("save", self.task, "--runtime", "sdk=A")
        other = self.cli("new", "other file")
        self.edit(other, "app", self.app, "other")
        self.save(other)
        combined = self.cli("combine", self.task, other)
        restored = self.root / "out"
        self.cli("restore", combined, restored)
        report = ("record", combined, "passed", "--directory", restored, "--evidence", "test log")
        self.cli(*report, fail=True)
        self.cli(*report, "--loaded", "sdk=B", fail=True)
        self.cli(*report, "--loaded", "sdk=A", "--loaded", "sdk=B", fail=True)
        self.cli("record", combined, "blocked", "--loaded", "sdk=B", "--evidence", "wrong SDK")
        self.assertIn("pending verification", self.cli("show", combined))
        # Expected and loaded IDs alone say nothing about what was built.
        self.cli(*report, "--loaded", "sdk=A", fail=True)
        self.cli(*report, "--built-from", self.task, "--built", "sdk=A", "--loaded", "sdk=A", fail=True)
        self.cli(*report, "--built-from", combined, "--built", "sdk=B", "--loaded", "sdk=B", fail=True)
        built = (*report, "--built-from", combined, "--built", "sdk=A")
        self.cli(*built, "--loaded", "sdk=B", fail=True)
        self.cli(*built, "--loaded", "sdk=A")
        self.assertIn("sdk=A", self.cli("show", combined))
        self.assertIn("pending verification", self.cli("show", self.task))
        self.assertNotIn("wrong SDK", self.cli("show", combined))
        self.assertIn("wrong SDK", self.cli("show", combined, "--history"))
        incompatible = self.cli("revise", other)
        self.cli("save", incompatible, "--runtime", "sdk=B")
        self.cli("combine", self.task, incompatible, fail=True)

    def test_parallel_branch_draft_uses_git_objects_without_switching_or_borrowing(self):
        self.git(self.app, "branch", "release/1")
        (self.app / "source").write_text("main")
        (self.app / "other").write_text("main only")
        self.git(self.app, "commit", "-qam", "advance")
        active = self.git(self.app, "rev-parse", "HEAD")
        self.edit(self.task, "app", self.app)
        self.save(self.task)
        self.cli("apply", self.task, "--exclusive")
        other = self.cli("new", "maintain release")
        draft = Path(self.cli("add", other, "app", self.app, "source", "--ref", "release/1"))
        self.assertEqual((draft / "source").read_text(), "base")
        (draft / "source").write_text("release repair")
        self.git(self.app, "branch", "-f", "release/1", "HEAD")
        self.cli("add", other, "app", self.app, "other")
        self.assertEqual((draft / "other").read_text(), "unchanged")
        self.save(other)
        self.assertIn("release/1", self.cli("show", other))
        out = self.root / "release"
        self.cli("restore", other, out)
        self.assertEqual((out / "app/source").read_text(), "release repair")
        self.assertEqual((out / "app/other").read_text(), "unchanged")
        self.cli("record", other, "passed", "--directory", out, "--evidence", "release only")
        self.assertEqual((self.app / "source").read_text(), "main fixed")
        self.assertEqual(self.git(self.app, "rev-parse", "HEAD"), active)
        self.cli("release", self.task, "--exclusive")
        self.cli("apply", other, "--exclusive", "--onto-current", fail=True)
        self.assertEqual((self.app / "source").read_text(), "main")
        self.cli("combine", self.task, other, fail=True)

    def test_batch_registration_preserves_inputs_without_per_file_git_processes(self):
        names = [f"part {i}.bin" for i in range(24)]
        for i, name in enumerate(names):
            (self.app / name).write_bytes(bytes([0, 10, i, 255]))
        self.git(self.app, "add", "--", *names)
        self.git(self.app, "commit", "-qm", "inputs")
        (self.app / names[0]).write_bytes(b"user\x00input")
        trace = self.root / "git-events"
        self.env["GIT_TRACE2_EVENT"] = trace.as_posix()
        draft = Path(self.cli("add", self.task, "app", self.app, *reversed(names), names[0], "new"))
        (draft / names[-1]).write_bytes(b"fixed\x00last")
        (draft / "new").write_bytes(b"new")
        self.save(self.task)
        del self.env["GIT_TRACE2_EVENT"]
        out = self.root / "isolated"
        self.cli("restore", self.task, out)
        for i, name in enumerate(names):
            expected = {0: b"user\x00input", 23: b"fixed\x00last"}.get(i, bytes([0, 10, i, 255]))
            self.assertEqual((out / "app" / name).read_bytes(), expected)
        self.assertEqual((out / "app/new").read_bytes(), b"new")
        self.assertFalse((self.app / "new").exists())
        commands = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
        starts = sum(event["event"] == "start" for event in commands)
        self.assertGreater(starts, 0)
        self.assertLess(starts, len(names))

    def test_build_identity_known_only_after_assembly(self):
        self.edit(self.task, "app", self.app)
        self.cli("save", self.task, "--runtime", "client")
        (self.app / "other").write_text("separate change")
        lines = self.cli("apply", self.task, "--exclusive", "--onto-current").splitlines()
        source = next(s.removeprefix("source ") for s in lines if s.startswith("source "))
        self.assertNotEqual(source, self.task)
        self.assertIn(source, self.cli("show", self.task))
        report = ("record", self.task, "passed", "--evidence", "device run 17")
        self.cli(*report, fail=True)
        self.cli(*report, "--built-from", self.task, "--built", "client=17", "--loaded", "client=17", fail=True)
        built = (*report, "--built-from", source, "--built", "client=17")
        self.cli(*built, fail=True)
        self.cli(*built, "--loaded", "client=16", fail=True)
        self.cli(*built, "--loaded", "client=17")
        self.cli("release", self.task, "--exclusive")
        self.assertIn("pending verification", self.cli("show", self.task))
        self.assertEqual((self.app / "other").read_text(), "separate change")

    def test_build_and_load_evidence_are_retained_independently(self):
        self.edit(self.task, "app", self.app)
        self.cli("save", self.task, "--runtime", "sdk=A")
        blocked = ("record", self.task, "blocked", "--evidence", "unknown source", "--loaded", "sdk=A")
        self.cli(*blocked)
        self.cli(*blocked, "--built", "sdk=A")
        self.cli(*blocked, "--built", "sdk=B")
        out = self.root / "out"
        self.cli("restore", self.task, out)
        for outcome in ("failed", "passed"):
            self.cli("record", self.task, outcome, "--directory", out, "--evidence", "run log",
                     "--built-from", self.task, "--built", "sdk=A", "--loaded", "sdk=A")

        results = json.loads((self.home / self.task / "task.json").read_bytes())["results"]
        self.assertEqual([r["outcome"] for r in results], ["blocked"] * 3 + ["failed", "passed"])
        self.assertEqual(results[0], dict(outcome="blocked", evidence="unknown source", loaded=["sdk=A"]))
        self.assertEqual(results[1], dict(results[0], built=["sdk=A"]))
        self.assertEqual(results[2], dict(results[0], built=["sdk=B"]))
        for run in results[3:]:
            self.assertEqual(run["built_from"], self.task)
            self.assertEqual(run["built"], ["sdk=A"])
            self.assertEqual(run["loaded"], ["sdk=A"])
        self.assertNotIn(self.task, self.cli("list", "--pending"))

    def test_legacy_loaded_id_is_history_not_evidence_of_the_build(self):
        self.edit(self.task, "app", self.app)
        self.cli("save", self.task, "--runtime", "sdk=A")
        path = self.home / self.task / "task.json"
        task = json.loads(path.read_bytes())
        old = dict(outcome="passed", target="pinned", loaded=["sdk=A"], evidence="old run")
        for run in (old, dict(old, built_from=self.task)):
            task["results"] = [run]
            path.write_text(json.dumps(task), encoding="utf-8")
            self.assertIn(self.task, self.cli("list", "--pending"))
            self.assertIn("pending verification", self.cli("show", self.task))
            self.assertIn("old run", self.cli("show", self.task, "--history"))

    def test_restored_sources_do_not_identify_the_loaded_sdk(self):
        import shutil

        windows = os.name == "nt"
        cc = shutil.which("gcc" if windows else "cc")
        if not cc or sys.platform not in ("darwin", "linux", "win32"):
            self.skipTest("requires cc on macOS/Linux or MinGW GCC on Windows")
        app = r"""#define _GNU_SOURCE
#ifdef _WIN32
#include <windows.h>
#else
#include <dlfcn.h>
#endif
#include <stdio.h>
int main(int argc, char **argv) {
#ifdef _WIN32
    HMODULE lib = LoadLibraryW(L".\\sdk.dll");
    if (!lib) return 1;
    FARPROC symbol = GetProcAddress(lib, "sdk_add");
    const char *build = (const char *)GetProcAddress(lib, "sdk_build");
    wchar_t wide[MAX_PATH];
    char path[MAX_PATH * 4];
    DWORD len = GetModuleFileNameW(lib, wide, MAX_PATH);
    if (!symbol || !build || !len || len >= MAX_PATH ||
        !WideCharToMultiByte(CP_UTF8, 0, wide, -1, path, sizeof(path), NULL, NULL)) return 2;
#else
    void *lib = dlopen(argv[1], RTLD_NOW);
    if (!lib) { fprintf(stderr, "%s\n", dlerror()); return 1; }
    void *symbol = dlsym(lib, "sdk_add");
    const char *build = dlsym(lib, "sdk_build");
    Dl_info info;
    if (!symbol || !build || !dladdr(symbol, &info)) return 2;
    const char *path = info.dli_fname;
#endif
    int (*add)(int, int) = (int (*)(int, int))symbol;
    printf("%s\n%s\n%d\n%s\n", path, build, add(2, 2), CLIENT_BUILD);
    return 0;
}
"""
        sdk = ('const char sdk_build[] = "sdk-A";\n'
               'int sdk_add(int a, int b) { return a + b; }\n')
        for repo, branch, name, code in [(self.app, "release/client-1", "app.c", app),
                                         (self.sdk, "support/sdk-2", "sdk.c", sdk)]:
            self.git(repo, "branch", "-m", branch)
            (repo / name).write_text(code)
            self.git(repo, "add", name)
            self.git(repo, "commit", "-qm", "baseline")
        draft = Path(self.cli("add", self.task, "app", self.app, "app.c"))
        self.assertEqual(self.cli("add", self.task, "sdk", self.sdk),
                         self.git(self.sdk, "rev-parse", "HEAD").strip())
        self.assertFalse((self.home / self.task / "draft/sdk").exists())
        fixed = app.replace("add(2, 2)", "add(2, 3)")
        (draft / "app.c").write_text(fixed)
        self.cli("save", self.task, "--check", "run client", "--expect", "5 with sdk-A",
                 "--needs", "cc", "--runtime", "sdk=sdk-A", "--runtime", "client")
        self.assertFalse((self.home / self.task / "sdk/repair.patch").exists())

        (self.app / "app.c").write_text(app.replace("add(2, 2)", "add(9, 9)"))
        (self.sdk / "sdk.c").write_text(sdk.replace("sdk-A", "sdk-B"))
        for repo in self.app, self.sdk:
            self.git(repo, "commit", "-qam", "advance branch")
        out = self.root / "restore"
        self.cli("restore", self.task, out)
        self.assertEqual((out / "app/app.c").read_text(), fixed)
        self.assertEqual((out / "sdk/sdk.c").read_text(), sdk)

        mac = sys.platform == "darwin"
        client = out / ("client.exe" if windows else "client")
        library = out / ("sdk.dll" if windows else "sdk.dylib" if mac else "sdk.so")
        client_id = "client-" + self.task
        subprocess.run([cc, "app/app.c", f'-DCLIENT_BUILD="{client_id}"', "-o", client,
                        *(["-ldl"] if sys.platform == "linux" else [])],
                       cwd=out, check=True, timeout=30)
        expected_hash = hashlib.sha256(client.read_bytes()).digest()
        link_flags = ["-Wl,--export-all-symbols"] if windows else ["-fPIC"]
        for name, source in [("pinned", out / "sdk/sdk.c"), ("later", self.sdk / "sdk.c")]:
            artifact = out / (name + library.suffix)
            subprocess.run([cc, "-dynamiclib" if mac else "-shared", *link_flags, source, "-o", artifact],
                           cwd=out, check=True, timeout=30)

        # Read the exported ID from the build output before deployment. A separate
        # process releases its library handle before the Windows fixture is cleaned up.
        probe = """import ctypes, sys
library = ctypes.CDLL(sys.argv[1])
tag = (ctypes.c_char * 6).in_dll(library, "sdk_build")
print(tag.value.decode("ascii"))
"""
        built_sdk = subprocess.check_output(
            [sys.executable, "-B", "-c", probe, out / ("pinned" + library.suffix)],
            cwd=out, text=True, timeout=10).strip()
        self.assertEqual(built_sdk, "sdk-A")

        # Replace the library at one path and launch a fresh process for each observation.
        for artifact, expected in [("pinned", "sdk-A"), ("later", "sdk-B"), ("pinned", "sdk-A")]:
            stage = out / "next"
            shutil.copyfile(out / (artifact + library.suffix), stage)
            stage.replace(library)
            path, build, result, loaded_client = subprocess.check_output(
                [client, library], cwd=out, encoding="utf-8", timeout=10).splitlines()
            self.assertEqual(hashlib.sha256(client.read_bytes()).digest(), expected_hash)
            self.assertEqual(Path(path).resolve(), library)
            self.assertEqual(result, "5")
            self.assertEqual(build, expected)
            self.assertEqual(loaded_client, client_id)
            print(f"app={expected_hash.hex()[:12]} built={built_sdk} loaded={Path(path).name} "
                  f"lib={hashlib.sha256(library.read_bytes()).hexdigest()[:12]} build={build} result={result}")
            self.cli("record", self.task, "passed", "--directory", out, "--built-from", self.task,
                     "--built", "sdk=" + built_sdk, "--built", "client=" + client_id,
                     "--loaded", "client=" + loaded_client, "--loaded", "sdk=" + build,
                     "--evidence", f"local cc, {artifact}, {path}, sum={result}", fail=build != "sdk-A")

    def shelf_keys(self, *terms):
        preview = self.cli("shelve", self.task)
        return [next(line.split()[0] for line in preview.splitlines() if term in line)
                for term in terms]

    def host_edit(self, before, after, *, index=None, path="app/source"):
        """Describe the fixture's repair independently of Git diff and preview keys."""
        alias, name = path.split("/", 1)
        file = getattr(self, alias) / name
        mode = file.stat().st_mode & 0o777 if os.name != "nt" and file.exists() else 0o644

        def pair(values, mode):
            return [None if data is None else [mode, hashlib.sha256(data).hexdigest()] for data in values]

        self.edits[path] = {"work": pair((before, after), mode)}
        if index is not None:
            self.edits[path]["index"] = pair(index, 0o644)

    def shelf_env(self):
        if not self.edits:
            return self.env
        record = json.dumps({"id": self.task, "files": self.edits})
        return dict(self.env, REPAIR_CHECKPOINT_EDITS=record)

    def test_shelve_requires_unambiguous_record_for_this_task_and_path(self):
        src = self.app / "source"
        fixed = b"fix one\nfix two\n"
        src.write_bytes(fixed)
        self.cli("add", self.task, "app", self.app, "source")
        args = ("shelve", self.task, "--exclusive", "--take", *self.shelf_keys("fix one"))
        self.host_edit(b"base", fixed)
        record = self.shelf_env()["REPAIR_CHECKPOINT_EDITS"]
        self.edits.clear()
        for invalid in (record.replace(self.task, "another"), record.replace("app/source", "app/other"),
                        '{"id":"another",' + record[1:]):
            self.env["REPAIR_CHECKPOINT_EDITS"] = invalid
            self.cli(*args, fail=True)
            self.assertEqual(src.read_bytes(), fixed)
        self.env["REPAIR_CHECKPOINT_EDITS"] = record
        self.cli(*args)
        del self.env["REPAIR_CHECKPOINT_EDITS"]
        self.assertEqual(src.read_bytes(), b"base")
        self.cli("restore", self.task, self.root / "check")
        self.assertEqual((self.root / "check/app/source").read_bytes(), fixed)

    def test_shelve_rejects_mixed_block_before_or_after_repair(self):
        src = self.app / "source"
        base = b"p15=base\np16=base\np17=base\n"
        src.write_bytes(base)
        self.git(self.app, "commit", "-qam", "lines")
        staged = base.replace(b"p17=base", b"p17=oak")
        src.write_bytes(staged)
        self.git(self.app, "add", "source")
        repair = staged.replace(b"p15=base", b"p15=pine")
        for field in (b"p16", b"p15"):
            with self.subTest(user_edit=field):
                self.task = self.cli("new", "repair p15")
                self.edits.clear()
                keep = staged.replace(field + b"=base", field + b"=base+elm")
                full = keep.replace(b"p15=base", b"p15=pine")
                src.write_bytes(full)
                self.cli("add", self.task, "app", self.app, "source")
                fix, user = self.shelf_keys("pine", "elm")
                self.assertEqual(fix, user)
                args = ("shelve", self.task, "--exclusive", "--take", fix)
                self.assertIn("Missing host edit", self.cli(*args, fail=True))
                self.host_edit(keep, full)  # User edit already present before the repair.
                self.assertIn("differs from host edits", self.cli(*args, fail=True))
                self.host_edit(staged, repair)  # User edit arrived after the repair.
                self.assertIn("differs from host edits", self.cli(*args, fail=True))
                self.assertEqual(src.read_bytes(), full)
                self.assertEqual(self.git(self.app, "show", ":source"), staged.decode())
                self.assertIn("draft", self.cli("show", self.task))
                self.assertFalse(list((self.home / self.task).rglob("*.patch")))

    def test_shelve_blocks_branch_switch_at_same_commit(self):
        (self.app / "source").write_bytes(b"fix")
        self.host_edit(b"base", b"fix")
        self.cli("add", self.task, "app", self.app, "source")
        keys = self.shelf_keys("fix")
        self.git(self.app, "checkout", "-qb", "another")
        error = self.cli("shelve", self.task, "--take", *keys, "--exclusive", fail=True)
        self.assertIn("Changed branch", error)
        self.assertEqual((self.app / "source").read_bytes(), b"fix")

    def test_shelve_blocks_intent_to_add(self):
        (self.app / "empty").touch()
        self.git(self.app, "add", "-N", "empty")
        self.cli("add", self.task, "app", self.app, "empty")
        self.cli("shelve", self.task, fail=True)

    def test_shelve_mixed_layers_same_file_and_repeat(self):
        src = self.app / "source"
        base = b"".join(b"line %d\n" % i for i in range(40))
        src.write_bytes(base)
        self.git(self.app, "commit", "-qam", "lines")
        staged = base.replace(b"line 11", b"user stage")
        fixed_index = staged.replace(b"line 21", b"fix one")
        src.write_bytes(fixed_index)
        self.git(self.app, "add", "source")
        keep = staged.replace(b"line 31", b"user work")
        original = keep.replace(b"line 21", b"fix one").replace(b"line 35", b"fix two")
        src.write_bytes(original)
        (self.app / "other").write_text("separate")
        self.git(self.app, "add", "other")
        self.cli("add", self.task, "app", self.app, "source")
        keys = self.shelf_keys("fix one", "fix two")
        self.host_edit(keep, original)
        args = ("shelve", self.task, "--exclusive", "--take")
        self.cli(*args, *keys, fail=True)  # Missing independent staging evidence.
        self.host_edit(keep, original, index=(staged, fixed_index))
        self.cli(*args, keys[0], fail=True)
        self.cli(*args, *keys, *self.shelf_keys("user stage"), fail=True)
        self.cli("shelve", self.task, "--take", *keys, fail=True)
        self.cli("shelve", self.task, "--exclusive", "--take", "unknown", fail=True)
        self.assertEqual(src.read_bytes(), original)
        self.assertEqual(self.git(self.app, "show", ":source"), fixed_index.decode())
        self.cli("shelve", self.task, "--exclusive", "--take", *keys)
        self.assertEqual(src.read_bytes(), keep)
        self.assertEqual(self.git(self.app, "show", ":source"), staged.decode())
        self.assertEqual(self.git(self.app, "show", ":other"), "separate")
        folder = self.home / self.task / "app"
        self.assertIn(b"+user stage", (folder / "inputs.patch").read_bytes())
        patch = (folder / "repair.patch").read_bytes()
        self.assertIn(b"+fix one", patch)
        self.assertIn(b"+fix two", patch)
        self.assertNotIn(b"+user work", patch)
        out = self.root / "check"
        self.cli("restore", self.task, out)
        self.assertEqual((out / "app/source").read_bytes(), original)
        src.write_bytes(original)
        self.cli("shelve", self.task, "--exclusive", "--take", *keys)
        self.assertEqual(src.read_bytes(), original)

    def test_shelve_refuses_overlap_and_isolated_repair(self):
        src = self.app / "source"
        src.write_text("first repair")
        self.git(self.app, "add", "source")
        src.write_text("different edit")
        self.cli("add", self.task, "app", self.app, "source")
        key = self.shelf_keys("first repair")[0]
        self.host_edit(b"base", b"first repair", index=(b"base", b"first repair"))
        error = self.cli("shelve", self.task, "--exclusive", "--take", key, fail=True)
        self.assertIn("Overlapping", error)
        self.assertEqual(src.read_text(), "different edit")
        self.assertEqual(self.git(self.app, "show", ":source"), "first repair")
        (self.home / self.task / "draft/app/source").write_text("independent")
        self.cli("shelve", self.task, fail=True)
        self.save(self.task)
        self.cli("shelve", self.task)
        self.assertEqual(src.read_text(), "different edit")

    def test_shelve_preflights_all_repos_and_recovers_after_interruption(self):
        for alias, repo in (("app", self.app), ("sdk", self.sdk)):
            (repo / "source").write_text(alias + " fix")
            self.git(repo, "add", "source")
            self.cli("add", self.task, alias, repo, "source")
            fixed = (alias + " fix").encode()
            self.host_edit(b"base", fixed, index=(b"base", fixed), path=alias + "/source")
        keys = self.shelf_keys("app fix", "sdk fix")
        args = ("shelve", self.task, "--exclusive", "--take", *keys)
        self.assertIn("omits recorded edits", self.cli(*args[:-1], fail=True))
        self.assertFalse(list((self.home / self.task).rglob("*.patch")))
        (self.sdk / "source").write_text("late edit")
        self.cli(*args, fail=True)
        self.assertEqual(self.git(self.app, "show", ":source"), "app fix")
        self.assertEqual((self.app / "source").read_text(), "app fix")
        (self.sdk / "source").write_text("sdk fix")
        self.interrupt_shelf("after-write", *keys)
        self.assertIn("shelving", self.cli("show", self.task))
        (self.app / "source").write_text("preserve")
        resume = ("shelve", self.task, "--exclusive", "--continue")
        self.cli(*resume, fail=True)
        self.assertEqual((self.app / "source").read_text(), "preserve")
        self.cli("restore", self.task, self.root / "rescue")
        self.assertEqual((self.root / "rescue/app/source").read_text(), "app fix")
        staged = self.home / self.task / "sdk/staged.patch"
        patch = staged.read_bytes()
        staged.write_bytes(b"modified")
        (self.app / "source").write_text("base")
        self.cli(*resume, fail=True)
        self.assertEqual(self.git(self.sdk, "show", ":source"), "sdk fix")
        staged.write_bytes(patch)
        self.cli(*resume)
        self.cli("restore", self.task, self.root / "check")
        for alias, repo in (("app", self.app), ("sdk", self.sdk)):
            self.assertEqual((repo / "source").read_text(), "base")
            self.assertEqual(self.git(repo, "show", ":source"), "base")
            self.assertEqual((self.root / "check" / alias / "source").read_text(), alias + " fix")

    def test_shelve_crlf_index_and_work_with_changed_index_guard(self):
        self.git(self.app, "config", "core.autocrlf", "true")
        path = self.app / "source"
        path.write_bytes(b"one\r\ntwo\r\nthree\r\n")
        self.git(self.app, "commit", "-qam", "normalized")
        path.write_bytes(b"repair\r\ntwo\r\nthree\r\n")
        self.git(self.app, "add", "source")
        path.write_bytes(b"repair\r\ntwo\r\nlocal\r\n")
        self.cli("add", self.task, "app", self.app, "source")
        self.host_edit(b"one\r\ntwo\r\nlocal\r\n", b"repair\r\ntwo\r\nlocal\r\n",
                       index=(b"one\ntwo\nthree\n", b"repair\ntwo\nthree\n"))
        keys = self.shelf_keys("repair")
        args = ("shelve", self.task, "--take", *keys, "--exclusive")
        self.git(self.app, "add", "source")
        self.cli(*args, fail=True)
        self.assertEqual(self.git(self.app, "show", ":source"), "repair\ntwo\nlocal\n")
        path.write_bytes(b"repair\r\ntwo\r\nthree\r\n")
        self.git(self.app, "add", "source")
        path.write_bytes(b"repair\r\ntwo\r\nlocal\r\n")
        self.cli(*args)
        self.assertEqual(path.read_bytes(), b"one\r\ntwo\r\nlocal\r\n")
        self.assertEqual(self.git(self.app, "show", ":source"), "one\ntwo\nthree\n")
        self.cli("restore", self.task, self.root / "check")
        self.assertEqual((self.root / "check/app/source").read_bytes(), b"repair\r\ntwo\r\nlocal\r\n")

    def test_shelve_replay_failure_in_dependency_prevents_cleanup(self):
        # A committed symlink cannot be exported, even without registering that file.
        oid = self.git(self.sdk, "rev-parse", "HEAD:other").strip()
        self.git(self.sdk, "update-index", "--add", "--cacheinfo", "120000", oid, "link")
        self.git(self.sdk, "commit", "-qm", "unsupported")
        src = self.app / "source"
        src.write_text("fix")
        self.git(self.app, "add", "source")
        self.cli("add", self.task, "app", self.app, "source")
        self.cli("add", self.task, "sdk", self.sdk)
        self.host_edit(b"base", b"fix", index=(b"base", b"fix"))
        error = self.cli("shelve", self.task, "--exclusive", "--take", *self.shelf_keys("fix"), fail=True)
        self.assertIn("Unsupported Git entry", error)
        self.assertEqual(src.read_text(), "fix")
        self.assertEqual(self.git(self.app, "show", ":source"), "fix")
        self.assertIn("draft", self.cli("show", self.task))
        self.assertFalse(list((self.home / self.task).rglob("*.patch")))

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_shelve_rejects_unselected_mode_on_staged_creation(self):
        path = self.app / "job.sh"
        path.write_bytes(b"echo test\n")
        path.chmod(0o644)
        self.git(self.app, "add", "job.sh")
        entry = self.git(self.app, "ls-files", "--stage", "job.sh")
        self.assertTrue(entry.startswith("100644 "))
        path.chmod(0o755)
        self.cli("add", self.task, "app", self.app, "job.sh")
        self.cli("shelve", self.task, fail=True)
        self.assertEqual(path.stat().st_mode & 0o777, 0o755)
        self.assertEqual(path.read_bytes(), b"echo test\n")
        self.assertEqual(self.git(self.app, "ls-files", "--stage", "job.sh"), entry)

    def interrupt_shelf(self, hook, *keys):
        inject = """
import os, sys
sys.path.insert(0, sys.argv.pop(1))
import checkpoint, shelving
point = sys.argv.pop(1)
def stop(*args):
    if point == "after-write":
        checkpoint.replace_checked(*args)
    os._exit(73)
if point == "before-persist":
    shelving.persist = stop
else:
    shelving.replace_checked = stop
checkpoint.main()
"""
        run = subprocess.run([sys.executable, "-B", "-c", inject, CLI.parent, hook,
                              "shelve", self.task, "--exclusive", "--take", *keys],
                             env=self.shelf_env(), cwd=self.root, timeout=30)
        self.assertEqual(run.returncode, 73)

    def test_shelve_retry_after_patch_publication(self):
        path = self.app / "source"
        path.write_bytes(b"fix")
        self.git(self.app, "add", "source")
        self.cli("add", self.task, "app", self.app, "source")
        self.host_edit(b"base", b"fix", index=(b"base", b"fix"))
        keys = self.shelf_keys("fix")
        self.interrupt_shelf("before-persist", *keys)
        self.assertIn("draft", self.cli("show", self.task))
        patch = self.home / self.task / "app" / "repair.patch"
        data = patch.read_bytes()
        args = ("shelve", self.task, "--exclusive", "--take", *keys)
        patch.write_bytes(b"unknown")
        self.cli(*args, fail=True)
        self.assertEqual(patch.read_bytes(), b"unknown")
        self.assertEqual(path.read_bytes(), b"fix")
        self.assertEqual(self.git(self.app, "show", ":source"), "fix")
        patch.write_bytes(data)
        self.cli(*args)
        self.assertEqual(path.read_bytes(), b"base")
        self.assertEqual(self.git(self.app, "show", ":source"), "base")
        self.cli("restore", self.task, self.root / "check")
        self.assertEqual((self.root / "check/app/source").read_bytes(), b"fix")

    def test_shelve_resume_rechecks_index_flags(self):
        path = self.app / "source"
        path.write_bytes(b"fix")
        self.cli("add", self.task, "app", self.app, "source")
        self.host_edit(b"base", b"fix")
        self.interrupt_shelf("before-write", *self.shelf_keys("fix"))
        args = ("shelve", self.task, "--exclusive", "--continue")
        state = self.home / self.task / "task.json"
        data = state.read_bytes()
        legacy = json.loads(data)
        del legacy["shelf_edits"]
        state.write_text(json.dumps(legacy), encoding="utf-8")
        self.assertIn("legacy", self.cli(*args, fail=True))
        self.assertEqual(path.read_bytes(), b"fix")
        self.cli("restore", self.task, self.root / "legacy")
        self.assertEqual((self.root / "legacy/app/source").read_bytes(), b"fix")
        state.write_bytes(data)
        for flag in ("skip-worktree", "assume-unchanged"):
            with self.subTest(flag=flag):
                self.git(self.app, "update-index", "--" + flag, "source")
                entry = self.git(self.app, "ls-files", "-v", "source")
                self.cli(*args, fail=True)
                self.assertEqual(path.read_bytes(), b"fix")
                self.assertEqual(self.git(self.app, "ls-files", "-v", "source"), entry)
                self.git(self.app, "update-index", "--no-" + flag, "source")
        self.cli(*args)
        self.assertEqual(path.read_bytes(), b"base")

    def test_shelve_revise_keeps_deletion_but_rejects_missing_draft(self):
        (self.app / "source").unlink()
        self.host_edit(b"base", None)
        self.cli("add", self.task, "app", self.app, "source", "other")
        self.cli("shelve", self.task, "--exclusive", "--take", *self.shelf_keys("source"))
        child = self.cli("revise", self.task)
        other = self.home / child / "draft/app/other"
        other.unlink()
        self.cli("save", child, fail=True)
        other.write_bytes(b"updated")
        self.cli("save", child)
        self.cli("restore", child, self.root / "check")
        self.assertFalse((self.root / "check/app/source").exists())
        self.assertEqual((self.root / "check/app/other").read_bytes(), b"updated")
        self.assertEqual((self.app / "source").read_bytes(), b"base")

    def test_shelve_new_binary_preserves_unregistered_files(self):
        for name in ("staged.bin", "new.bin", "private"):
            (self.app / name).write_bytes(b"\x00" + name.encode())
        if os.name == "posix":
            (self.app / "staged.bin").chmod(0o644)  # Match Git's mode even under umask 077.
        self.git(self.app, "add", "staged.bin")
        self.host_edit(None, b"\x00staged.bin", index=(None, b"\x00staged.bin"), path="app/staged.bin")
        self.host_edit(None, b"\x00new.bin", path="app/new.bin")
        self.cli("add", self.task, "app", self.app, "staged.bin", "new.bin")
        self.cli("shelve", self.task, "--take", *self.shelf_keys("staged.bin", "new.bin"), "--exclusive")
        self.assertEqual((self.app / "private").read_bytes(), b"\x00private")
        self.assertEqual(self.git(self.app, "ls-files", "--", "staged.bin"), "")
        self.cli("restore", self.task, self.root / "check")
        for name in ("staged.bin", "new.bin"):
            self.assertFalse((self.app / name).exists())
            self.assertEqual((self.root / "check/app" / name).read_bytes(), b"\x00" + name.encode())

    def test_shelve_blocks_unmerged_entries_and_does_not_rewrite_the_index(self):
        self.git(self.app, "checkout", "-qb", "first")
        (self.app / "other").write_text("first")
        self.git(self.app, "commit", "-qam", "first")
        self.git(self.app, "checkout", "-qb", "second", "HEAD^")
        (self.app / "other").write_text("second")
        self.git(self.app, "commit", "-qam", "second")
        conflict = subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=t@example.org",
                                   "merge", "first"], cwd=self.app, env=self.env, capture_output=True)
        self.assertNotEqual(conflict.returncode, 0)
        unmerged = self.git(self.app, "ls-files", "-u")
        self.assertTrue(unmerged)
        (self.app / "source").write_text("repair")
        self.cli("add", self.task, "app", self.app, "source")
        self.cli("shelve", self.task, fail=True)
        self.assertEqual(self.git(self.app, "ls-files", "-u"), unmerged)
        self.assertEqual((self.app / "source").read_text(), "repair")

    def test_shelve_retains_other_layers_across_insertions_and_deletions(self):
        src = self.app / "source"
        base = b"one\ntwo\nthree\nfour\nfive\n"
        src.write_bytes(base)
        self.git(self.app, "commit", "-qam", "lines")
        staged = b"one\ntwo\ninserted\nthree\nfour\nfive\n"
        src.write_bytes(staged)
        self.git(self.app, "add", "source")
        original = b"one\ntwo\ninserted\nthree\nfour\n"
        src.write_bytes(original)
        self.host_edit(base, original, index=(base, staged))
        self.cli("add", self.task, "app", self.app, "source")
        keys = self.shelf_keys("inserted", "five")
        self.cli("shelve", self.task, "--take", *keys, "--exclusive")
        self.assertEqual(self.git(self.app, "status", "--porcelain"), "")
        self.cli("restore", self.task, self.root / "out")
        self.assertEqual((self.root / "out/app/source").read_bytes(), original)

    def test_exit_after_first_repository_write_is_recoverable(self):
        self.edit(self.task, "app", self.app)
        self.edit(self.task, "sdk", self.sdk)
        self.save(self.task)
        # Interrupt only this disposable process after its first confirmed file change.
        inject = """
import os, sys
sys.path.insert(0, sys.argv.pop(1))
import checkpoint
write_file = checkpoint.replace_checked
def interrupted(*args):
    write_file(*args)
    os._exit(71)
checkpoint.replace_checked = interrupted
checkpoint.main()
"""
        result = subprocess.run([sys.executable, "-B", "-c", inject, CLI.parent, "apply",
                                 self.task, "--exclusive"], env=self.env, cwd=self.root, timeout=15)
        self.assertEqual(result.returncode, 71)
        self.assertEqual((self.app / "source").read_text(), "base fixed")
        self.assertEqual((self.sdk / "source").read_text(), "base")
        self.cli("record", self.task, "passed", "--evidence", "incomplete", fail=True)
        self.cli("apply", self.task, "--exclusive", fail=True)
        self.cli("release", self.task, "--exclusive")
        for repo in (self.app, self.sdk):
            self.assertEqual(self.git(repo, "status", "--porcelain"), "")


    def test_nested_paths_crlf_and_git_executable(self):
        # Simulate a Git for Windows checkout with LF blobs and CRLF local bytes.
        self.env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.autocrlf",
                        GIT_CONFIG_VALUE_0="true")
        name = "src dir/输入.txt"
        source = self.app / name
        source.parent.mkdir()
        source.write_bytes(b"one\r\ntwo\r\n")
        self.git(self.app, "add", name)
        if os.name == "posix":
            (self.app / "other").chmod(0o755)
        self.git(self.app, "update-index", "--chmod=+x", "other")
        self.git(self.app, "commit", "-qm", "LF blob and executable")
        self.assertEqual(subprocess.check_output(
            ["git", "show", "HEAD:" + name], cwd=self.app, env=self.env), b"one\ntwo\n")
        original = source.read_bytes()
        edited = b"one\r\nfixed\r\n"
        native = str(Path(name))
        draft = Path(self.cli("add", self.task, "app", self.app, native))
        self.assertIn(self.task, self.cli("list", "--path", source))
        self.assertIn(name, self.cli("show", self.task))
        (draft / name).write_bytes(edited)
        self.save(self.task)
        dest = self.root / "输出 dir"
        self.cli("restore", self.task, dest)
        self.assertEqual((dest / "app" / name).read_bytes(), edited)
        self.cli("record", self.task, "passed", "--directory", dest, "--evidence", "checked")
        self.cli("preview", self.task)
        self.cli("apply", self.task, "--exclusive")
        self.assertEqual(source.read_bytes(), edited)
        self.cli("release", self.task, "--exclusive")
        self.assertEqual(source.read_bytes(), original)

    def test_rejects_shared_store(self):
        if os.name == "nt":
            subprocess.run(["icacls", self.home, "/grant", "*S-1-1-0:(R)"],
                           check=True, stdout=subprocess.DEVNULL)
        else:
            self.home.chmod(0o755)
        self.cli("list", fail=True)
        self.cli("new", "must not be saved", fail=True)
        self.assertEqual(len(list(self.home.glob("*/task.json"))), 1)

    @unittest.skipUnless(os.name == "nt", "Windows paths")
    def test_windows_path_boundaries(self):
        for name in (r"..\library\source", r".Git\config", r"sub\..\source",
                     r"\source", r"C:source", r"C:\source", "source:extra",
                     "source.", "nul.txt", r"git~1\config", r"\\server\share\file"):
            with self.subTest(path=name):
                self.cli("add", self.task, "app", self.app, name, fail=True)
        self.cli("add", self.task, "con", self.app, "source", fail=True)
        self.assertFalse((self.home / self.task / "draft").exists())

    @unittest.skipUnless(os.name == "nt", "Windows user profile")
    def test_windows_private_default_store_and_redirected_output(self):
        local = self.root / "本地 AppData"
        local.mkdir()
        del self.env["REPAIR_CHECKPOINT_HOME"]
        self.env.update(LOCALAPPDATA=str(local), PYTHONIOENCODING="cp1252")
        store = local / "repair-checkpoint"
        self.assertEqual(self.cli("list"), "")
        self.assertFalse(store.exists())
        task = self.cli("new", "登录修复")
        self.assertIn("登录修复", self.cli("show", task))
        draft = self.cli("add", task, "app", self.app, r".\source")
        self.assertEqual(Path(draft), store / task / "draft/app")

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_special_mode_bits_are_not_silently_lost(self):
        source = self.app / "source"
        source.chmod(0o1600)
        if source.stat().st_mode & 0o1000 == 0:
            self.skipTest("Filesystem does not preserve the sticky bit")
        self.cli("add", self.task, "app", self.app, "source", fail=True)
        self.assertEqual(source.stat().st_mode & 0o7777, 0o1600)

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_replacing_drafts_cannot_change_registered_modes(self):
        source, other = self.app / "source", self.app / "other"
        source.chmod(0o600)
        other.chmod(0o755)
        draft = Path(self.cli("add", self.task, "app", self.app, "source", "other"))
        (draft / "source").chmod(0o644)
        self.cli("save", self.task, fail=True)
        self.assertTrue((draft / "source").exists())
        for path in (source, other):
            replacement = draft / "replacement"
            replacement.write_bytes(b"edited")
            replacement.chmod(0o644)
            replacement.replace(draft / path.name)
        self.save(self.task)
        self.assertFalse(any(draft.iterdir()))
        out = self.root / "verify"
        self.cli("restore", self.task, out)
        self.cli("apply", self.task, "--exclusive")
        for root in (self.app, out / "app"):
            for path, mode in ((source, 0o600), (other, 0o755)):
                self.assertEqual((root / path.name).read_bytes(), b"edited")
                self.assertEqual((root / path.name).stat().st_mode & 0o777, mode)
        self.cli("release", self.task, "--exclusive")
        self.assertEqual(source.stat().st_mode & 0o777, 0o600)
        self.assertEqual(other.stat().st_mode & 0o777, 0o755)

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_explicit_mode_is_reviewable_and_survives_revision(self):
        source = self.app / "source"
        source.chmod(0o600)
        self.cli("add", self.task, "app", self.app, "source")
        self.cli("save", self.task, "--mode", "app/source=0640")
        self.assertFalse((self.home / self.task / "app/repair.patch").exists())
        self.assertIn("0600 -> 0640", self.cli("show", self.task))
        revised = self.cli("revise", self.task)
        (self.home / revised / "draft/app/source").write_bytes(b"edited")
        self.save(revised)
        self.assertIn("0600 -> 0640", self.cli("preview", revised))
        self.cli("apply", revised, "--exclusive")
        self.assertEqual(source.stat().st_mode & 0o777, 0o640)
        self.cli("release", revised, "--exclusive")
        self.assertEqual(source.stat().st_mode & 0o777, 0o600)
        self.assertEqual(source.read_bytes(), b"base")
        out = self.root / "verify"
        self.cli("restore", self.task, out)
        self.assertEqual((out / "app/source").stat().st_mode & 0o777, 0o640)

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_combined_mode_and_legacy_unconfirmed_mode(self):
        source = self.app / "source"
        source.chmod(0o600)
        self.cli("add", self.task, "app", self.app, "source")
        self.cli("save", self.task, "--mode", "app/source=0644")
        other = self.cli("new", "Edit a different file")
        self.cli("add", other, "app", self.app, "source", "other")
        (self.home / other / "draft/app/other").write_bytes(b"changed")
        self.save(other)
        combined = self.cli("combine", self.task, other)
        self.assertIn("0600 -> 0644", self.cli("preview", combined))

        # Simulate an older candidate with a mode difference absent from the patch.
        path = self.home / combined / "task.json"
        task = json.loads(path.read_bytes())
        del task["repos"]["app"]["files"]["source"]["mode"]
        path.write_text(json.dumps(task), encoding="utf-8")
        for pair in ((combined, self.task), (self.task, combined)):
            confirmed = self.cli("combine", *pair)
            self.assertIn("0600 -> 0644", self.cli("preview", confirmed))
        for options in ((), ("--onto-current",)):
            self.cli("apply", combined, "--exclusive", *options, fail=True)
        self.assertEqual(source.stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.app / "other").read_bytes(), b"unchanged")
        revised = self.cli("revise", combined)
        self.save(revised)
        self.cli("apply", revised, "--exclusive")
        self.assertEqual(source.stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.app / "other").read_bytes(), b"changed")
        self.cli("release", revised, "--exclusive")

    def test_mode_must_identify_one_registered_posix_file(self):
        self.edit(self.task, "app", self.app)
        for value in ("app/missing=0644", "app/source=4777", "app/source=888", "app/source"):
            self.cli("save", self.task, "--mode", value, fail=True)
        self.cli("save", self.task, "--mode", "app/source=0644", "--mode", "app/source=0755", fail=True)
        if os.name == "nt":
            self.cli("save", self.task, "--mode", "app/source=0755", fail=True)
            self.save(self.task)
        else:
            self.cli("save", self.task, "--mode", "app/source=0755")
            out = self.root / "verify"
            self.cli("restore", self.task, out)
            self.assertEqual((out / "app/source").stat().st_mode & 0o777, 0o755)
            self.assertEqual((out / "app/source").read_bytes(), b"base fixed")

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_restore_and_release_preserve_private_mode(self):
        source = self.app / "source"
        source.chmod(0o600)
        self.edit(self.task, "app", self.app)
        self.save(self.task)
        out = self.root / "verify"
        self.cli("restore", self.task, out)
        self.assertEqual((out / "app/source").stat().st_mode & 0o777, 0o600)
        self.cli("apply", self.task, "--exclusive")
        self.assertEqual(source.stat().st_mode & 0o777, 0o600)
        self.cli("release", self.task, "--exclusive")
        self.assertEqual(source.stat().st_mode & 0o777, 0o600)
        self.assertEqual(source.read_bytes(), b"base")


if __name__ == "__main__":
    unittest.main()
