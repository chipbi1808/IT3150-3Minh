"""The demo launcher must work from one checkout with no sibling worktrees."""

import os
from pathlib import Path
import shutil
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def interpreter(path):
    path.parent.mkdir(parents=True)
    path.write_text('#!/bin/sh\nprintf "%s\\n" "$PWD" "$@" > "$LAUNCH_REPORT"\n')
    path.chmod(0o755)
    return path


def checkout(tmp_path):
    root = tmp_path / "renamed demo checkout"
    scripts = root / "scripts"
    scripts.mkdir(parents=True)
    launcher = scripts / "run_web_demo.sh"
    shutil.copy2(ROOT / "scripts/run_web_demo.sh", launcher)
    report = tmp_path / "launch.txt"
    env = {
        key: value for key, value in os.environ.items()
        if key not in {"WEB_PYTHON", "WEB_FRONTEND_DIST", "WEB_ENV_FILE"}
    }
    env["LAUNCH_REPORT"] = str(report)
    return root, launcher, report, env


def test_launcher_uses_only_the_current_checkout_by_default(tmp_path):
    root, launcher, report, env = checkout(tmp_path)
    interpreter(root / ".venv/bin/python")
    frontend = root / "frontend/dist"
    frontend.mkdir(parents=True)
    (frontend / "index.html").write_text("<h1>Demo</h1>")

    result = subprocess.run(["bash", str(launcher)], cwd=tmp_path, env=env, capture_output=True, text=True)

    assert result.returncode == 0, result.stderr
    assert report.read_text().splitlines() == [
        str(root), "-m", "src.web_api", "--env-file", str(root / ".env"),
        "--frontend-dist", str(frontend), "--data-dir", str(root / "runtime-web"),
    ]


def test_launcher_keeps_explicit_environment_overrides(tmp_path):
    root, launcher, report, env = checkout(tmp_path)
    python = interpreter(tmp_path / "custom python/bin/python")
    frontend = tmp_path / "custom frontend"
    frontend.mkdir()
    (frontend / "index.html").write_text("<h1>Custom build</h1>")
    config = tmp_path / "custom.env"
    env.update(WEB_PYTHON=str(python), WEB_FRONTEND_DIST=str(frontend), WEB_ENV_FILE=str(config))

    result = subprocess.run(["bash", str(launcher)], cwd=tmp_path, env=env, capture_output=True, text=True)

    assert result.returncode == 0, result.stderr
    assert report.read_text().splitlines() == [
        str(root), "-m", "src.web_api", "--env-file", str(config),
        "--frontend-dist", str(frontend), "--data-dir", str(root / "runtime-web"),
    ]
