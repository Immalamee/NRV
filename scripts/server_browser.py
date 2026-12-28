"""Run only isolated DEV processes, including a real restart with both browser contexts alive."""

import os
import hashlib
import json
import requests
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen
from contextlib import ExitStack

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.environ["NRV_SERVER_ROOT"])
assert os.environ.get("NRV_SERVER_TEST") == "1"
env = dict(os.environ, NRV_OPEN_BROWSER="0", NRV_LLM_ENABLED="0", NRV_PROFILE="desktop")
for key in ("NRV_STORAGE_ROOT", "NRV_ORIGINAL_WORK_ROOT", "NRV_JOBS_ROOT"):
    env.pop(key, None)


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def stop(process):
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=15)


def launch(server, number, cpu=False):
    url = f"http://127.0.0.1:{number}"
    command = [sys._base_executable, str(ROOT / "run.py")]
    config = dict(env, NRV_PORT=str(number), NRV_SERVER_PORT=str(number))
    config["PYTHONPATH"] = os.pathsep.join([str(ROOT), str(Path(sys.prefix) / "Lib/site-packages")])
    if server:
        command.append("--server")
        if cpu:
            config.update(NRV_LLM_ENABLED="1", NRV_LLM_CPU="1", OLLAMA_BASE_URL="http://127.0.0.1:11434")
    else:
        config["NRV_STORAGE_ROOT"] = str(OUT / "desktop")
        config["NRV_ORIGINAL_WORK_ROOT"] = str(OUT / "desktop/native")
        subprocess.run(
            [sys.executable, "-m", "scripts.setup_reference_data"], cwd=ROOT, env=config, check=True
        )
    instance = subprocess.Popen(command, env=config, cwd=OUT)
    cleanup.callback(stop, instance)
    for _ in range(150):
        if instance.poll() is not None:
            raise RuntimeError("Startup failed")
        try:
            with urlopen(url + "/api/health", timeout=1) as r:
                if r.status == 200:
                    return instance, url
        except OSError:
            time.sleep(0.15)
    raise TimeoutError("Server startup")


def rejected(message, root, number, *extra):
    result = subprocess.run(
        [sys.executable, str(ROOT / "run.py"), "--server", *extra],
        env=dict(env, NRV_SERVER_ROOT=str(root), NRV_SERVER_PORT=str(number)),
        cwd=OUT,
        timeout=12,
        capture_output=True,
        text=True,
    )
    assert result.returncode and message in result.stderr, result.stderr


def desktop_digest():
    return {
        p.relative_to(OUT): hashlib.sha256(p.read_bytes()).digest()
        for p in (OUT / "desktop").rglob("*")
        if p.is_file()
    }


with ExitStack() as cleanup:
    desktop, local = launch(False, port())
    number = port()
    server, url = launch(True, number)
    case = json.loads((ROOT / "tests/fixtures/server_cases.json").read_text())["manual"]
    old = requests.Session()
    old.get(local + "/", timeout=10).raise_for_status()
    desktop_result = old.post(local + "/api/optical/calculate", json=case["payload"], timeout=45)
    assert desktop_result.json()["backend_id"] == "nrv_original", desktop_result.text[:200]
    digest = desktop_digest()
    rejected("Cannot bind", OUT / "other", number)
    rejected("overlaps", ROOT / "app/storage", port())
    rejected("cannot be combined", OUT, port(), "--desktop")
    visitor = requests.Session()
    visitor.headers["Origin"] = url
    visitor.get(url + "/", timeout=10).raise_for_status()
    assert set(visitor.cookies.keys()).isdisjoint(old.cookies.keys())
    jobs = url + "/api/jobs"

    def submit():
        return visitor.post(jobs, json=case, timeout=10).json()["id"]

    catalog = url + "/api/kb/datasets"
    frame = visitor.post(
        url + "/api/hub/upload",
        files={
            "file": (
                "angles.csv",
                b"theta_deg,dsdo_mb_sr,error_mb_sr\n10,25,1\n20,20,1\n30,15,1\n40,10,1\n50,5,1\n",
            )
        },
        data=dict(projectile="p", target="Ca-40", energy_mev=30, unit="mb/sr"),
        timeout=10,
    ).json()["frame"]
    attachment = visitor.post(catalog, json=dict(frame=frame, source="manual"), timeout=10).json()["record"][
        "id"
    ]
    orphan = OUT / "jobs/JOB-orphan.json"
    orphan.write_text(json.dumps({"id": "JOB-orphan", "status": "queued"}))
    live = submit()
    rejected("already in use", OUT, port())
    for _ in range(150):
        status = visitor.get(jobs + "/" + live, timeout=10).json()["status"]
        if status == "completed":
            break
        time.sleep(0.1)
    assert status == "completed"
    assert desktop_digest() == digest
    print("Desktop isolation, control run, port, paths, flags, live lock passed", flush=True)
    signal = OUT / "restart"
    done = OUT / "restart.ok"
    signal.unlink(missing_ok=True)
    done.unlink(missing_ok=True)
    shots = OUT / "shots"
    shots.mkdir(exist_ok=True)
    browser = subprocess.Popen(
        ["node", "tests/server_ui.cjs"],
        cwd=ROOT,
        env=dict(
            env,
            NRV_UI_TEST_URL=url,
            NRV_DESKTOP_URL=local,
            NRV_UI_SCREENSHOTS=str(shots),
            NRV_RESTART_FILE=str(signal),
        ),
    )
    cleanup.callback(stop, browser)
    deadline = time.monotonic() + 260
    while browser.poll() is None:
        if signal.exists() and not done.exists():
            interrupted = [submit(), submit()]
            assert visitor.get(jobs + "/" + interrupted[1], timeout=10).json()["status"] == "queued"
            visitor.close()
            stop(server)
            server, _ = launch(True, number)
            assert attachment in visitor.get(catalog, timeout=10).text
            stranger = requests.Session()
            stranger.get(url + "/", timeout=10).raise_for_status()
            assert attachment not in stranger.get(catalog, timeout=10).text
            assert stranger.get(jobs + "/" + live, timeout=10).status_code == 404
            assert visitor.get(jobs + "/JOB-orphan", timeout=10).status_code == 404
            assert json.loads(orphan.read_text())["status"] == "queued"
            stranger.close()
            for ident in interrupted:
                assert visitor.get(jobs + "/" + ident, timeout=10).json()["stage"] == "interrupted"
            print("Restart with active and waiting jobs passed", flush=True)
            done.touch()
        if time.monotonic() > deadline:
            raise TimeoutError("Browser timeout")
        time.sleep(0.2)
    if browser.returncode:
        raise SystemExit(browser.returncode)
    if os.getenv("NRV_TEST_CPU") == "1":
        visitor.close()
        stop(server)
        server, _ = launch(True, number, cpu=True)
        info = visitor.get(url + "/api/llm/status", timeout=6).json()
        if info.get("status") != "READY":
            raise SystemExit("BLOCKED S07.09: " + info.get("reason", "model unavailable"))
        subprocess.run(
            ["node", "tests/server_ui.cjs"],
            cwd=ROOT,
            env=dict(env, NRV_CPU_ONLY="1", NRV_UI_TEST_URL=url, NRV_UI_SCREENSHOTS=str(shots)),
            check=True,
            timeout=180,
        )
        models = requests.get("http://127.0.0.1:11434/api/ps", timeout=5).json()["models"]
        actual = visitor.get(url + "/api/llm/status", timeout=5).json()["configured_model"]
        assert any(m["name"] == actual and m["size_vram"] == 0 for m in models)
        print(actual, "CPU verified")
