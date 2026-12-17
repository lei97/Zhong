"""Explicit, post-edit shelving. Loaded only by checkpoint.py shelve."""
import base64
from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import subprocess
import tempfile

from checkpoint import (
    HOME, PATCH_GIT, available, branch, checkout, committed, digest, fingerprint, freeze, git,
    git_mode, head, images, inspect_file, patch_between, patches, persist,
    read_file, replace_checked, replay, require, restore, safe_path,
)


def select_changes(key, origin, staged, work, pending):
    """Use index coordinates in both directions. Never search for a hunk by context."""
    def selected(layer, start, before, after):
        token = digest(repr((key, layer, start, before, after)).encode())[:16]
        if pending is None:
            def display(value):
                if value and isinstance(value[0], bytes):
                    return repr(b"".join(value).decode("utf-8", "backslashreplace"))
                return repr(value)
            print(token, layer, repr(key[1]), start + 1, display(before), "->", display(after))
        elif token in pending:
            pending.remove(token)
            return True
        return False

    if origin == staged == work:
        return staged, work
    if origin and staged:
        require(origin[0] == staged[0], f"Staged mode change: {key[1]}")
    if not all((origin, staged, work)) or any(b"\0" in base64.b64decode(x[1]) for x in (origin, staged, work) if x):
        # Whole-file changes are safe only in one layer.
        # An existing binary keeps its local mode. Removing a new file cannot.
        keep_mode = origin and staged and work and staged[1] == work[1]
        require(origin == staged or staged == work or keep_mode, f"Mixed creation, deletion or binary: {key[1]}")
        if selected("index" if origin != staged else "work", 0, fingerprint(origin), fingerprint(work)):
            return origin, [work[0], origin[1]] if work and origin else origin
        return staged, work

    raw = [base64.b64decode(x[1]) for x in (origin, staged, work)]
    crlf = b"\r\n" in raw[2] and all(b"\r" not in data for data in raw[:2])
    if crlf:
        normalized = raw[2].replace(b"\r\n", b"\n")
        require(normalized.replace(b"\n", b"\r\n") == raw[2], f"Mixed line endings: {key[1]}")
        raw[2] = normalized
    base, index, local = [data.splitlines(True) for data in raw]
    undo, keep, spans = [], [], []
    for layer, target in (("index", base), ("work", local)):
        for tag, i, j, a, b in SequenceMatcher(None, index, target, autojunk=False).get_opcodes():
            if tag == "equal":
                continue
            left, right = index[i:j], target[a:b]
            if layer == "index":
                take = selected(layer, i, right, left)
                spans.append((i, j, take))
                if take:
                    undo.append((i, j, right))
            else:
                take = selected(layer, i, left, right)
                for x, y, owned in spans:
                    if owned or take:
                        require(j < x or i > y or (i != j and x != y and (j == x or i == y)),
                                f"Overlapping staged and unstaged changes: {key[1]}")
                if not take:
                    keep.append((i, j, right))

    def splice(edits, mode, convert=False):
        lines = index.copy()
        for i, j, replacement in sorted(edits, reverse=True):
            lines[i:j] = replacement
        data = b"".join(lines)
        if convert:
            data = data.replace(b"\n", b"\r\n")
        return [mode, base64.b64encode(data).decode()]

    return splice(undo, staged[0]), splice(undo + keep, work[0], crlf)


def shelf_index(root, name):
    raw = git(root, "ls-files", "-v", "--stage", "-z", "--", name)
    if not raw:
        return None
    require(raw.startswith(b"H ") and raw.count(b"\0") == 1, f"Special index entry: {name}")
    mode, oid, stage = raw[2:].partition(b"\t")[0].split()
    require(stage == b"0" and mode in (b"100644", b"100755"), f"Unsupported index entry: {name}")
    require(os.name != "nt" or mode == b"100644", f"Windows executable index entry: {name}")
    data = git(root, "cat-file", "blob", oid)
    if not data:
        # An intent-to-add entry looks like a staged empty blob in ls-files.
        require(not git(root, "diff", "--ita-invisible-in-index", "--diff-filter=A",
                        "--name-only", "-z", "--", name), f"Intent to add: {name}")
    return [git_mode(mode), base64.b64encode(data).decode()]


def shelf_root(task, repo):
    root = checkout(repo)
    available(task, root)
    require(head(root) == repo["head"] and branch(root) == repo["branch"]
            and not git(root, "ls-files", "-u"), f"Changed branch, HEAD or unresolved conflicts: {root}")
    lock = git(root, "rev-parse", "--git-path", "index.lock").rstrip(b"\n")
    require(not (root / os.fsdecode(lock)).exists(), f"Index locked: {root}")
    return root


def host_edits(task, raw):
    """Only the host supplies edit history. A preview key just selects a delta."""
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "Ambiguous host edit evidence")
        return obj

    require(raw, "Missing host edit evidence. Leave the checkout intact.")
    record = json.loads(raw, object_pairs_hook=unique)
    require(isinstance(record, dict) and record.keys() == {"id", "files"}
            and record["id"] == task["id"] and isinstance(record["files"], dict)
            and record["files"], "Expected host edits for this registration")
    task["shelf_edits"] = digest(json.dumps(record, sort_keys=True).encode())
    return record["files"]


def prepare_shelf(task, pending, output=None, edits=None):
    folder = HOME / task["id"]
    pairs = {}
    require(task["phase"] == "draft" and not task.get("parents"), "Use a fresh post-edit registration")
    for alias, repo in task["repos"].items():
        require(not repo.get("from_ref"), "Ref drafts are already isolated")
        root = shelf_root(task, repo)
        origin = committed(repo, repo["files"])
        clean, original, staged, retained = {}, {}, {}, {}
        for name, item in repo["files"].items():
            path = alias + "/" + name
            work, entry = inspect_file(root, name)
            baseline = item.get("base", origin[name])
            if "base_mode" in item:
                baseline = [item["base_mode"], baseline[1]]
            draft = safe_path(folder / "draft", path)
            require(entry == item["index"] and work == baseline == read_file(draft),
                    f"Changed input or independent draft: {path}")
            index = shelf_index(root, name)
            after = fingerprint(work)
            key = (task["id"], path, repo["head"], entry, after)
            remaining, clean[name] = select_changes(key, origin[name], index, work, pending)
            if pending is None:
                continue
            original[name] = work
            layers = {}
            if index != remaining:
                staged[name], retained[name] = index, remaining
                signature = fingerprint(remaining)
                repo.setdefault("staging", {})[name] = signature
                layers["index"] = [signature, fingerprint(index)]
            before = after
            if clean[name] != work:
                before = fingerprint(clean[name])
                layers["work"] = [before, after]
            if layers:
                require(edits.pop(path, None) == layers,
                        f"Selection differs from host edits: {path}. Preserve the checkout.")
            repo["files"][name] = dict(index=entry, before=before, after=after)
        if pending is None:
            continue
        freeze(output, alias, repo, origin, clean, original)
        pairs[alias] = (clean, original)
        if staged:
            patch = patch_between(retained, staged)
            require(replay(retained, patch, staged) == staged, "Cannot replay staging changes")
            (output / alias / "staged.patch").write_bytes(patch)
            repo["patches"]["staged.patch"] = digest(patch)
    require(not pending, "Unknown or stale selection")
    if pending is not None:
        require(not edits, "Selection omits recorded edits")
        require(any("repair.patch" in r["patches"] for r in task["repos"].values()),
                "No recoverable repair selected")
        task.update(phase="shelving", results=[])
    return pairs


def shelf_plan(task, alias, repo, resuming, pair):
    root = shelf_root(task, repo)
    clean, original = pair
    changes = []
    staging = repo.get("staging", {})
    states, entries = set(), {}
    for name, item in repo["files"].items():
        current, entry = inspect_file(root, name)
        entries[name] = entry
        require(current == original[name] or (resuming and current == clean[name]),
                f"Preserving intervening work: {name}")
        if current != clean[name]:
            changes.append((root / name, current, clean[name]))
        if name in staging:
            done = fingerprint(shelf_index(root, name)) == staging[name]
            require((resuming and done) or entry == item["index"], f"Index drift: {name}")
            states.add(done)
        else:
            require(entry == item["index"], f"Index drift: {name}")
            if resuming and current != clean[name]:
                # The entry digest excludes skip-worktree and assume-unchanged.
                shelf_index(root, name)
    require(len(states) <= 1, "Partial index change")
    patch = None
    if staging:
        data = (HOME / task["id"] / alias / "staged.patch").read_bytes()
        require(digest(data) == repo["patches"]["staged.patch"], "Staging patch changed")
        if False in states:
            patch = data
            apply_index(root, patch, check=True)
    return root, patch, changes, entries


def apply_index(root, patch, check=False):
    subprocess.run([*PATCH_GIT, "-C", root, "apply", "--cached", "--reverse", "--whitespace=nowarn",
                    *(["--check"] if check else []), "-"], input=patch, check=True)


def shelve(task, args):
    if task["phase"] == "saved":
        print(task["id"], "already isolated")
        return
    if not args.take and not args.resume:
        if not args.edits:
            print("Preview only. Cleanup requires independent host edit evidence.")
        prepare_shelf(task, None)
        return
    require(args.exclusive, "Confirm exclusive access before cleanup")
    with tempfile.TemporaryDirectory(dir=HOME) as scratch, tempfile.TemporaryDirectory() as tmp:
        proof = task
        if args.resume:
            require(task["phase"] == "shelving", "No interrupted shelf")
            require(task.get("shelf_edits"), "Unverified legacy shelf. Restore or detach instead.")
            pairs = {alias: images(task, alias) for alias in task["repos"]}
        else:
            require(len(set(args.take)) == len(args.take), "Duplicate selection")
            pairs = prepare_shelf(task, set(args.take), Path(scratch), host_edits(task, args.edits))
            proof = dict(task, id=Path(scratch).name)
        # Exercise the actual export path before touching any original.
        restore(proof, Path(tmp) / "verify")
        for alias, repo in task["repos"].items():
            shelf_plan(proof, alias, repo, args.resume, pairs[alias])
        if not args.resume:
            for alias, repo in task["repos"].items():
                # A crash before persist can leave some complete directories.
                target = safe_path(HOME / task["id"], alias)
                expected = repo["patches"]
                if target.exists():
                    require(target.is_dir() and {p.name for p in target.iterdir()} == expected.keys()
                            and all(digest(safe_path(target, name).read_bytes()) == checksum
                                    for name, checksum in expected.items()),
                            f"Different published patches: {alias}")
                elif expected:
                    (Path(scratch) / alias).rename(target)
            persist(task)
    for alias, repo in task["repos"].items():
        tuple(patches(task, alias))  # Recheck the promoted patch files.
        root, patch, changes, _ = shelf_plan(task, alias, repo, args.resume, pairs[alias])
        if patch:
            apply_index(root, patch)
        for change in changes:
            replace_checked(*change)
        _, pending, remaining, entries = shelf_plan(task, alias, repo, True, pairs[alias])
        require(not pending and not remaining, f"Cleanup incomplete: {alias}")
        for name, entry in entries.items():
            repo["files"][name]["index"] = entry
        repo.pop("staging", None)
    task["phase"] = "saved"
    persist(task)
    print(task["id"], "shelved. Verified host edits, export and remaining index/worktree for registered paths.")
    for alias, repo in task["repos"].items():
        for name, item in repo["files"].items():
            path = safe_path(HOME / task["id"] / "draft", alias + "/" + name)
            if item["after"] and fingerprint(read_file(path)) == item["after"]:
                path.unlink()
