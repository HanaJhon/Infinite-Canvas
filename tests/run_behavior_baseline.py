# -*- coding: utf-8 -*-
"""运行行为基线：现有测试 + 隔离行为测试，并输出 JSON 结果与日志。

只读业务代码，不修改仓库数据。每次运行都会创建独立临时目录，测试结束自动清理。
"""
from __future__ import annotations

import json
import os
import re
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
    behavior_file = ROOT / "tests" / "test_behavior_baseline.py"
    safety_files = sorted((ROOT / "tests").glob("test_safety_*.py"))
    mapping_files = sorted((ROOT / "tests").glob("test_model_mapping*.py"))
    original_results = []
    tests = sorted(
        p for p in (ROOT / "tests").glob("test_*.py")
        if p != behavior_file and p not in safety_files and p not in mapping_files
    )
    for path in tests:
        r = run_one(path)
        original_results.append(r)
        (out_dir / f"run_{path.name}.log").write_text(
            r["stdout"] + "\n--- STDERR ---\n" + r["stderr"], encoding="utf-8"
        )
        print(f"{path.name}: exit={r['exit']} {r['seconds']}s", flush=True)

    baseline = run_one(behavior_file)
    (out_dir / "run_test_behavior_baseline.py.log").write_text(
        baseline["stdout"] + "\n--- STDERR ---\n" + baseline["stderr"],
        encoding="utf-8",
    )

    behavior_total = 0
    m = re.search(r"Ran (\d+) tests?", baseline["stderr"])
    if m:
        behavior_total = int(m.group(1))
    behavior_passed = behavior_total if baseline["exit"] == 0 else 0
    behavior_failed = behavior_total - behavior_passed

    safety = []
    for safety_file in safety_files:
        safety_run = run_one(safety_file)
        (out_dir / f"run_{safety_file.name}.log").write_text(
            safety_run["stdout"] + "\n--- STDERR ---\n" + safety_run["stderr"],
            encoding="utf-8",
        )
        sm = re.search(r"Ran (\d+) tests?", safety_run["stderr"])
        safety_total = int(sm.group(1)) if sm else 0
        safety_passed = safety_total if safety_run["exit"] == 0 else 0
        safety.append({
            "total": safety_total,
            "passed": safety_passed,
            "failed": safety_total - safety_passed,
            "exit": safety_run["exit"],
            "seconds": safety_run["seconds"],
            "file": safety_file.name,
        })

    mapping = []
    for mapping_file in mapping_files:
        mapping_run = run_one(mapping_file)
        (out_dir / f"run_{mapping_file.name}.log").write_text(
            mapping_run["stdout"] + "\n--- STDERR ---\n" + mapping_run["stderr"],
            encoding="utf-8",
        )
        mm = re.search(r"Ran (\d+) tests?", mapping_run["stderr"])
        mapping_total = int(mm.group(1)) if mm else 0
        mapping_passed = mapping_total if mapping_run["exit"] == 0 else 0
        mapping.append({
            "total": mapping_total,
            "passed": mapping_passed,
            "failed": mapping_total - mapping_passed,
            "exit": mapping_run["exit"],
            "seconds": mapping_run["seconds"],
            "file": mapping_file.name,
        })

    original_passed = sum(1 for r in original_results if r["exit"] == 0)
    original_failed = len(original_results) - original_passed
    behavior = {
        "total": behavior_total,
        "passed": behavior_passed,
        "failed": behavior_failed,
        "exit": baseline["exit"],
        "seconds": baseline["seconds"],
        "file": behavior_file.name,
    }
    summary = {
        "original": {
            "total": len(original_results),
            "passed": original_passed,
            "failed": original_failed,
        },
        "behavior": behavior,
        "safety": safety,
        "mapping": mapping,
        "results": [
            {k: v for k, v in r.items() if k not in ("stdout", "stderr")}
            for r in original_results
        ],
    }
    (out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "original": summary["original"],
                "behavior": {
                    k: summary["behavior"][k]
                    for k in ("total", "passed", "failed", "exit")
                },
                "mapping": [
                    {k: m[k] for k in ("total", "passed", "failed", "exit", "file")}
                    for m in mapping
                ],
            }
        )
    )
    safety_failed = sum(s["failed"] for s in safety)
    mapping_failed = sum(m["failed"] for m in mapping)
    return 0 if original_failed == 0 and behavior_failed == 0 and safety_failed == 0 and mapping_failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
