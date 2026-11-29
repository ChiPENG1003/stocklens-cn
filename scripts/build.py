"""Build static assets and generate the default screen with the Python engine."""

import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stocklens.workbench import Workbench

BROWSER_MODULES = ["__init__.py", "intent.py", "intent_model.py", "engine.py", "workbench.py"]


def write_bootstrap(target):
    snapshot = json.loads((ROOT / "data" / "snapshot.json").read_text(encoding="utf-8"))
    result = Workbench(snapshot).dispatch("initialize")
    data = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    target.write_text(data + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bootstrap-only", action="store_true", help="Refresh data/bootstrap.json for GitHub Pages.")
    args = parser.parse_args()
    if args.bootstrap_only:
        write_bootstrap(ROOT / "data" / "bootstrap.json")
        return
    output = ROOT / "dist"
    if output.is_dir():
        shutil.rmtree(output)
    (output / "data").mkdir(parents=True)
    (output / "src").mkdir()
    (output / "stocklens").mkdir()
    for name in ("index.html", ".nojekyll"):
        shutil.copyfile(ROOT / name, output / name)
    for name in ("app.js", "runtime.js", "python-worker.js", "styles.css"):
        shutil.copyfile(ROOT / "src" / name, output / "src" / name)
    shutil.copyfile(ROOT / "data" / "snapshot.json", output / "data" / "snapshot.json")
    for name in BROWSER_MODULES:
        shutil.copyfile(ROOT / "stocklens" / name, output / "stocklens" / name)
    write_bootstrap(output / "data" / "bootstrap.json")
    print("Static output ready in dist/")


if __name__ == "__main__":
    main()
