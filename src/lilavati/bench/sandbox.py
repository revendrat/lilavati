"""Run model-written Python in a macOS sandbox (``sandbox-exec``), for the benchmark's interpreter arm.

The script gets the standard library, NumPy and SciPy. It has no network, cannot write files or start
processes, cannot read the user's files (so ``lilavati`` itself is out of reach, as are credentials), runs
with an empty environment (no API keys) and is stopped at a time limit. There is no fallback: without
``sandbox-exec`` the function raises rather than run untrusted code unprotected.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

TIMEOUT_S = 20
MAX_OUTPUT = 4000


# Other installed packages look absent (ModuleNotFoundError), not forbidden: NumPy and SciPy skip an optional
# package that is missing, but fail on one they may not read.
_BOOT = """\
import os, sys
class _OnlyNumpyAndScipy:
    @staticmethod
    def find_spec(name, path=None, target=None):
        if path is None and name not in ("numpy", "scipy") and name in others:
            raise ModuleNotFoundError(f"No module named {{name!r}}", name=name)
others = {{entry.split(".")[0] for entry in os.listdir({site!r})}} - set(sys.stdlib_module_names)
sys.meta_path.insert(0, _OnlyNumpyAndScipy)
sys.path.append({site!r})
exec(compile(sys.stdin.read(), "script.py", "exec"), {{"__name__": "__main__"}})
"""


def _package_dir(name: str) -> Path:
    spec = importlib.util.find_spec(name)
    if spec is None or spec.origin is None:
        raise RuntimeError(f"{name} is not installed")
    return Path(spec.origin).resolve().parent


def _profile(python_home: Path, packages: list[Path]) -> str:
    allowed = " ".join(f'(subpath "{p}")' for p in (python_home, *packages))
    allowed += f' (literal "{packages[0].parent}")'  # listing site-packages, needed to import from it
    private = " ".join(f'(subpath "{p}")' for p in
                       ("/Users", "/Volumes", "/private/tmp", "/private/var/folders", "/private/var/root", "/private/etc"))
    return ("(version 1)(allow default)(deny network*)(deny file-write*)(deny process-fork)(deny mach-lookup)"
            f"(deny file-read-data {private})(allow file-read-data {allowed})")


def run_python(code: str) -> dict[str, Any]:
    """Run ``code``; returns ``stdout``, ``stderr`` (last lines) and ``exit_code`` (None on timeout)."""
    sandbox = shutil.which("sandbox-exec")
    if sandbox is None:
        raise RuntimeError("run_python needs macOS sandbox-exec; refusing to run model code without a sandbox")
    home = Path(sys.base_prefix).resolve()
    packages = [_package_dir("numpy"), _package_dir("scipy")]
    python = home / "bin" / f"python{sys.version_info.major}.{sys.version_info.minor}"
    boot = _BOOT.format(site=str(packages[0].parent))
    try:
        p = subprocess.run([sandbox, "-p", _profile(home, packages), str(python), "-I", "-S", "-B", "-c", boot],
                           input=code, capture_output=True, text=True, timeout=TIMEOUT_S, cwd="/",
                           env={"OPENBLAS_NUM_THREADS": "1", "PYTHONIOENCODING": "utf-8"}, check=False)
    except subprocess.TimeoutExpired:
        return {"stdout": "", "stderr": f"stopped after {TIMEOUT_S} seconds", "exit_code": None}
    return {"stdout": p.stdout[:MAX_OUTPUT], "stderr": p.stderr[-1500:], "exit_code": p.returncode}
