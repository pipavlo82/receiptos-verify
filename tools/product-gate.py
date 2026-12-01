"""Run in a disposable checkout. Evidence goes to a new directory outside it."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys


def main():
    root = Path(__file__).resolve().parents[1]
    output = Path(sys.argv[1]).resolve()
    if output.is_relative_to(root):
        raise ValueError("Choose an evidence directory outside the checkout")
    output.mkdir(parents=True, exist_ok=False)
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
    records = []

    def run(name, args):
        print(f"Running {name}", flush=True)
        result = subprocess.run(args, cwd=root, env=env, capture_output=True)
        (output / (name + ".stdout")).write_bytes(result.stdout)
        (output / (name + ".stderr")).write_bytes(result.stderr)
        records.append({"check": name, "command": args, "exitCode": result.returncode})
        if result.returncode:
            # TAP failures are stored in full in the artifact.
            print((result.stderr or result.stdout)[-2400:].decode(errors="replace"), flush=True)
            raise RuntimeError(f"{name} exited {result.returncode}")
        return result.stdout

    try:
        head = run("commit", ["git", "rev-parse", "HEAD"]).decode().strip()
        if head != sys.argv[2]:
            raise ValueError(f"Expected {sys.argv[2]}, checked out {head}")
        for name in ("node", "python", "bun"):
            run(name, [name, "--version"])
        (output / "runner.txt").write_text(platform.platform() + "\n", encoding="utf-8")
        run("sources", ["node", "tools/check-sources.mjs"])
        run("provenance", ["node", "tools/check-provenance-v2.mjs"])
        (root / "reports/tmp").mkdir(parents=True, exist_ok=True)
        tests = sorted(path.relative_to(root).as_posix() for path in (root / "tests").glob("*.test.mjs"))
        if not tests:
            raise ValueError("No test files")
        tap = run("tests", ["node", "--test", "--test-reporter=tap", "--test-concurrency=1", *tests])
        counts = {key: int(n) for key, n in re.findall(rb"^# (tests|pass|fail|cancelled|skipped|todo) (\d+)\r?$", tap, re.M)}
        if counts.get(b"pass", 0) < 1 or counts != {b"tests": counts[b"pass"], b"pass": counts[b"pass"], b"fail": 0, b"cancelled": 0, b"skipped": 0, b"todo": 0}:
            raise ValueError(f"Incomplete TAP run: {counts}")
        for name, script, minimum in [
            ("vectors-v1", "run-vectors.mjs", 30), ("vectors-v2", "run-vectors-v2.mjs", 68),
            ("mutations-v1", "run-mutations.mjs", 14), ("mutations-v2", "run-mutations-v2.mjs", 14),
        ]:
            summary = json.loads(run(name, ["node", "tools/" + script]).splitlines()[-1])
            if name.startswith("vectors"):
                if summary["count"] < minimum or summary["passed"] != summary["count"] or summary["failed"] != 0:
                    raise ValueError(f"Incomplete corpus: {summary}")
            else:
                counts = summary.get("counts", summary)
                if counts["KILLED"] < minimum or sum(counts.values()) != counts["KILLED"]:
                    raise ValueError(f"Incomplete mutation campaign: {counts}")
        run("determinism", ["node", "tools/determinism-v2.mjs"])
    finally:
        (output / "commands.json").write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8", newline="\n")
        lines = [hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name for p in sorted(output.iterdir())]
        (output / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")


if __name__ == "__main__":
    main()
