"""Save repair patches separately from local inputs. Requires POSIX and Git."""

import argparse
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import uuid
from functools import cache


HOME = Path(os.environ.get("REPAIR_CHECKPOINT_HOME", "~/.local/state/repair-checkpoint")).expanduser().resolve()
GIT = ["git", "--no-optional-locks", "--literal-pathspecs", "-c", "diff.autoRefreshIndex=false"]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(root, *args):
    return subprocess.check_output([*GIT, "-C", root, *args])


def top(root):
    return Path(os.fsdecode(git(root, "rev-parse", "--show-toplevel").rstrip(b"\n"))).resolve()


def outside_repos(path):
    probe = path
    while not probe.exists():
        probe = probe.parent
    result = subprocess.run([*GIT, "-C", probe, "rev-parse", "--git-dir"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    require(result.returncode != 0, f"Choose a directory outside Git repositories: {path}")


def safe_path(root, name):
    parts = name.split("/")
    require(all(p and p.casefold() not in {".", "..", ".git"} for p in parts), f"Unsafe path: {name}")
    path = root / name
    require(path.resolve() == path and not path.is_symlink(), f"Indirect path: {path}")
    return path


def read_file(path):
    if not path.exists():
        return None
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, f"Expected a regular file: {path}")
    return [info.st_mode & 0o777, base64.b64encode(path.read_bytes()).decode("ascii")]


def write_new(path, image):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(base64.b64decode(image[1], validate=True))
        os.fchmod(stream.fileno(), image[0])


def persist(task):
    folder = HOME / task["id"]
    with tempfile.NamedTemporaryFile(dir=folder, delete=False, mode="w") as f:
        json.dump(task, f, sort_keys=True, separators=(",", ":"))
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, folder / "task.json")


def load(key):
    require(re.fullmatch("[0-9a-f]{12}", key), "Invalid task ID")
    task = json.loads((HOME / key / "task.json").read_bytes())
    require(task["id"] == key, "Mismatched task ID")
    return task


@cache
def tasks():
    # One inventory per CLI operation under the store lock.
    return [load(path.parent.name) for path in sorted(HOME.glob("*/task.json"))]


def head(root):
    return git(root, "rev-parse", "--verify", "HEAD").decode().strip()


def branch(root):
    return os.fsdecode(git(root, "rev-parse", "--abbrev-ref", "HEAD").rstrip(b"\n"))


def index_entry(root, name):
    entry = git(root, "ls-files", "--stage", "-z", "--", name)
    if entry:
        require(entry.count(b"\0") == 1 and entry.startswith((b"100644 ", b"100755 "))
                and entry.partition(b"\t")[0].endswith(b" 0"), f"Unsupported index entry: {name}")
    return hashlib.sha256(entry).hexdigest()


HELD = {"applying", "active", "releasing"}


def available(task, root):
    for other in tasks():
        if other["id"] != task["id"] and other["phase"] in HELD:
            for repo in other["repos"].values():
                require(repo["root"] != str(root), f"Repository held by {other['id']}: {root}")


def related(task):
    def paths(entry):
        return {Path(repo["root"]) / name for repo in entry["repos"].values()
                for name in repo["files"]}

    ours = paths(task)
    for other in tasks():
        if other["id"] != task["id"]:
            for path in sorted(ours & paths(other)):
                print("Also registered:", other["id"], path, file=sys.stderr)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(image):
    if image is None:
        return None
    return [image[0], digest(base64.b64decode(image[1]))]


def committed(repo, name):
    root = repo["root"]
    obj = git(root, "ls-tree", "-z", repo["head"], "--", name)
    if not obj:
        return None
    mode, kind, oid = obj.partition(b"\t")[0].split()
    require(mode in (b"100644", b"100755"), f"Unsupported Git entry: {name}")
    content = git(root, "cat-file", "blob", oid)
    return [int(mode, 8) & 0o777, base64.b64encode(content).decode("ascii")]


def populate(target, images):
    target.mkdir()
    for name, image in images.items():
        if image is not None:
            write_new(safe_path(target, name), image)


def patch_between(left, right):
    with tempfile.TemporaryDirectory(dir=HOME) as work:
        populate(Path(work) / "a", left)
        populate(Path(work) / "b", right)
        proc = subprocess.run([*GIT, "diff", "--no-index", "--no-prefix", "--no-renames",
                               "--no-ext-diff", "--no-textconv", "--binary", "--full-index",
                               "--no-color", "a", "b"], cwd=work, stdout=subprocess.PIPE)
        require(proc.returncode in (0, 1), "Could not generate patch")
        return proc.stdout


def apply_patch(target, patch):
    if patch:
        subprocess.run([*GIT, "apply", "--whitespace=nowarn", "-p1", "-"],
                       cwd=target, input=patch, check=True)


def replay(images, *patches):
    with tempfile.TemporaryDirectory(dir=HOME) as work:
        target = Path(work) / "files"
        populate(target, images)
        for patch in patches:
            apply_patch(target, patch)
        return {name: read_file(safe_path(target, name)) for name in images}


def patches(task, alias):
    folder = HOME / task["id"] / alias
    for filename in ("inputs.patch", "repair.patch"):
        checksum = task["repos"][alias]["patches"].get(filename)
        if checksum is None:
            yield b""
            continue
        data = (folder / filename).read_bytes()
        require(digest(data) == checksum, f"Patch changed: {folder / filename}")
        yield data


def images(task, alias):
    repo = task["repos"][alias]
    inputs, repair = patches(task, alias)
    base = {n: committed(repo, n) for n in repo["files"]}
    if inputs:
        base = replay(base, inputs)
    edited = replay(base, repair) if repair else base.copy()
    for name, item in repo["files"].items():
        require(fingerprint(base[name]) == item["before"] and fingerprint(edited[name]) == item["after"],
                f"Replayed files disagree with the saved input: {name}")
    return base, edited


def draft_file(folder, repo, name, before, edited, entry):
    target = safe_path(folder, name)
    require(not target.exists(), f"Draft file already exists: {target}")
    if edited is not None:
        write_new(target, edited)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
    item = {"index": entry}
    if before != committed(repo, name):
        item["base"] = before
    repo["files"][name] = item


def add(task, args):
    require(task["phase"] == "draft", "Saved repairs are frozen")
    root = Path(args.repo).resolve()
    require(top(root) == root and not HOME.is_relative_to(root), "Use a repository root outside the store")
    available(task, root)
    alias = args.alias
    require(re.fullmatch(r"[a-z0-9][a-z0-9_-]*", alias) and alias != "draft", "Invalid alias")
    repos = task["repos"]
    require(all(other == alias or data["root"] != str(root) for other, data in repos.items()),
            "Reuse the existing repository alias")
    revision = head(root)
    if alias not in repos:
        repos[alias] = {"root": str(root), "head": revision, "branch": branch(root), "files": {}}
        if not args.paths:
            persist(task)
    repo = repos[alias]
    require(repo["root"] == str(root) and repo["head"] == revision, "Repository or revision changed")
    draft = HOME / task["id"] / "draft" / alias
    for name in args.paths:
        path = safe_path(root, name)
        require(top(path.parent) == root, f"Use the owning repository: {path}")
        if name in repo["files"]:
            continue
        before = read_file(path)
        entry = index_entry(root, name)
        draft_file(draft, repo, name, before, before, entry)
        persist(task)
    print(draft if args.paths else revision)
    related(task)


def freeze(folder, alias, repo, origin, base, edited):
    repo["patches"] = {}
    for filename, left, right in (("inputs.patch", origin, base), ("repair.patch", base, edited)):
        if left == right:
            continue
        data = patch_between(left, right)
        require(replay(left, data) == right, "Patch cannot reproduce draft. Check permissions and filters.")
        (folder / alias).mkdir(exist_ok=True)
        (folder / alias / filename).write_bytes(data)
        repo["patches"][filename] = digest(data)
    return base != edited


def save(task, args):
    require(task["phase"] == "draft", "Saved repairs are frozen")
    identities(args.runtime)
    folder = HOME / task["id"]
    draft = folder / "draft"
    scratch = {}
    changed = False
    for alias, repo in task["repos"].items():
        files = repo["files"]
        origin = {name: committed(repo, name) for name in files}
        base = {name: item.pop("base", origin[name]) for name, item in files.items()}
        edited = {}
        for name, item in files.items():
            path = safe_path(draft, alias + "/" + name)
            scratch[path] = edited[name] = read_file(path)
            require(edited[name] is not None, f"Missing draft file: {path}")
            item.update(before=fingerprint(base[name]), after=fingerprint(edited[name]))
        changed |= freeze(folder, alias, repo, origin, base, edited)
    for path in draft.rglob("*"):
        require(not path.is_symlink() and (path.is_dir() or path in scratch),
                f"Unregistered draft file: {path}")
    require(changed, "No repair changes to save")
    task.update(phase="saved", results=[])
    for field in ("check", "expect", "needs", "notes", "runtime"):
        if value := getattr(args, field):
            task[field] = value
    persist(task)
    # The reviewed patches now reproduce the registered scratch files byte for byte.
    for path, expected in scratch.items():
        if path.resolve() == path and read_file(path) == expected:
            path.unlink()
    print(folder)
    related(task)


def last_pinned(task):
    return next((r for r in reversed(task.get("results", []))
                 if r.get("target") not in (None, "current")), None)


def matches(task, args):
    if args.pending:
        results = task.get("results", [])
        if task["phase"] != "saved" or (results and results[-1]["outcome"] == "passed"
                                        and (last_pinned(task) or {}).get("outcome") == "passed"):
            return False
    if args.needs and args.needs not in values(task, "needs"):
        return False
    if not args.repo and not args.path:
        return True
    for repo in task["repos"].values():
        root = Path(repo["root"])
        if args.repo and args.repo != root:
            continue
        if not args.path or (args.path.is_relative_to(root) and str(args.path.relative_to(root)) in repo["files"]):
            return True
    return False


def values(task, key):
    value = task.get(key, [])
    return value if isinstance(value, list) else [value]


def identities(tags):
    result = {}
    for tag in tags:
        key, _, value = tag.partition("=")
        require(key and value and key.strip() == key and value.strip() == value,
                f"Expected name=build-ID: {tag!r}")
        require(key not in result or result[key] == value, f"Conflicting build IDs for {key}")
        result[key] = value
    return result


def describe(task, verbose=False, history=False):
    results = task.get("results") or []
    status = task["phase"]
    if status == "saved":
        status = "pending verification"
        if pinned := last_pinned(task):
            status = "last pinned report " + pinned["outcome"]
        if results and results[-1].get("target") == "current":
            status += ", current checkout " + results[-1]["outcome"]
        if results and results[-1]["outcome"] == "blocked":
            status += ", last check blocked"
    print(task["id"], status, task["title"], *task.get("parents", []))
    if verbose:
        related(task)
        for alias, repo in task["repos"].items():
            print(alias, repo["root"], repo.get("branch", "?"), repo["head"])
            for name, item in repo["files"].items():
                print(" ", name, "changed" if item.get("after") != item.get("before") else "input")
            if "repair.patch" in repo.get("patches", {}):
                print(" ", HOME / task["id"] / alias / "repair.patch")
        for field in ("check", "expect", "needs", "runtime", "notes"):
            if field in task:
                print(field, task[field])
        for run in results if history else results[-1:]:
            print("report", run)
        for item in task.get("detached", []):
            print("Released ownership without editing files:", item["reason"])


def tree_files(repo):
    for record in git(repo["root"], "ls-tree", "-rz", repo["head"]).split(b"\0"):
        if record:
            meta, name = record.split(b"\t", 1)
            mode, _, oid = meta.split()
            require(mode in (b"100644", b"100755"), f"Unsupported Git entry: {name}")
            yield os.fsdecode(name), int(mode, 8) & 0o777, oid


def export_sources(repo, target):
    """Read the pinned tree, even if the original checkout has since moved."""
    root = Path(repo["root"])
    target.mkdir()
    with subprocess.Popen([*GIT, "-C", root, "cat-file", "--batch"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as cat:
        for name, mode, oid in tree_files(repo):
            path = safe_path(target, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            cat.stdin.write(oid + b"\n")
            cat.stdin.flush()
            header = cat.stdout.readline().split()
            require(header[:2] == [oid, b"blob"], f"Missing blob: {name}")
            remaining = int(header[2])
            with path.open("xb") as f:
                while remaining:
                    chunk = cat.stdout.read(min(remaining, 1024 * 1024))
                    require(chunk, f"Short read: {name}")
                    remaining -= f.write(chunk)
                os.fchmod(f.fileno(), mode)
            require(cat.stdout.read(1) == b"\n", f"Invalid blob: {name}")
        cat.stdin.close()
        require(cat.wait() == 0, "Git export failed")


def export_id(target):
    info = target.stat()
    return digest(os.fsencode(target) + f"|{info.st_dev}|{info.st_ino}".encode())


def restore(task, destination):
    require(task["phase"] != "draft", "Save before restoring")
    target = Path(destination).absolute()
    require(not target.exists() and not target.is_symlink(), "Choose a new output directory")
    target = target.resolve()
    outside_repos(target)
    require(not target.is_relative_to(HOME), "Restore outside the checkpoint store")
    sources = {alias: tuple(patches(task, alias)) for alias in task["repos"]}
    target.mkdir(mode=0o700)
    for alias, repo in task["repos"].items():
        dest = safe_path(target, alias)
        export_sources(repo, dest)
        for patch in sources[alias]:
            apply_patch(dest, patch)
        check_files(dest, {name: item["after"] for name, item in repo["files"].items()})
    return target


def check_files(root, expected):
    for name, signature in expected.items():
        require(fingerprint(read_file(safe_path(root, name))) == signature,
                f"Unexpected content: {root / name}")


def check_export(repo, root):
    """A different combination can match every file touched by this repair."""
    paths, objects = [], []
    for name, mode, oid in tree_files(repo):
        if name in repo["files"]:
            continue
        path = safe_path(root, name)
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_mode & 0o777 == mode, f"Mode changed: {path}")
        paths.append(path)
        objects.append(oid)
    for i in range(0, len(paths), 64):
        actual = git(repo["root"], "hash-object", "--no-filters", "--", *paths[i:i+64])
        require(actual.splitlines() == objects[i:i+64], f"Other tracked inputs changed in {root}")


def merge(name, base, left, right):
    if left == base or left == right:
        return right
    if right == base:
        return left
    require(all(x is not None for x in (left, base, right)), f"Presence changed: {name}")
    require(left[0] == right[0] == base[0], f"Mode changed: {name}")
    with tempfile.TemporaryDirectory(dir=HOME) as folder:
        for path, image in zip(("left", "base", "right"), (left, base, right)):
            write_new(Path(folder) / path, image)
        result = subprocess.run([*GIT, "merge-file", "-p", "left", "base", "right"],
                                cwd=folder, stdout=subprocess.PIPE)
        require(result.returncode == 0, f"Resolve overlapping edits separately: {name}")
        return [base[0], base64.b64encode(result.stdout).decode("ascii")]


def new_task(title, parents=()):
    key = uuid.uuid4().hex[:12]
    (HOME / key).mkdir(mode=0o700)
    task = dict(id=key, title=title, phase="draft", repos={})
    if parents:
        task["parents"] = list(parents)
    return task


def revise(source):
    require(source["phase"] == "saved", "Only saved candidates can be revised")
    task = new_task(source["title"], [source["id"]])
    for alias, repo in source["repos"].items():
        base, edited = images(source, alias)
        clone = {k: repo[k] for k in ("root", "head", "branch") if k in repo}
        clone["files"] = {}
        task["repos"][alias] = clone
        for name, item in repo["files"].items():
            draft_file(HOME / task["id"] / "draft" / alias, clone, name,
                       base[name], edited[name], item["index"])
    for field in ("needs", "runtime"):
        if field in source:
            task[field] = source[field]
    persist(task)
    print(task["id"])


def combine(ids):
    sources = [load(key) for key in ids]
    require(len(set(ids)) == len(ids), "Duplicate task")
    combined, by_root = {}, {}
    for task in sources:
        require(task["phase"] == "saved", f"Task is not saved: {task['id']}")
        for alias, repo in task["repos"].items():
            key = by_root.setdefault(repo["root"], alias)
            part = combined.setdefault(key, {"root": repo["root"], "head": repo["head"],
                                             "branch": repo.get("branch"), "files": {}})
            require(part["root"] == repo["root"] and part["head"] == repo["head"],
                    f"Different revisions or ambiguous repository alias: {key}")
            base, edited = images(task, alias)
            for name, item in repo["files"].items():
                previous = part["files"].get(name)
                if previous:
                    require(previous["base"] == base[name] and previous["index"] == item["index"],
                            f"Different starting inputs: {key}/{name}")
                    edited[name] = merge(f"{key}/{name}", base[name], previous["edited"], edited[name])
                part["files"][name] = dict(item, base=base[name], edited=edited[name],
                                           after=fingerprint(edited[name]))
    identities(v for source in sources for v in values(source, "runtime"))
    task = new_task("Combined repair", ids)
    for alias, repo in combined.items():
        base = {name: item.pop("base") for name, item in repo["files"].items()}
        edited = {name: item.pop("edited") for name, item in repo["files"].items()}
        origin = {name: committed(repo, name) for name in base}
        freeze(HOME / task["id"], alias, repo, origin, base, edited)
    task.update(phase="saved", repos=combined, results=[])
    for field in ("needs", "runtime"):
        merged = sorted({v for s in sources for v in values(s, field)})
        if merged:
            task[field] = merged
    persist(task)
    print(task["id"])


def checkout(repo):
    root = Path(repo["root"])
    require(root.resolve() == root and top(root) == root, f"Repository changed: {root}")
    return root


def inspect_file(root, name):
    path = safe_path(root, name)
    require(top(path.parent) == root, f"Owning repository changed: {path}")
    return read_file(path), index_entry(root, name)


def check_other_edits(root, files):
    diff = git(root, "diff", "--no-ext-diff", "--no-renames", "--name-only", "-z", "HEAD")
    extra = {os.fsdecode(p) for p in diff.split(b"\0") if p} - files.keys()
    require(not extra, f"Other tracked edits in {root}: {sorted(extra)}")


def checkout_digest(root):
    return digest(git(root, "diff", "--no-ext-diff", "--no-renames", "--no-textconv", "--binary", "HEAD"))


def preflight(task, onto_current):
    require(task["phase"] == "saved", "Save the repair or release the active task first")
    plan, journal = [], {}
    for alias, repo in task["repos"].items():
        root = checkout(repo)
        available(task, root)
        revision = head(root)
        files = repo["files"]
        if not onto_current:
            require(revision == repo["head"], f"Revision changed: {root}")
            check_other_edits(root, files)
        current, entries = {}, {}
        for name, item in files.items():
            current[name], entries[name] = inspect_file(root, name)
            if not onto_current:
                require(fingerprint(current[name]) == item["before"] and entries[name] == item["index"],
                        f"File or index changed: {root / name}")
        if onto_current:
            base, candidate = images(task, alias)
            result = {n: merge(n, base[n], candidate[n], current[n]) for n in files}
        else:
            _, repair = patches(task, alias)
            result = replay(current, repair) if repair else current
        borrowed = {}
        for name, image in result.items():
            if not onto_current:
                require(fingerprint(image) == files[name]["after"], f"Unexpected result: {name}")
            if image != current[name]:
                plan.append((root / name, current[name], image))
                borrowed[name] = current[name]
        journal[alias] = {"head": revision, "index": entries, "undo": borrowed,
                          "expected": {n: fingerprint(v) for n, v in result.items()}}
    return plan, journal


def release_plan(task):
    require(task["phase"] in HELD, "No original paths held")
    plan = []
    for alias, journal in task["journal"].items():
        root = checkout(task["repos"][alias])
        require(head(root) == journal["head"], f"Revision changed: {root}")
        for name, original in journal["undo"].items():
            current, entry = inspect_file(root, name)
            if current == original:
                continue
            require(fingerprint(current) == journal["expected"][name] and entry == journal["index"][name],
                    f"Preserving intervening edits: {root / name}")
            plan.append((root / name, current, original))
    return plan


def replace_checked(path, before, after):
    require(path.resolve() == path and read_file(path) == before, f"File has changed: {path}")
    if before is None:
        write_new(path, after)
    elif after is None:
        path.unlink()  # Only a newly created, unchanged repair file during release.
    else:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            f.write(base64.b64decode(after[1], validate=True))
            os.fchmod(f.fileno(), after[0])
        temp = Path(f.name)
        try:
            require(path.resolve() == path and read_file(path) == before, f"File has changed: {path}")
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    require(read_file(path) == after, f"Check file after write: {path}")


def original(task, args):
    releasing = args.command == "release"
    if releasing:
        plan = release_plan(task)
    else:
        plan, journal = preflight(task, args.onto_current)
        if args.command == "apply":
            task["journal"] = journal
            task["mode"] = "current" if args.onto_current else "pinned"
    for path, _, _ in plan:
        print(path)
    if args.command == "preview":
        return
    task["phase"] = "releasing" if releasing else "applying"
    persist(task)
    for path, before, after in plan:
        replace_checked(path, before, after)
    if releasing:
        del task["journal"], task["mode"]
    elif task["mode"] == "current":
        for alias, repo in task["repos"].items():
            task["journal"][alias]["diff"] = checkout_digest(repo["root"])
    task["phase"] = "saved" if releasing else "active"
    persist(task)


def record(task, args):
    require(task["phase"] in {"saved", "active"}, "Save or finish recovery first")
    require(args.evidence.strip(), "Give the evidence or the reason the run is blocked")
    where = Path(args.directory).resolve() if args.directory else None
    run = {"outcome": args.outcome, "evidence": args.evidence}
    observed = identities(args.loaded)
    if args.loaded:
        run["loaded"] = args.loaded
    if args.outcome != "blocked":
        for name, required in identities(values(task, "runtime")).items():
            require(observed.get(name) == required,
                    f"Expected {name}={required}, got {observed.get(name)}. Record blocked instead.")
        require(where or task["phase"] == "active", "Identify the restored directory or active checkout")
        if where:
            require(export_id(where) in task.get("exports", []), "Use this candidate's own restored directory")
        for alias, repo in task["repos"].items():
            if where:
                root = safe_path(where, alias)
                check_export(repo, root)
                expected = {name: item["after"] for name, item in repo["files"].items()}
            else:
                root = checkout(repo)
                revision = task["journal"][alias]["head"]
                require(head(root) == revision, f"Revision changed: {root}")
                expected = task["journal"][alias]["expected"]
                if task["mode"] == "pinned":
                    check_other_edits(root, expected)
                else:
                    diff = checkout_digest(root)
                    require(diff == task["journal"][alias].get("diff"), f"Checkout drift: {root}")
                    run.setdefault("diff", {})[alias] = diff
            check_files(root, expected)
            if not where and task["mode"] == "current":
                run.setdefault("inputs", {})[alias] = [revision, digest(json.dumps(expected, sort_keys=True).encode())]
        run["target"] = str(where) if where else task["mode"]
    task["results"].append(run)
    persist(task)


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("new").add_argument("title")
    listing = commands.add_parser("list")
    listing.add_argument("--pending", action="store_true")
    listing.add_argument("--repo", type=lambda p: Path(p).resolve())
    listing.add_argument("--path", type=lambda p: Path(p).resolve())
    listing.add_argument("--needs")
    commands.add_parser("combine").add_argument("ids", nargs="+")
    for name in ("show", "revise", "add", "save", "restore", "preview", "apply", "release", "record", "detach"):
        sub = commands.add_parser(name)
        sub.add_argument("id")
        if name == "show":
            sub.add_argument("--history", action="store_true")
        elif name == "add":
            sub.add_argument("alias")
            sub.add_argument("repo")
            sub.add_argument("paths", nargs="*", help="Omit to pin only this repository's commit")
        elif name == "save":
            for option in ("--check", "--expect", "--needs", "--notes"):
                sub.add_argument(option)
            sub.add_argument("--runtime", action="append", default=[])
        elif name == "restore":
            sub.add_argument("destination")
        elif name in ("apply", "release", "detach"):
            sub.add_argument("--exclusive", required=True, action="store_true",
                             help="I have exclusive access to these original paths")
        elif name == "record":
            sub.add_argument("--directory")
            sub.add_argument("--loaded", action="append", default=[])
            sub.add_argument("outcome", choices=("passed", "failed", "blocked"))
            sub.add_argument("--evidence", required=True)
        if name in ("apply", "preview"):
            sub.add_argument("--onto-current", action="store_true")
        if name == "detach":
            sub.add_argument("--reason", required=True)
    return parser.parse_args()


def main():
    args = arguments()
    cmd = args.command
    require(not any(key in os.environ for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")),
            "Unset Git directory overrides")
    outside_repos(HOME)
    if cmd == "list" and not HOME.exists():
        return
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(HOME.stat().st_uid == os.getuid() and not HOME.stat().st_mode & 0o077,
            f"Use a private store owned by you: {HOME}")
    with (HOME / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if cmd == "new":
            task = new_task(args.title)
            persist(task)
            print(task["id"])
        elif cmd == "combine":
            require(len(args.ids) > 1, "Choose at least two tasks")
            combine(args.ids)
        elif cmd == "list":
            for task in tasks():
                if matches(task, args):
                    describe(task)
        else:
            task = load(args.id)
            if cmd == "show":
                describe(task, True, args.history)
            elif cmd == "revise":
                revise(task)
            elif cmd == "add":
                add(task, args)
            elif cmd == "save":
                save(task, args)
            elif cmd == "restore":
                fcntl.flock(lock, fcntl.LOCK_UN)
                target = restore(task, args.destination)
                fcntl.flock(lock, fcntl.LOCK_EX)
                task = load(args.id)
                task.setdefault("exports", []).append(export_id(target))
                persist(task)
                print(target)
            elif cmd == "record":
                record(task, args)
            elif cmd == "detach":
                require(task["phase"] in HELD, "No held paths")
                task["phase"] = "saved"
                task.setdefault("detached", []).append(dict(reason=args.reason, journal=task.pop("journal")))
                persist(task)
            else:
                original(task, args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
