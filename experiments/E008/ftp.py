"""Loopback-only anonymous FTP fixture for E008. Use a private, static, small
tree of sanitized files. Run: python -B ftp.py SERVED_ROOT LOG PORT

Only the startup snapshot is served. Bytes in the log count successful socket
writes. Verify the client's files separately. Anonymous login requires no
password. Give each run a new LOG path outside SERVED_ROOT.
"""

import json
import socket
import socketserver
import stat
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path


HOST = "127.0.0.1"
TIMEOUT = 30
PATH_COMMANDS = {"CWD", "CDUP", "SIZE", "MDTM", "RETR", "LIST", "NLST", "MLSD"}


def snapshot(root):
    entries = {}

    def visit(path, key):
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError("Links and Windows reparse points are not allowed")
        modified = datetime.fromtimestamp(info.st_mtime, timezone.utc).strftime("%Y%m%d%H%M%S")
        if stat.S_ISDIR(info.st_mode):
            entries[key] = (None, modified)
            for child in sorted(path.iterdir()):
                if any(ord(c) < 32 or c == "\\" for c in child.name):
                    raise ValueError("Unsupported FTP name")
                visit(child, key + (child.name,))
        elif key and stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
            entries[key] = (path.read_bytes(), modified)
        else:
            raise ValueError("Expected a directory of regular files without hard links")

    visit(root, ())
    return entries


def locate(cwd, name):
    parts = [] if name.startswith("/") else list(cwd)
    for part in name.split("/"):
        if part == "..":
            if not parts:
                return None
            parts.pop()
        elif part not in ("", "."):
            parts.append(part)
    return tuple(parts)


def listing(entries, key, command):
    rows = []
    directory = entries[key][0] is None
    for path, (content, modified) in entries.items():
        if not path or (path[:-1] if directory else path) != key:
            continue
        name = path[-1]
        kind = "dir" if content is None else "file"
        size = len(content or b"")
        if command == "MLSD":
            name = f"type={kind};size={size};modify={modified}; {name}"
        elif command == "LIST":
            mode = "dr-xr-xr-x" if content is None else "-r--r--r--"
            month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[int(modified[4:6]) - 1]
            name = f"{mode} 1 ftp ftp {size} {month} {modified[6:8]} {modified[:4]} {name}"
        rows.append(name + "\r\n")
    return "".join(rows).encode("utf-8")


class Session(socketserver.StreamRequestHandler):
    timeout = TIMEOUT

    def reply(self, text):
        self.wfile.write((text + "\r\n").encode("utf-8"))

    def close_data(self):
        if self.listener is not None:
            self.listener.close()
            self.listener = None

    def passive(self, command):
        self.close_data()
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.settimeout(TIMEOUT)
        self.listener.bind((HOST, 0))
        self.listener.listen(1)
        port = self.listener.getsockname()[1]
        if command == "EPSV":
            return f"229 Entering Extended Passive Mode (|||{port}|)"
        return f"227 Entering Passive Mode (127,0,0,1,{port // 256},{port % 256})"

    def transfer(self, content, event):
        if self.listener is None:
            return "425 Use PASV or EPSV"
        self.reply("150 Opening data connection")
        try:
            data, peer = self.listener.accept()
            with data:
                if peer[0] != self.client_address[0]:
                    return "425 Unexpected peer"
                data.settimeout(TIMEOUT)
                remaining = memoryview(content)[event["offset"]:]
                with self.server.log_lock:
                    fault = (event["command"] == "RETR" and event["path"].endswith("/together.imagine")
                             and event["path"] not in self.server.interrupted and event["offset"] == 0)
                    if fault:
                        self.server.interrupted.add(event["path"])
                        remaining = remaining[:len(remaining)//2]
                while remaining:
                    sent = data.send(remaining)
                    if not sent:
                        return "426 Transfer stopped"
                    event["bytes"] += sent
                    remaining = remaining[sent:]
                if fault:
                    return "426 Interrupted transfer"
        except OSError:
            return "426 Data connection failed"
        finally:
            self.close_data()
        return "226 Transfer complete"

    def resource(self, command, name, event):
        entries = self.server.entries
        if command == "RETR":
            event["offset"], self.offset = self.offset, 0
        if command == "CDUP":
            name = ".." if self.cwd else "/"
        if command == "LIST" and name in ("-a", "-l", "-al", "-la"):
            name = ""
        key = locate(self.cwd, name)
        if key is None:
            return "550 Outside root"
        event["path"] = "/".join(key) or "."
        if key not in entries:
            return "550 Not found"
        content, modified = entries[key]
        if command in ("CWD", "CDUP"):
            if content is not None:
                return "550 Not a directory"
            self.cwd = key
            return "250 Directory changed"
        if command in ("LIST", "NLST", "MLSD"):
            return self.transfer(listing(entries, key, command), event)
        if content is None:
            return "550 Not a file"
        event["size"] = len(content)
        if command == "SIZE":
            return f"213 {len(content)}"
        if command == "MDTM":
            return "213 " + modified
        if event["offset"] > len(content):
            return "551 Invalid offset"
        return self.transfer(content, event)

    def run_session(self):
        self.reply("220 Anonymous read-only FTP")
        anonymous = False
        while True:
            raw = self.rfile.readline(8193)
            if not raw or len(raw) > 8192:
                return
            verb, _, arg = raw.rstrip(b"\r\n").partition(b" ")
            command = verb.decode("ascii", "replace").upper()
            if command == "QUIT":
                self.reply("221 Bye")
                return
            if command == "USER":
                anonymous = arg.lower() in (b"anonymous", b"ftp")
                self.reply("230 Anonymous login" if anonymous else "530 Anonymous only")
            elif not anonymous:
                self.reply("530 Use anonymous login")
            elif command == "PASS":
                self.reply("230 Anonymous login")
            elif command == "FEAT":
                self.reply("211-Features\r\n UTF8\r\n EPSV\r\n REST STREAM\r\n SIZE\r\n MDTM\r\n211 End")
            elif command in ("TYPE", "NOOP", "OPTS"):
                self.reply("200 OK")
            elif command == "SYST":
                self.reply("215 UNIX Type: L8")
            elif command == "PWD":
                path = "/".join(self.cwd).replace('"', '""')
                self.reply(f'257 "/{path}"')
            elif command in ("EPSV", "PASV"):
                self.reply(self.passive(command))
            elif command == "REST":
                if arg.isdigit() and len(arg) <= 20:
                    self.offset = int(arg)
                    self.reply("350 Restart position accepted")
                else:
                    self.reply("501 Invalid offset")
            elif command in PATH_COMMANDS:
                event = dict(session=self.client_address[1], command=command, path=None, offset=0, bytes=0)
                try:
                    result = self.resource(command, arg.decode("utf-8"), event)
                except UnicodeDecodeError:
                    result = "501 Expected UTF-8"
                event.update(code=int(result[:3]), ok=result.startswith("2"))
                with self.server.log_lock:
                    event["time"] = datetime.now(timezone.utc).isoformat()
                    print(json.dumps(event), file=self.server.log, flush=True)
                self.reply(result)
            else:
                self.reply("502 Unsupported command")

    def handle(self):
        self.cwd = ()
        self.offset = 0
        self.listener = None
        try:
            self.run_session()
        except (ConnectionError, socket.timeout):
            pass
        finally:
            self.close_data()


def main(root, logfile, port):
    if root.resolve() in logfile.resolve().parents:
        raise ValueError("Use a separate log outside the served tree")
    entries = snapshot(root)
    with socketserver.ThreadingTCPServer((HOST, port), Session) as server:
        server.daemon_threads = True
        server.entries = entries
        server.log_lock = threading.Lock()
        server.interrupted = set()
        with logfile.open("x", encoding="utf-8", newline="\n") as server.log:
            print(server.server_address[1], flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]))
