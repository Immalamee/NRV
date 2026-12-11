"""Браузерные сценарии записывают наборы и задания в отдельное хранилище"""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ["hub_home_ui", "hub_chat_ui", "chart_compact", "nuclide_panel_ui", "optical_diagnostics_ui"]


def run(name):
    test = ROOT / "tests" / f"{name}.cjs"
    if not name.isidentifier() or not test.is_file():
        raise SystemExit(f"Unknown test: {name}")
    with tempfile.TemporaryDirectory(prefix="nrv-ui-") as work:
        os.environ.update(
            NRV_STORAGE_ROOT=work,
            NRV_JOBS_ROOT=str(Path(work) / "jobs"),
            NRV_ORIGINAL_WORK_ROOT=str(Path(work) / "original_nrv"),
            NRV_OPTICMOD_HOME=str(ROOT),
        )
        subprocess.run([sys.executable, "-m", "scripts.setup_reference_data"], check=True, cwd=ROOT)
        config = uvicorn.Config(
            "app.main:app", host="127.0.0.1", port=0, proxy_headers=False, log_level="warning"
        )
        server = uvicorn.Server(config)
        with config.bind_socket() as sock:
            address = f"http://127.0.0.1:{sock.getsockname()[1]}"
            thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
            thread.start()
            try:
                deadline = time.monotonic() + 60
                while not server.started:
                    if not thread.is_alive() or time.monotonic() > deadline:
                        raise RuntimeError("Server startup failed")
                    time.sleep(0.1)
                print(name, flush=True)
                subprocess.run(
                    ["node", str(test)],
                    env={**os.environ, "NRV_UI_TEST_URL": address},
                    cwd=ROOT,
                    check=True,
                    timeout=420,
                )
            finally:
                server.should_exit = True
                thread.join(20)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tests", nargs="*", default=DEFAULT)
    args = parser.parse_args()
    # Пути к рабочим данным читаются при импорте app.config
    if len(args.tests) == 1:
        run(args.tests[0])
    else:
        for name in args.tests:
            subprocess.run([sys.executable, "-m", "scripts.run_ui", name], check=True, cwd=ROOT)
