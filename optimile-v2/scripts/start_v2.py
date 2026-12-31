"""Start the local V2 product using an isolated Python 3.12 environment.

Run from any directory: python scripts/start_v2.py
No account, API key, model retraining or paid service is needed.
"""

from __future__ import annotations
import argparse
import hashlib
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import urlopen
import venv
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".venv-v2"
REQUIRED = (
    "data_v2/raw/egypt_sim_pilot/metadata.json",
    "data_v2/raw/cairo_osm_road_graph_odbl.npz",
    "workspace_v2/artifacts/tier1/best_model.joblib",
    "workspace_v2/artifacts/tier2/best_model.joblib",
    "workspace_v2/artifacts/tier3/best_strategy.json",
)


def fingerprint(files):
    h = hashlib.sha256()
    for name in files:
        h.update((ROOT / name).read_bytes())
    return h.hexdigest()


def ensure_environment(full=False):
    python = ENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if not python.is_file():
        if sys.version_info[:2] != (3, 12):
            raise RuntimeError(
                "Python 3.12 is required for a fresh V2 environment. On Windows: py -3.12 scripts/start_v2.py"
            )
        print("Creating isolated V2 environment...", flush=True)
        venv.EnvBuilder(with_pip=True).create(ENV)
    version = subprocess.check_output(
        [
            str(python),
            "-c",
            'import sys; print(".".join(map(str,sys.version_info[:2])))',
        ],
        text=True,
    ).strip()
    if version != "3.12":
        raise RuntimeError(
            "Existing .venv-v2 uses Python "
            + version
            + ". Rename that environment and use Python 3.12; nothing was removed."
        )
    filename = "requirements-rl.txt" if full else "requirements.txt"
    reqs = ["requirements.txt"] + (["requirements-training.txt", filename] if full else [])
    stamp = ENV / (".ready-" + ("full" if full else "serving"))
    digest = fingerprint(reqs)
    if not stamp.is_file() or stamp.read_text().strip() != digest:
        print(
            "Checking and installing required packages. First setup may take a few minutes...",
            flush=True,
        )
        subprocess.check_call(
            [str(python), "-m", "pip", "install", "-r", str(ROOT / filename)], cwd=ROOT
        )
        stamp.write_text(digest)
    return python


def run(port=8000, full=False, install_only=False, no_browser=False):
    missing = [p for p in REQUIRED if not (ROOT / p).is_file()]
    if missing and not install_only:
        print("Extract OptiMile_V2_Local_Bundle.zip into the repository root. Missing:")
        for p in missing:
            print("  " + p)
        return 2
    if not (ROOT / "data_v2/raw/cairo_basemap.json.gz").is_file() and not install_only:
        print(
            "Note: the optional labelled offline map is missing. Add cairo_basemap.json.gz to data_v2/raw/ or extract the updated bundle."
        )
    python = ensure_environment(full)
    if install_only:
        return 0
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            print(
                f"Port {port} is already in use. Stop the earlier server or use --port {port + 1}."
            )
            return 2
    proc = subprocess.Popen(
        [
            str(python),
            "-m",
            "uvicorn",
            "src.serving.v2_api:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=ROOT,
    )
    address = f"http://127.0.0.1:{port}"
    try:
        ready = False
        for _ in range(120):
            if proc.poll() is not None:
                return proc.returncode or 1
            try:
                with urlopen(address + "/health", timeout=0.5) as response:
                    if response.status == 200:
                        ready = True
                        break
            except OSError:
                time.sleep(0.25)
        if not ready:
            raise RuntimeError(
                "Local server did not become ready. See the server output above."
            )
        print(f"OptiMile is ready: {address}  (Ctrl+C stops the server)", flush=True)
        if not no_browser:
            webbrowser.open(address)
        return proc.wait() or 0
    except KeyboardInterrupt:
        return 0
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--full",
        action="store_true",
        help="Install optional research/PPO/MLflow packages",
    )
    parser.add_argument("--install-only", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Choose a local unprivileged port (1024–65535).")
    try:
        return run(args.port, args.full, args.install_only, args.no_browser)
    except (RuntimeError, subprocess.CalledProcessError, OSError) as exc:
        print("OptiMile setup: " + str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
