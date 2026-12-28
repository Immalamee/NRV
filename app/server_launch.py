"""Validate the server profile before importing any application storage modules."""

import os
import socket
from contextlib import ExitStack
from pathlib import Path


def configure():
    project = Path(__file__).resolve().parents[1]
    root = Path(os.getenv("NRV_SERVER_ROOT", project / "server-data")).expanduser().resolve()
    protected = [project / "app/storage", project / "frontend"]
    for name in ("CURRENT", "DEV", "DEVC"):
        sibling = (project.parent / name).resolve()
        if sibling != project:
            protected.append(sibling)
    for key in ("NRV_STORAGE_ROOT", "NRV_JOBS_ROOT", "NRV_ORIGINAL_WORK_ROOT"):
        if os.getenv(key):
            protected.append(Path(os.environ[key]).resolve())
    for path in protected:
        if root.is_relative_to(path) or path.is_relative_to(root):
            raise SystemExit("Server storage overlaps Desktop or protected files")
    if root.exists() and not root.is_dir():
        raise SystemExit("Invalid Server directory")
    for child in ("storage", "jobs", "native", "temp"):
        path = root / child
        if path.resolve() != path or (path.exists() and not path.is_dir()):
            raise SystemExit(f"Invalid server directory: {child}")
    os.environ.update(
        NRV_PROFILE="server",
        NRV_SERVER_ROOT=str(root),
        NRV_STORAGE_ROOT=str(root / "storage"),
        NRV_JOBS_ROOT=str(root / "jobs"),
        NRV_ORIGINAL_WORK_ROOT=str(root / "native"),
        NRV_OPTICMOD_HOME=str(project),
        NRV_CALCULATOR_IMPORT="off",
        NRV_OPEN_BROWSER="0",
    )
    for key in ("NRV_JOB_OWNER", "NRV_ORIGINAL_CANCEL_FILE", "NRV_MODULES_ROOT"):
        os.environ.pop(key, None)
    return root


def serve():
    import uvicorn

    root = configure()
    host = os.getenv("NRV_SERVER_HOST", "127.0.0.1")
    port = int(os.getenv("NRV_SERVER_PORT", "18181"))
    if not 1 <= port <= 65535:
        raise SystemExit("Invalid server port")
    with ExitStack() as stack:
        sock = stack.enter_context(socket.socket())
        try:
            sock.bind((host, port))
        except OSError as exc:
            raise SystemExit(f"Cannot bind {host}:{port}: {exc}") from exc
        root.mkdir(parents=True, exist_ok=True)
        guard = stack.enter_context((root / ".server.lock").open("a+b"))
        try:
            if os.name == "nt":
                import msvcrt

                guard.seek(0)
                msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise SystemExit("Server storage is already in use") from exc
        (root / "temp").mkdir(exist_ok=True)
        os.environ.update(TEMP=str(root / "temp"), TMP=str(root / "temp"))
        if os.getenv("NRV_PREPARE_REFERENCES") == "1":
            from scripts.setup_reference_data import prepare_references

            prepare_references()
        from app.main import app

        print(f"NRV Server http://{host}:{port}/   Ctrl+C to stop", flush=True)
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host=host,
                port=port,
                proxy_headers=False,
                access_log=False,
                reload=False,
                timeout_graceful_shutdown=10,
            )
        )
        server.run(sockets=[sock])
        if not server.started:
            raise SystemExit(1)
