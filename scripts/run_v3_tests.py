#!/usr/bin/env python3
"""按文件隔离运行 CloudSubscribeX 的 v3 测试。

为什么要一文件一进程：这批用例来自 v2 时代，普遍用 ``sys.modules`` 打桩
MoviePilot（``app.*``）。同一进程里跑全量时，前一个用例留下的桩会让后一个
用例"碰巧"通过；顺序一变就红。按文件隔离后结果稳定、可复现。

``tests/v3_quarantine.txt`` 列出尚未迁移到 v3 结构的用例（每行一个文件，
``#`` 后是原因）。移植完成后删掉对应行即可回到 CI。

用法：
    python3 scripts/run_v3_tests.py            # 跑全部未隔离文件
    python3 scripts/run_v3_tests.py -k transfer  # 只跑文件名匹配的
    python3 scripts/run_v3_tests.py -v          # 打印每个文件的耗时
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
MANIFEST = TESTS / "v3_quarantine.txt"
BASELINE = TESTS / "v3_baseline.txt"
PER_FILE_TIMEOUT = 120


def load_baseline() -> set[str]:
    if not BASELINE.is_file():
        return set()
    return {
        line.split("#", 1)[0].strip()
        for line in BASELINE.read_text(encoding="utf-8").splitlines()
        if line.split("#", 1)[0].strip()
    }


def load_quarantine() -> set[str]:
    if not MANIFEST.is_file():
        return set()
    names = set()
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        entry = line.split("#", 1)[0].strip()
        if entry:
            names.add(Path(entry).name)
    return names


def main() -> int:
    parser = argparse.ArgumentParser(description="按文件隔离运行 v3 测试")
    parser.add_argument("-k", default="", help="只跑文件名包含该子串的用例")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    quarantine = load_quarantine()
    baseline = load_baseline()
    files = sorted(TESTS.glob("test_*.py"))
    selected = [f for f in files if f.name not in quarantine and args.k in f.name]
    skipped = len(files) - len(selected)

    print(f"待运行 {len(selected)} 个文件，隔离 {len(quarantine)} 个文件")

    failures: list[tuple[str, str]] = []
    started = time.time()
    for index, path in enumerate(selected, 1):
        began = time.time()
        try:
            result = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", str(path),
                 "-p", "no:cacheprovider"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=PER_FILE_TIMEOUT,
            )
            code, output = result.returncode, result.stdout + result.stderr
        except subprocess.TimeoutExpired as error:
            code, output = 124, f"超时（>{PER_FILE_TIMEOUT}s）\n{error}"

        elapsed = time.time() - began
        # 5 = 没有收集到用例，属于空文件，不算失败
        if code not in (0, 5):
            failures.append((path.name, output))
            print(f"[{index}/{len(selected)}] FAIL {path.name} ({elapsed:.1f}s)")
        elif args.verbose:
            print(f"[{index}/{len(selected)}] ok   {path.name} ({elapsed:.1f}s)")

    total = time.time() - started
    baseline_hits = [name for name, _ in failures if name in baseline]
    new_failures = [(name, out) for name, out in failures if name not in baseline]
    print(f"\n完成：{len(selected) - len(failures)} 通过，{len(failures)} 失败，"
          f"基线失败 {len(baseline_hits)}，新增失败 {len(new_failures)}，"
          f"{skipped} 个文件已隔离，用时 {total:.0f}s")

    if new_failures:
        print("\n新增失败详情：")
        for name, output in new_failures:
            print(f"\n===== {name} =====")
            print(output[-4000:])
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
