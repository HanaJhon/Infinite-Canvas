# -*- coding: utf-8 -*-
"""运行行为基线：现有测试 + 隔离行为测试，并输出 JSON 结果与日志。

只读业务代码，不修改仓库数据。每次运行都会创建独立临时目录，测试结束自动清理。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = str(ROOT / "python" / "python.exe")


def run_one(path: Path, timeout: int = 120):
    started = time.time()
    env = dict(os.environ)
    env.pop("NO_PROXY", None)
    env.pop("no_proxy", None)
    try:
        p = subprocess.run(
            [PY, str(path)],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return {
            "name": path.name,
            "exit": p.returncode,
            "seconds": round(time.time() - started, 2),
            "stdout": p.stdout,
            "stderr": p.stderr,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "name": path.name,
            "exit": "TIMEOUT",
            "seconds": round(time.time() - started, 2),
            "stdout": (exc.stdout or ""),
            "stderr": (exc.stderr or ""),
        }


def main():
    out_dir = ROOT / "output" / "baseline"
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    tests = sorted((ROOT / "tests").glob("test_*.py"))
    for path in tests:
        r = run_one(path)
        results.append(r)
        (out_dir / f"run_{path.name}.log").write_text(
            r["stdout"] + "\n--- STDERR ---\n" + r["stderr"], encoding="utf-8"
        )
        print(f"{path.name}: exit={r['exit']} {r['seconds']}s", flush=True)

    baseline = run_one(ROOT / "tests" / "test_behavior_baseline.py")
    results.append(baseline)
    (out_dir / "run_test_behavior_baseline.py.log").write_text(
        baseline["stdout"] + "\n--- STDERR ---\n" + baseline["stderr"],
        encoding="utf-8",
    )

    summary = {
        "total": len(results),
        "passed": sum(1 for r in results if r["exit"] == 0),
        "failed": sum(1 for r in results if r["exit"] != 0),
        "results": [
            {k: v for k, v in r.items() if k not in ("stdout", "stderr")}
            for r in results
        ],
    }
    (out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({k: summary[k] for k in ("total", "passed", "failed")}))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
