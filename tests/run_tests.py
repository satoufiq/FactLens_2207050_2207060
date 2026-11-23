"""
Run the test suites and print one summary.

    py tests/run_tests.py unit          about 2 minutes; loads BanglaVerify if its weights are present
    py tests/run_tests.py integration   the four services together, stand-in models, about 20 seconds
    py tests/run_tests.py system        the real models, one at a time, about 8 minutes
    py tests/run_tests.py               unit and integration

Each service is its own process: they all name their package `src`.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PYTEST = [sys.executable, "-m", "pytest", "-q", "-rs", "--tb=short"]

# The scam folder also holds tests that load the 3 GB ScamNet weights; the
# system suite covers the real model, so the unit suite leaves those out.
SUITES = {
    "unit": [
        ("shared library", "services/shared", [*PYTEST, "tests"]),
        ("identity", "services/identity-service", [*PYTEST, "tests"]),
        ("rumour + BanglaVerify", "services/rumour-service", [*PYTEST, "tests"]),
        ("scam + ScamNet-BN", "services/scam-service", [*PYTEST, "tests/unit", "tests/test_scam_service.py"]),
        ("image + ImageAuth", "services/image-service", [*PYTEST, "tests"]),
        ("frontend", ".", ["npx", "vitest", "run"]),
    ],
    "integration": [("all services together", ".", [*PYTEST, "tests/integration"])],
    "system": [
        ("real BanglaVerify", ".", [*PYTEST, "tests/system/test_system_rumour.py"]),
        ("real ScamNet-BN", ".", [*PYTEST, "tests/system/test_system_scam.py"]),
        ("real ImageAuth", ".", [*PYTEST, "tests/system/test_system_image.py"]),
        ("website in a browser", ".", [*PYTEST, "tests/system/test_system_browser.py"]),
    ],
}


def main() -> int:
    chosen = sys.argv[1:] or ["unit", "integration"]
    if any(c not in SUITES for c in chosen):
        print(__doc__)
        return 2

    rows, failed = [], False
    for suite in chosen:
        for name, folder, command in SUITES[suite]:
            print(f"-- {suite}: {name}", flush=True)
            command = [shutil.which(command[0]) or command[0], *command[1:]]
            run = subprocess.run(command, cwd=REPO / folder, capture_output=True, text=True, encoding="utf-8", errors="replace")
            output = re.sub(r"\x1b\[[0-9;]*m", "", run.stdout + run.stderr)
            counts = {k: sum(map(int, re.findall(rf"(\d+) {k}", output.split("Test Files")[-1].split("Tests")[-1] if "Test Files" in output else output.strip().splitlines()[-1]))) for k in ("passed", "failed", "skipped", "error")}
            ok = run.returncode == 0
            failed |= not ok
            rows.append((suite, name, "ok" if ok else "FAILED", counts["passed"], counts["failed"] + counts["error"], counts["skipped"]))
            for line in output.splitlines():
                if line.startswith("SKIPPED"):
                    print("   ", line)
            if not ok:
                print(output[-4000:])

    print(f"\n{'suite':12} {'component':26} {'result':8} passed failed skipped")
    for r in rows:
        print(f"{r[0]:12} {r[1]:26} {r[2]:8} {r[3]:6} {r[4]:6} {r[5]:7}")
    print(f"{'total':48} {sum(r[3] for r in rows):6} {sum(r[4] for r in rows):6} {sum(r[5] for r in rows):7}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
