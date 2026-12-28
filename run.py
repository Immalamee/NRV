from __future__ import annotations

import json
import os
import re
import socket
import sys
import webbrowser
from http.client import HTTPConnection, HTTPException
from threading import Thread
from time import monotonic, sleep
from urllib.parse import urljoin

import uvicorn

HOST = "127.0.0.1"


def desktop_socket():
    # Передаём занятый сокет напрямую, чтобы не потерять порт
    for port in range(18181, 18191):
        sock = socket.socket()
        try:
            sock.bind((HOST, port))
            return sock
        except OSError as error:
            sock.close()
            if port == 18190:
                raise RuntimeError("No available port in 18181-18190") from error


def check_interface(connection, version):
    def fetch(path):
        connection.request("GET", path)
        response = connection.getresponse()
        data = response.read()
        if response.status != 200 or not data:
            raise RuntimeError(f"{path} returned {response.status} ({len(data)} bytes)")
        if path != "/api/health" and response.getheader("X-NRV-Frontend-Build") != version:
            raise RuntimeError(f"Unexpected build for {path}")
        return data.decode("utf-8")

    health = json.loads(fetch("/api/health"))
    if version != health.get("release_version", health.get("version")):
        raise RuntimeError("Unexpected API version")
    html = fetch("/")
    assets = set(re.findall(r'(?:src|href)="(/static/[^"]+\.(?:js|css)(?:\?[^"]*)?)"', html))
    if not any(path.split("?")[0] == "/static/app.js" for path in assets):
        raise RuntimeError("Missing interface entry point")
    checked = set()
    while assets:
        path = assets.pop()
        content = fetch(path)
        checked.add(path)
        if path.split("?")[0].endswith(".js") and not path.startswith("/static/vendor/"):
            imports = re.findall(r'from\s+"(\.{1,2}/[^"]+\.js)"', content)
            assets.update(urljoin(path, name) for name in imports if urljoin(path, name) not in checked)


def open_interface(port, version):
    url = f"http://{HOST}:{port}/"
    deadline = monotonic() + 60
    while True:
        connection = HTTPConnection(HOST, port, timeout=3)
        try:
            check_interface(connection, version)
            break
        except (OSError, HTTPException) as error:
            if monotonic() >= deadline:
                print(f"[NRV] {url} unavailable: {error}", file=sys.stderr)
                return
            sleep(0.3)
        except (ValueError, RuntimeError) as error:
            print(f"[NRV] {error}", file=sys.stderr)
            return
        finally:
            connection.close()
    print(f"[NRV] Ready at {url}")
    if os.getenv("NRV_OPEN_BROWSER") != "0" and not webbrowser.open(url):
        print(f"[NRV] Open {url} in your browser")


def desktop():
    from app.main import app, FRONTEND_BUILD

    with desktop_socket() as sock:
        port = sock.getsockname()[1]
        print(f"NRV DEV {FRONTEND_BUILD}   http://{HOST}:{port}/   Ctrl+C to stop")
        config = uvicorn.Config(
            app, host=HOST, port=port, proxy_headers=False, timeout_graceful_shutdown=5, access_log=False
        )
        server = uvicorn.Server(config)
        Thread(target=open_interface, args=(port, FRONTEND_BUILD), daemon=True).start()
        try:
            server.run(sockets=[sock])
        except KeyboardInterrupt:
            return
        if not server.started:
            raise SystemExit(1)


if __name__ == "__main__" and "--server" not in sys.argv:
    os.environ["NRV_PROFILE"] = "desktop"

if __name__ == "__main__" and "--server" in sys.argv:
    if sys.argv[1:] != ["--server"]:
        raise SystemExit("--server cannot be combined with other flags")
    from app.server_launch import serve

    serve()
elif __name__ == "__main__" and "--desktop" in sys.argv:
    desktop()
elif __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=os.getenv("NRV_HOST", "127.0.0.1"),
        port=int(os.getenv("NRV_PORT", "18181")),
        proxy_headers=False,
        reload=os.getenv("NRV_RELOAD", "0").strip() == "1",
        timeout_graceful_shutdown=5,
    )
