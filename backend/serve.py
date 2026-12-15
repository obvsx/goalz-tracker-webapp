"""One command to run the web app: `./goalz serve` (or `python serve.py`).

- With DATABASE_URL set (in the environment or in backend/.env) it uses that
  database and creates it when the server allows.
- Without it, it starts a private PostgreSQL for this checkout in
  backend/.pgdata (made with `initdb` on first run, listening on 127.0.0.1
  only, with a random password in backend/.pgdata.password), and stops it
  again when the app stops.

Then it creates the tables, loads the demo data when the database is empty,
opens the browser and runs the app until Ctrl+C.
"""

from __future__ import annotations

import argparse
import glob
import os
import re
import secrets
import signal
import shutil
import socket
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
PGDATA = HERE / ".pgdata"
DB_NAME = "goalz"
DB_USER = "goalz"

PG_HINT = """PostgreSQL was not found. Install it, then run this again:
  macOS:          brew install postgresql@16
  Debian/Ubuntu:  sudo apt install postgresql
  Or point the app at any PostgreSQL 14+ you already have:
  DATABASE_URL=postgresql+psycopg://user:password@host:5432/goalz ./goalz serve"""


def _say(msg: str) -> None:
    print(f"goalz: {msg}", flush=True)


def configured_url() -> str | None:
    """DATABASE_URL from the environment or backend/.env, if the user set one."""
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    env = HERE / ".env"
    if env.is_file():
        for line in env.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "DATABASE_URL" and value.strip():
                return value.strip().strip('"').strip("'")
    return None


def pg_major(bin_dir: Path) -> str | None:
    """The PostgreSQL major version of the binaries in `bin_dir` ("16"), from pg_ctl --version."""
    try:
        out = subprocess.run([str(bin_dir / "pg_ctl"), "--version"], capture_output=True, text=True).stdout
    except OSError:
        return None
    m = re.search(r"(\d+)(?:\.\d+)*", out)
    return m.group(1) if m else None


def find_pg_bin(data: Path | None = PGDATA) -> Path | None:
    """The folder holding initdb and pg_ctl: PATH first, then the usual install places. When
    `data` already holds a cluster, only binaries of its major version can run it."""
    need = None
    if data is not None and (data / "PG_VERSION").exists():
        need = (data / "PG_VERSION").read_text().strip()
    candidates = []
    found = shutil.which("pg_ctl")
    if found and shutil.which("initdb"):
        candidates.append(Path(found).parent)
    patterns = [
        "/opt/homebrew/opt/postgresql@*/bin", "/usr/local/opt/postgresql@*/bin",
        "/opt/homebrew/opt/postgresql/bin", "/usr/local/opt/postgresql/bin",
        "/usr/lib/postgresql/*/bin", "/usr/pgsql-*/bin",
        "/Applications/Postgres.app/Contents/Versions/*/bin",
    ]

    def version(p: Path) -> int:
        digits = "".join(ch for ch in p.parent.name.split("@")[-1].split("-")[-1] if ch.isdigit())
        return int(digits) if digits else 0

    candidates += sorted((Path(p) for pat in patterns for p in glob.glob(pat)), key=version, reverse=True)
    for p in candidates:
        if (p / "pg_ctl").exists() and (p / "initdb").exists() and (need is None or pg_major(p) == need):
            return p
    if need is not None and candidates:
        raise SystemExit(
            f"goalz: the private database ({data.name}) was made by PostgreSQL {need}, and PostgreSQL "
            f"{need} was not found (found: {', '.join(sorted({pg_major(p) or '?' for p in candidates}))}).\n"
            f"  Install PostgreSQL {need} (macOS: brew install postgresql@{need}),\n"
            f"  or start over from the demo data: ./goalz serve --reset")
    return None


def free_port(start: int) -> int:
    for port in range(start, start + 200):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise SystemExit(f"goalz: no free port from {start}")


class PrivatePostgres:
    """A PostgreSQL cluster that lives in backend/.pgdata and belongs to this checkout."""

    def __init__(self, bin_dir: Path, data: Path = PGDATA):
        self.bin = bin_dir
        self.data = data
        self.port = 0
        self.started_here = False
        self.password_file = data.parent / (data.name + ".password")

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([str(self.bin / args[0]), *args[1:]],
                              capture_output=True, text=True)

    @property
    def lock(self) -> Path:
        return self.data / "goalz-serve.pid"

    def owner(self) -> int | None:
        """The pid of a live `./goalz serve` using this cluster, if any (a stale file is ignored)."""
        try:
            pid = int(self.lock.read_text().strip())
            os.kill(pid, 0)
        except (OSError, ValueError):
            return None
        return pid if pid != os.getpid() else None

    def claim(self) -> None:
        """Mark the cluster as this serve's, refusing when another serve is running on it: when
        that one stops it stops the cluster, under this one."""
        other = self.owner()
        if other is not None:
            raise SystemExit(f"goalz: the app is already running from this folder (process {other}); "
                             f"use that one, or stop it (Ctrl+C) first")
        self.lock.write_text(str(os.getpid()))

    def running_port(self) -> int | None:
        """The port of a cluster already running from this folder, if any."""
        if self._run("pg_ctl", "status", "-D", str(self.data)).returncode != 0:
            return None
        lines = (self.data / "postmaster.pid").read_text().splitlines()
        return int(lines[3]) if len(lines) > 3 else None

    def start(self) -> str:
        if not (self.data / "PG_VERSION").exists():
            _say(f"creating a private PostgreSQL in {self.data.relative_to(HERE.parent)}")
            # A random password (TCP on 127.0.0.1 is open to every local user), kept
            # next to the data with owner-only rights, outside the cluster folder itself.
            self.password_file.unlink(missing_ok=True)
            fd = os.open(self.password_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(secrets.token_hex(24))
            r = self._run("initdb", "-D", str(self.data), "-U", DB_USER,
                          f"--pwfile={self.password_file}", "--auth=scram-sha-256",
                          "--encoding=UTF8", "--no-locale")
            if r.returncode != 0:
                raise SystemExit(f"goalz: initdb failed:\n{r.stderr}")
        self.claim()
        port = self.running_port()
        if port is None:
            port = free_port(5544)
            opts = (f"-p {port} -c listen_addresses=127.0.0.1 "
                    f"-c unix_socket_directories=''")
            r = self._run("pg_ctl", "start", "-w", "-D", str(self.data),
                          "-l", str(self.data / "server.log"), "-o", opts)
            if r.returncode != 0:
                log = (self.data / "server.log")
                tail = log.read_text()[-2000:] if log.exists() else r.stderr
                raise SystemExit(f"goalz: PostgreSQL did not start:\n{tail}")
            self.started_here = True
            _say(f"PostgreSQL running on 127.0.0.1:{port}")
        else:
            _say(f"using the private PostgreSQL already running on 127.0.0.1:{port}")
        self.port = port
        password = self.password_file.read_text().strip() if self.password_file.exists() else ""
        auth = f"{DB_USER}:{password}" if password else DB_USER
        return f"postgresql+psycopg://{auth}@127.0.0.1:{port}/{DB_NAME}"

    def stop(self) -> None:
        if self.owner() is None and self.lock.exists():
            self.lock.unlink(missing_ok=True)
        if self.started_here:
            self._run("pg_ctl", "stop", "-m", "fast", "-D", str(self.data))
            _say("PostgreSQL stopped")


def ensure_database(url: str) -> None:
    """Creates the database named in `url` when it is missing and the server allows it."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url
    from sqlalchemy.exc import SQLAlchemyError

    target = make_url(url)
    probe = create_engine(target)
    try:
        probe.connect().close()
        return
    except SQLAlchemyError as e:
        first = getattr(e, "orig", None) or e
    finally:
        probe.dispose()
    # A connection error carries no SQLSTATE (psycopg) and its text is in the server's language,
    # so ask the server itself whether the database is there (3D000 = invalid_catalog_name).
    admin = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            if getattr(first, "sqlstate", None) != "3D000" and c.execute(
                    text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": target.database}).first():
                raise SystemExit(f"goalz: cannot connect to the database:\n{first}")
            c.execute(text('CREATE DATABASE "%s"' % target.database.replace('"', '""')))
    except SQLAlchemyError as e:
        raise SystemExit(f"goalz: cannot connect to the database:\n{first}\n"
                         f"and cannot create it:\n{getattr(e, 'orig', None) or e}") from None
    finally:
        admin.dispose()
    _say(f"created database {target.database}")


def prepare(url: str) -> None:
    """Tables and, for an empty database, the demo data."""
    os.environ["DATABASE_URL"] = url
    sys.path.insert(0, str(HERE))
    import seed  # noqa: E402  (reads DATABASE_URL on import)
    seed.run()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="goalz serve", description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8000, help="app port (default 8000, or the next free one)")
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser")
    ap.add_argument("--reset", action="store_true",
                    help="delete the private database first (backend/.pgdata) and start from the demo data")
    args = ap.parse_args(argv)

    pg = None
    url = configured_url()
    if url:
        if args.reset:
            raise SystemExit("goalz: --reset only applies to the private database, not to DATABASE_URL")
        _say("using DATABASE_URL")
    else:
        bin_dir = find_pg_bin(None if args.reset else PGDATA)
        if bin_dir is None:
            print(PG_HINT, file=sys.stderr)
            return 1
        pg = PrivatePostgres(bin_dir)
        if args.reset and PGDATA.exists():
            if pg.owner() is not None:
                raise SystemExit(f"goalz: the app is running from this folder (process {pg.owner()}); "
                                 f"stop it (Ctrl+C) before --reset")
            if pg.running_port() is not None:
                pg._run("pg_ctl", "stop", "-m", "fast", "-D", str(PGDATA))
            shutil.rmtree(PGDATA)
            pg.password_file.unlink(missing_ok=True)
            _say("deleted the private database")
        url = pg.start()

    try:
        ensure_database(url)
        prepare(url)
        port = free_port(args.port)
        address = f"http://127.0.0.1:{port}/"
        _say(f"app at {address}  (Ctrl+C stops it)")
        if not args.no_browser:
            threading.Timer(1.5, webbrowser.open, args=(address,)).start()
        # closing the terminal window (SIGHUP) or `kill` (SIGTERM) stops the app like Ctrl+C, so the
        # private PostgreSQL is stopped too (uvicorn re-sends SIGTERM to this handler after its shutdown)
        for name in ("SIGHUP", "SIGTERM"):
            if hasattr(signal, name):
                signal.signal(getattr(signal, name), lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
        import uvicorn
        uvicorn.run("app.main:app", host="127.0.0.1", port=port, log_level="warning")
    except KeyboardInterrupt:
        pass
    finally:
        if pg:
            pg.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
