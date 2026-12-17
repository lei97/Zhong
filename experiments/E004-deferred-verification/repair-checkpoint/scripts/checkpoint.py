"""Save repair patches separately from local inputs. Requires Python 3.10+ and Git."""

import argparse
import base64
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


STATE = os.environ.get("LOCALAPPDATA", "~/AppData/Local") if os.name == "nt" else "~/.local/state"
HOME = Path(os.environ.get("REPAIR_CHECKPOINT_HOME", Path(STATE) / "repair-checkpoint")).expanduser().resolve()
GIT = ["git", "--no-optional-locks", "--literal-pathspecs", "-c", "diff.autoRefreshIndex=false"]
# Scratch patches describe actual bytes, even when Git normalizes the checkout.
PATCH_GIT = [*GIT, "-c", "core.autocrlf=false"]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def private_store(path):
    if os.name != "nt":
        info = path.stat()
        return info.st_uid == os.getuid() and not info.st_mode & 0o077

    # Windows stat bits don't represent access control. Check the existing
    # owner and DACL without changing permissions on a user-supplied path.
    import ctypes as ct

    api = ct.WinDLL("advapi32", use_last_error=True)

    def check(ok):
        if not ok:
            raise ct.WinError(ct.get_last_error())

    def query(fn, *args):
        size = ct.c_ulong()
        fn(*args, None, 0, ct.byref(size))
        if not size.value:
            raise ct.WinError(ct.get_last_error())
        buf = ct.create_string_buffer(size.value)
        check(fn(*args, buf, len(buf), ct.byref(size)))
        return buf

    # TokenUser begins with the current user's SID pointer. Keep both buffers alive.
    token = query(api.GetTokenInformation, ct.c_void_p(-4), 1)  # GetCurrentProcessToken()
    user = ct.c_void_p.from_buffer(token)
    sd = query(api.GetFileSecurityW, str(path), 0x1 | 0x4)  # owner and DACL
    owner, acl = ct.c_void_p(), ct.c_void_p()
    present, defaulted = ct.c_int(), ct.c_int()
    check(api.GetSecurityDescriptorOwner(sd, ct.byref(owner), ct.byref(defaulted)))
    check(api.GetSecurityDescriptorDacl(sd, ct.byref(present), ct.byref(acl), ct.byref(defaulted)))
    if not (owner and present.value and acl):
        return False
    system, admins, owner_rights = 22, 26, 71  # WELL_KNOWN_SID_TYPE
    if not (api.EqualSid(owner, user) or api.IsWellKnownSid(owner, admins)):
        return False
    sizes = (ct.c_ulong * 3)()  # ACL_SIZE_INFORMATION
    check(api.GetAclInformation(acl, sizes, ct.sizeof(sizes), 2))
    for i in range(sizes[0]):
        ace = ct.c_void_p()
        check(api.GetAce(acl, i, ct.byref(ace)))
        kind = ct.c_ubyte.from_address(ace.value).value
        if kind == 1:  # ACCESS_DENIED_ACE
            continue
        if kind != 0:  # fail closed on unfamiliar ACE layouts
            return False
        sid = ct.c_void_p(ace.value + 8)  # ACCESS_ALLOWED_ACE header and mask
        if not (api.EqualSid(sid, user) or any(api.IsWellKnownSid(sid, k)
                                               for k in (system, admins, owner_rights))):
            return False
    return True


def store_lock(lock, acquire):
    if os.name == "nt":
        import msvcrt
        # All sessions lock byte zero, even when the file is empty.
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK if acquire else msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(lock, fcntl.LOCK_EX if acquire else fcntl.LOCK_UN)


def git(root, *args):
    return subprocess.check_output([*GIT, "-C", root, *args])


def top(root):
    return Path(os.fsdecode(git(root, "rev-parse", "--show-toplevel").rstrip(b"\n"))).resolve()


def outside_repos(path):
    probe = path
    while not probe.exists():
        require(probe.parent != probe, f"Unavailable directory: {path}")
        probe = probe.parent
    result = subprocess.run([*GIT, "-C", probe, "rev-parse", "--git-dir"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    require(result.returncode != 0, f"Choose a directory outside Git repositories: {path}")


def valid_component(part):
    if not part or part.casefold() in {".", "..", ".git"}:
        return False
    if os.name == "nt":
        if "\\" in part or ":" in part or part.endswith((" ", ".")) or part.casefold() == "git~1":
            return False
        if hasattr(os.path, "isreserved"):
            return not os.path.isreserved(part)
        return not Path(part).is_reserved()
    return True


def safe_path(root, name):
    parts = name.split("/")
    require(all(map(valid_component, parts)), f"Unsafe path: {name}")
    path = root / name
    require(path.is_relative_to(root) and path.resolve() == path and not path.is_symlink(),
            f"Indirect path: {path}")
    return path


def file_mode(info):
    if os.name == "nt":
        # Windows reports synthetic execute bits (even based on the suffix).
        return 0o644 if info.st_mode & stat.S_IWRITE else 0o444
    require(not info.st_mode & 0o7000, "Special POSIX permission bits are unsupported")
    return info.st_mode & 0o777


def git_mode(mode):
    return 0o644 if os.name == "nt" else int(mode, 8) & 0o777


def set_mode(stream, mode):
    if os.name != "nt":
        os.fchmod(stream.fileno(), mode)


def read_file(path):
    if not path.exists():
        return None
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, f"Expected a regular file: {path}")
    return [file_mode(info), base64.b64encode(path.read_bytes()).decode("ascii")]


def write_new(path, image):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(base64.b64decode(image[1], validate=True))
        set_mode(stream, image[0])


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


def selected_entries(root, names, *args):
    # Keep literal path arguments bounded. Git returns entries in tree order.
    paths = list(names)
    for i in range(0, len(paths), 64):
        batch = paths[i:i+64]
        for entry in git(root, *args, "--", *batch).split(b"\0"):
            if entry:
                meta, _, raw = entry.partition(b"\t")
                name = os.fsdecode(raw)
                require(name in batch, f"Unexpected Git entry: {name}")
                yield name, meta, entry


def index_entries(root, names):
    entries = dict.fromkeys(names, digest(b""))
    for name, meta, entry in selected_entries(root, names, "ls-files", "--stage", "-z"):
        require(meta.startswith((b"100644 ", b"100755 ")) and meta.endswith(b" 0"),
                f"Unsupported index entry: {name}")
        entries[name] = digest(entry + b"\0")
    return entries


HELD = {"applying", "active", "releasing"}


def available(task, root):
    for other in tasks():
        if other["id"] != task["id"] and (other["phase"] in HELD or other["phase"] == "shelving"):
            for repo in other["repos"].values():
                require(Path(repo["root"]) != root, f"Repository held by {other['id']}: {root}")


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


def committed(repo, names):
    images = dict.fromkeys(names)
    blobs = []
    for name, meta, _ in selected_entries(repo["root"], names, "ls-tree", "-z", repo["head"]):
        mode, kind, oid = meta.split()
        require(mode in (b"100644", b"100755") and kind == b"blob", f"Unsupported Git entry: {name}")
        blobs.append((name, git_mode(mode), oid))
    if blobs:
        for name, mode, stream, size in blob_stream(repo, blobs):
            data = stream.read(size)
            require(len(data) == size, f"Short read: {name}")
            images[name] = [mode, base64.b64encode(data).decode("ascii")]
    return images


def populate(target, images):
    target.mkdir()
    for name, image in images.items():
        if image is not None:
            write_new(safe_path(target, name), image)


def patch_between(left, right):
    with tempfile.TemporaryDirectory(dir=HOME) as work:
        populate(Path(work) / "a", left)
        populate(Path(work) / "b", right)
        proc = subprocess.run([*PATCH_GIT, "diff", "--no-index", "--no-prefix", "--no-renames",
                               "--no-ext-diff", "--no-textconv", "--binary", "--full-index",
                               "--no-color", "a", "b"], cwd=work, stdout=subprocess.PIPE)
        require(proc.returncode in (0, 1), "Could not generate patch")
        return proc.stdout


def apply_patch(target, patch):
    if patch:
        subprocess.run([*PATCH_GIT, "apply", "--whitespace=nowarn", "-p1", "-"],
                       cwd=target, input=patch, check=True)


def replay(images, patch, expected):
    if patch:
        with tempfile.TemporaryDirectory(dir=HOME) as work:
            target = Path(work) / "files"
            populate(target, images)
            apply_patch(target, patch)
            images = {name: read_file(safe_path(target, name)) for name in images}
    else:
        images = images.copy()
    # Git only tracks the executable bit. Restore the saved permissions
    # independently of the umask that git apply used in the scratch directory.
    if os.name == "posix":
        for name, signature in expected.items():
            if signature is not None and images[name] is not None:
                images[name] = [signature[0], images[name][1]]
    return images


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


def images(task, alias, original=None):
    repo = task["repos"][alias]
    inputs, repair = patches(task, alias)
    base = committed(repo, repo["files"]) if original is None else original
    base = replay(base, inputs, {n: f["before"] for n, f in repo["files"].items()})
    edited = replay(base, repair, {n: f["after"] for n, f in repo["files"].items()})
    for name, item in repo["files"].items():
        require(fingerprint(base[name]) == item["before"] and fingerprint(edited[name]) == item["after"],
                f"Replayed files disagree with the saved input: {name}")
    return base, edited


def draft_file(folder, repo, name, before, edited, entry, original):
    target = safe_path(folder, name)
    require(not target.exists(), f"Draft file already exists: {target}")
    if edited is not None:
        write_new(target, edited)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
    item = {"index": entry}
    if before and original and before[1] == original[1] and before[0] != original[0]:
        item["base_mode"] = before[0]
    elif before != original:
        item["base"] = before
    repo["files"][name] = item


def add(task, args):
    require(task["phase"] == "draft", "Saved repairs are frozen")
    root = Path(args.repo).resolve()
    require(top(root) == root and not HOME.is_relative_to(root), "Use a repository root outside the store")
    alias = args.alias
    require(re.fullmatch(r"[a-z0-9][a-z0-9_-]*", alias) and alias != "draft"
            and valid_component(alias), "Invalid alias")
    repos = task["repos"]
    require(all(other == alias or Path(data["root"]) != root for other, data in repos.items()),
            "Reuse the existing repository alias")
    existing = repos.get(alias, {})
    from_ref = existing.get("from_ref", False)
    if args.ref is not None:
        require(args.ref and (not existing or (from_ref and existing["branch"] == args.ref)),
                "A repository's input source is fixed on first registration")
        from_ref = True
    if from_ref:
        revision = existing.get("head") or git(
            root, "rev-parse", "--verify", "--end-of-options", args.ref + "^{commit}").decode().strip()
    else:
        available(task, root)
        revision = head(root)
    if alias not in repos:
        repos[alias] = {"root": str(root), "head": revision, "branch": args.ref or branch(root), "files": {}}
        if from_ref:
            repos[alias]["from_ref"] = True
        if not args.paths:
            persist(task)
    repo = repos[alias]
    require(Path(repo["root"]) == root and repo["head"] == revision, "Repository or revision changed")
    draft = HOME / task["id"] / "draft" / alias
    paths = {}
    checked = {root}
    for name in args.paths:
        if os.name == "nt":
            name = name.replace("\\", "/").removeprefix("./")
        path = safe_path(draft if from_ref else root, name)
        if not from_ref and os.name == "nt":
            name = path.resolve().relative_to(root).as_posix()
        if not from_ref and path.parent not in checked:
            require(top(path.parent) == root, f"Use the owning repository: {path}")
            checked.add(path.parent)
        if name not in repo["files"]:
            paths[name] = path
    entries = {} if from_ref else index_entries(root, paths)
    originals = committed(repo, paths)
    for name, path in paths.items():
        before = originals[name] if from_ref else read_file(path)
        draft_file(draft, repo, name, before, before, entries.get(name), originals[name])
        persist(task)
    print(draft if args.paths else revision)
    related(task)


def freeze(folder, alias, repo, origin, base, edited):
    repo["patches"] = {}
    for filename, left, right in (("inputs.patch", origin, base), ("repair.patch", base, edited)):
        if left == right:
            continue
        data = patch_between(left, right)
        require(replay(left, data, right) == right,
                "Patch cannot reproduce draft. Check permissions and filters.")
        if not data:
            continue
        (folder / alias).mkdir(exist_ok=True)
        (folder / alias / filename).write_bytes(data)
        repo["patches"][filename] = digest(data)
    return base != edited


def save(task, args):
    require(task["phase"] == "draft", "Saved repairs are frozen")
    identities(args.runtime, allow_unpinned=True)
    modes = {}
    for spec in args.mode:
        require(os.name == "posix", "--mode requires POSIX permissions")
        key, _, mode = spec.rpartition("=")
        alias, _, name = key.partition("/")
        require(name in task["repos"].get(alias, {}).get("files", {}), f"Unregistered file: {spec}")
        require(key not in modes and re.fullmatch("0?[4-7][0-7]{2}", mode),
                f"Specify one owner-readable octal mode per file: {spec}")
        modes[key] = int(mode, 8)
    folder = HOME / task["id"]
    draft = folder / "draft"
    scratch = {}
    changed = False
    for alias, repo in task["repos"].items():
        files = repo["files"]
        origin = committed(repo, files)
        base = {name: item.pop("base", origin[name]) for name, item in files.items()}
        edited = {}
        for name, item in files.items():
            if "base_mode" in item:
                base[name] = [item.pop("base_mode"), origin[name][1]]
            key = alias + "/" + name
            path = safe_path(draft, key)
            image = read_file(path)
            if item.pop("inherited_deletion", False) and image is None:
                require(key not in modes, f"Cannot set permissions on a deleted file: {key}")
                edited[name] = None
                item.update(before=fingerprint(base[name]), after=None)
                continue
            require(image is not None, f"Missing draft file: {path}")
            scratch[path] = image
            # Editors may replace a draft with a new inode and a different umask.
            # Keep the actual draft for cleanup, and its registered mode for replay.
            if key in modes:
                item["mode"] = modes[key]
            mode = item.get("mode", (base[name] or image)[0])
            edited[name] = [mode, image[1]]
            item.update(before=fingerprint(base[name]), after=fingerprint(edited[name]))
        changed |= freeze(folder, alias, repo, origin, base, edited)
    for path in draft.rglob("*"):
        require(not path.is_symlink() and (path.is_dir() or path in scratch),
                f"Unregistered draft file: {path}")
    require(changed, "No repair changes to save. Use --mode for intentional POSIX mode changes.")
    task.update(phase="saved", results=[])
    for field in ("check", "expect", "needs", "notes", "runtime"):
        if value := getattr(args, field):
            task[field] = value
    persist(task)
    # Remove only the drafts actually read above.
    for path, expected in scratch.items():
        if path.resolve() == path and read_file(path) == expected:
            path.unlink()
    print(folder)
    related(task)


def last_pinned(task):
    for run in reversed(task.get("results", [])):
        if run.get("target") in (None, "current"):
            continue
        # Older reports omitted the build IDs when they matched the loaded IDs.
        if task.get("runtime") or run.get("loaded") or run.get("built_from"):
            if run.get("built_from") != task["id"] or not run.get("built") or not run.get("loaded"):
                return None
        return run
    return None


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
        if not args.path or (args.path.is_relative_to(root)
                             and args.path.relative_to(root).as_posix() in repo["files"]):
            return True
    return False


def values(task, key):
    value = task.get(key, [])
    return value if isinstance(value, list) else [value]


def identities(tags, *, allow_unpinned=False):
    result = {}
    for tag in tags:
        key, sep, value = tag.partition("=")
        require(key and key.strip() == key and value.strip() == value
                and (value or (allow_unpinned and not sep)), f"Invalid component identity: {tag!r}")
        require(not value or not result.get(key) or result[key] == value, f"Conflicting build IDs for {key}")
        result[key] = value or result.get(key)
    return result


def mode_delta(before, after):
    if before and after and before[0] != after[0]:
        return f" ({before[0]:04o} -> {after[0]:04o})"
    return ""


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
        if task["phase"] == "active" and task["mode"] == "current":
            print("source", current_source(task))
        related(task)
        for alias, repo in task["repos"].items():
            print(alias, repo["root"], repo.get("branch", "?"), repo["head"])
            for name, item in repo["files"].items():
                before, after = item.get("before"), item.get("after")
                status = "changed" if after != before else "input"
                print(" ", name, status + mode_delta(before, after))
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
            yield os.fsdecode(name), git_mode(mode), oid


def blob_stream(repo, entries):
    """Each consumer reads exactly the declared size before requesting the next blob."""
    with subprocess.Popen([*GIT, "-C", repo["root"], "cat-file", "--batch"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as cat:
        for name, mode, oid in entries:
            cat.stdin.write(oid + b"\n")
            cat.stdin.flush()
            header = cat.stdout.readline().split()
            require(header[:2] == [oid, b"blob"], f"Missing blob: {name}")
            yield name, mode, cat.stdout, int(header[2])
            require(cat.stdout.read(1) == b"\n", f"Invalid blob: {name}")
        cat.stdin.close()
        require(cat.wait() == 0, "Git export failed")


def export_sources(repo, target):
    """Read the pinned tree, even if the original checkout has since moved."""
    target.mkdir()
    for name, mode, stream, remaining in blob_stream(repo, tree_files(repo)):
        path = safe_path(target, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            while remaining:
                chunk = stream.read(min(remaining, 1024 * 1024))
                require(chunk, f"Short read: {name}")
                remaining -= f.write(chunk)
            set_mode(f, mode)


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
        expected = {name: item["after"] for name, item in repo["files"].items()}
        if os.name == "posix":
            for name, signature in expected.items():
                if signature is None:
                    continue
                path = safe_path(dest, name)
                info = path.lstat()
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, f"Expected a regular file: {path}")
                if file_mode(info) != signature[0]:
                    path.chmod(signature[0])
        check_files(dest, expected)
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
        require(stat.S_ISREG(info.st_mode) and file_mode(info) == mode, f"Mode changed: {path}")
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
        originals = committed(repo, repo["files"])
        base, edited = images(source, alias, originals)
        clone = {k: repo[k] for k in ("root", "head", "branch", "from_ref") if k in repo}
        clone["files"] = {}
        task["repos"][alias] = clone
        for name, item in repo["files"].items():
            draft_file(HOME / task["id"] / "draft" / alias, clone, name,
                       base[name], edited[name], item["index"], originals[name])
            if edited[name] is None:
                clone["files"][name]["inherited_deletion"] = True
            if "mode" in item:
                clone["files"][name]["mode"] = item["mode"]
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
            key = by_root.setdefault(Path(repo["root"]), alias)
            part = combined.setdefault(key, {"root": repo["root"], "head": repo["head"],
                                             "branch": repo.get("branch"), "files": {}})
            require(Path(part["root"]) == Path(repo["root"]) and part["head"] == repo["head"],
                    f"Different revisions or ambiguous repository alias: {key}")
            if repo.get("from_ref"):
                part["from_ref"] = True
            base, edited = images(task, alias)
            for name, item in repo["files"].items():
                previous = part["files"].get(name)
                if previous:
                    require(previous["base"] == base[name] and previous["index"] == item["index"],
                            f"Different starting inputs: {key}/{name}")
                    edited[name] = merge(f"{key}/{name}", base[name], previous["edited"], edited[name])
                    if "mode" in previous and edited[name] == previous["edited"]:
                        item = previous
                part["files"][name] = dict(item, base=base[name], edited=edited[name],
                                           after=fingerprint(edited[name]))
    identities((v for source in sources for v in values(source, "runtime")), allow_unpinned=True)
    task = new_task("Combined repair", ids)
    for alias, repo in combined.items():
        base = {name: item.pop("base") for name, item in repo["files"].items()}
        edited = {name: item.pop("edited") for name, item in repo["files"].items()}
        origin = committed(repo, base)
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
    return read_file(path), index_entries(root, [name])[name]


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
        require(not repo.get("from_ref"), "Use restore for candidates based on --ref")
        root = checkout(repo)
        available(task, root)
        revision = head(root)
        files = repo["files"]
        if not onto_current:
            require(revision == repo["head"], f"Revision changed: {root}")
            check_other_edits(root, files)
        current, entries = {}, {}
        for name, item in files.items():
            # Older candidates could capture an editor's mode without intent.
            if item["before"] and item["after"]:
                require(item["after"][0] == item.get("mode", item["before"][0]),
                        f"Unconfirmed permissions for {alias}/{name}. Revise and save before applying.")
            current[name], entries[name] = inspect_file(root, name)
            if not onto_current:
                require(fingerprint(current[name]) == item["before"] and entries[name] == item["index"],
                        f"File or index changed: {root / name}")
        if onto_current:
            base, candidate = images(task, alias)
            result = {n: merge(n, base[n], candidate[n], current[n]) for n in files}
        else:
            _, repair = patches(task, alias)
            result = replay(current, repair, {n: f["after"] for n, f in files.items()})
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
            set_mode(f, after[0])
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
    for path, before, after in plan:
        print(f"{path}{mode_delta(before, after)}")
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
    if task.get("mode") == "current":
        print("source", current_source(task))


def current_source(task):
    # A build of the moving checkout cannot attest to the pinned repair.
    inputs = {k: [v["head"], v["diff"], v["expected"]] for k, v in task["journal"].items()}
    return task["id"] + "+" + digest(json.dumps(inputs, sort_keys=True).encode())[:16]


def record(task, args):
    require(task["phase"] in {"saved", "active"}, "Save or finish recovery first")
    require(args.evidence.strip(), "Give the evidence or the reason the run is blocked")
    where = Path(args.directory).resolve() if args.directory else None
    run = {"outcome": args.outcome, "evidence": args.evidence}
    observed = identities(args.loaded)
    built = identities(args.built)
    if args.built_from:
        run["built_from"] = args.built_from
    if args.built:
        run["built"] = args.built
    if args.loaded:
        run["loaded"] = args.loaded
    if args.outcome != "blocked":
        require(where or task["phase"] == "active", "Identify the restored directory or active checkout")
        if where:
            require(export_id(where) in task.get("exports", []), "Use this candidate's own restored directory")
        required = identities(values(task, "runtime"), allow_unpinned=True)
        if required or built or observed or args.built_from:
            source = task["id"] if where or task["mode"] == "pinned" else current_source(task)
            require(args.built_from == source, f"Build must trace to source {source}. Record blocked if unknown.")
            require(built and built == observed, "Built and loaded IDs must match. Record blocked instead.")
            for name, pin in required.items():
                require(name in built and (not pin or built[name] == pin),
                        f"Missing or unexpected build for {name}. Record blocked instead.")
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
    for name in ("show", "shelve", "revise", "add", "save", "restore", "preview", "apply", "release", "record", "detach"):
        sub = commands.add_parser(name)
        sub.add_argument("id")
        if name == "shelve":
            selection = sub.add_mutually_exclusive_group()
            selection.add_argument("--take", nargs="+", metavar="KEY")
            selection.add_argument("--continue", dest="resume", action="store_true")
            sub.add_argument("--exclusive", action="store_true")
        elif name == "show":
            sub.add_argument("--history", action="store_true")
        elif name == "add":
            sub.add_argument("alias")
            sub.add_argument("repo")
            sub.add_argument("paths", nargs="*", help="Omit to pin only this repository's commit")
            sub.add_argument("--ref", help="Read a local Git revision instead of the checkout. Restore only.")
        elif name == "save":
            for option in ("--check", "--expect", "--needs", "--notes"):
                sub.add_argument(option)
            sub.add_argument("--runtime", action="append", default=[], metavar="NAME[=ID]",
                             help="Require build and loaded IDs for this component, optionally pin the ID")
            sub.add_argument("--mode", action="append", default=[], metavar="ALIAS/PATH=0640",
                             help="Explicit POSIX permissions, owner read required. Repeat per file.")
        elif name == "restore":
            sub.add_argument("destination")
        elif name in ("apply", "release", "detach"):
            sub.add_argument("--exclusive", required=True, action="store_true",
                             help="I have exclusive access to these original paths")
        elif name == "record":
            sub.add_argument("--directory")
            sub.add_argument("--built-from", help="Source ID from the build record (candidate ID or current source)")
            sub.add_argument("--built", action="append", default=[], metavar="NAME=ID",
                             help="Component identity from the build output")
            sub.add_argument("--loaded", action="append", default=[], metavar="NAME=ID",
                             help="Component identity observed in the running process")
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
    if cmd == "shelve":
        # Keep the host's edit evidence out of Git subprocesses.
        args.edits = os.environ.pop("REPAIR_CHECKPOINT_EDITS", "")
    require(not any(key in os.environ for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")),
            "Unset Git directory overrides")
    outside_repos(HOME)
    if cmd == "list" and not HOME.exists():
        return
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(private_store(HOME), f"Use a private store owned by you: {HOME}")
    with (HOME / ".lock").open("a+b") as lock:
        store_lock(lock, True)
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
            elif cmd == "shelve":
                # Share the running CLI's store and lock with the optional helper.
                sys.modules.setdefault("checkpoint", sys.modules[__name__])
                from shelving import shelve
                shelve(task, args)
            elif cmd == "restore":
                store_lock(lock, False)
                target = restore(task, args.destination)
                store_lock(lock, True)
                task = load(args.id)
                task.setdefault("exports", []).append(export_id(target))
                persist(task)
                print(target)
            elif cmd == "record":
                record(task, args)
            elif cmd == "detach":
                require(task["phase"] in HELD or task["phase"] == "shelving", "No held paths")
                journal = task.pop("journal", {"phase": task["phase"]})
                task["phase"] = "saved"
                task.setdefault("detached", []).append(dict(reason=args.reason, journal=journal))
                persist(task)
            else:
                original(task, args)


if __name__ == "__main__":
    if os.name == "nt":
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
