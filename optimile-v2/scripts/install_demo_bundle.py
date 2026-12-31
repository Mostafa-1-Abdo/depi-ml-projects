"""Install only V2 runtime/demo assets from a checksum-pinned trusted ZIP.

Usage: python scripts/install_demo_bundle.py --source URL-or-local-path --sha256 HASH --root /app
No real customer data, training parquet, MLflow database, or credentials are deployed.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
from urllib.request import urlopen
import zipfile

DATA = "data_v2/raw/egypt_sim_pilot/"
REQUIRED = {
    "data_v2/raw/cairo_basemap.json.gz",
    "data_v2/raw/cairo_osm_road_graph_odbl.npz",
    DATA + "metadata.json", DATA + "road_reference_cases.json",
    "workspace_v2/artifacts/tier1/best_model.joblib",
    "workspace_v2/artifacts/tier2/best_model.joblib",
    "workspace_v2/artifacts/tier3/best_strategy.json",
    *(f"workspace_v2/artifacts/tier{i}/benchmark.json" for i in (1, 2, 3)),
}
EXTRA = {"workspace_v2/reports/speed_plausibility.json"}
MAX_ZIP_BYTES = 50 * 1024 * 1024
MAX_EXTRACT_BYTES = 100 * 1024 * 1024


def install(source, checksum, root):
    if not re.fullmatch(r"[0-9a-fA-F]{64}", checksum):
        raise ValueError("A trusted SHA-256 checksum is required.")
    root = Path(root).resolve()
    with tempfile.TemporaryDirectory() as temp:
        archive = Path(temp) / "bundle.zip"
        digest = hashlib.sha256()
        size = 0
        if source.startswith("https://"):
            stream = urlopen(source, timeout=60)
            if not stream.url.startswith("https://"):
                stream.close()
                raise ValueError("Bundle download must use HTTPS.")
        else:
            stream = open(source, "rb")
        with stream, archive.open("wb") as out:
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_ZIP_BYTES:
                    raise ValueError("Bundle exceeds the public demo size limit.")
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest().lower() != checksum.lower():
            raise ValueError("Bundle checksum mismatch; refusing untrusted model data.")
        with zipfile.ZipFile(archive) as z:
            names = set(z.namelist())
            if not REQUIRED <= names:
                raise ValueError("Runtime asset bundle is incomplete.")
            cases = json.loads(z.read(DATA + "road_reference_cases.json"))
            if not isinstance(cases, list) or not 1 <= len(cases) <= 500:
                raise ValueError("Invalid demo catalog.")
            selected = REQUIRED | (EXTRA & names)
            for case in cases:
                for key in ("manifest", "matrix", "reference_matrix"):
                    rel = PurePosixPath(case[key])
                    if rel.is_absolute() or ".." in rel.parts or len(rel.parts) != 2 or rel.parts[0] not in {"manifests", "matrices", "road_baselines"} or rel.suffix != ".json":
                        raise ValueError("Unexpected demo catalog path.")
                    selected.add(DATA + str(rel))
            if not selected <= names:
                raise ValueError("Demo catalog refers to unavailable files.")
            if sum(z.getinfo(name).file_size for name in selected) > MAX_EXTRACT_BYTES:
                raise ValueError("Extracted runtime assets exceed the public demo limit.")
            for name in sorted(selected):
                dest = root / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                with z.open(name) as inp, dest.open("wb") as out:
                    shutil.copyfileobj(inp, out)
    print(f"Installed {len(selected)} checksum-verified demo assets.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--root", required=True)
    args = parser.parse_args()
    install(args.source, args.sha256, args.root)
