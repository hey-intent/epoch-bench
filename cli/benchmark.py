"""
Benchmark: run multiple LLM models across levels and runs.

Usage:
  python cli/benchmark.py                          # All models, all levels, 1 run
  python cli/benchmark.py -l 1 3 5                 # All models, levels 1/3/5
  python cli/benchmark.py -l 6 -r 10               # All models, level 6, 10 runs
  python cli/benchmark.py --models openai/gpt-5.2  # Single model override
"""

import sys
import time
import argparse
from pathlib import Path
from typing import Optional
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.llm.runner import LLMRunner
from src.config import LEVEL_CONFIGS

# ============================================
# Default model list
# ============================================

DEFAULT_MODELS = [
    "mistralai/mistral-large-2512",
    "openai/gpt-5.2",
    "meta-llama/llama-4-scout",
    "google/gemini-3-flash-preview",
    "google/gemini-2.5-pro",
    "moonshotai/kimi-k2.5",
     "anthropic/claude-opus-4.6",
     "anthropic/claude-haiku-4.5",
     "qwen/qwen3.5-plus-02-15",
    "qwen/qwen3-coder-next",
    "mistralai/devstral-2512",
    "deepseek/deepseek-v3.2"
]


def run_single(model: str, level_num: int, run_num: int, total_info: str) -> dict:
    """
    Run a single model/level/run combination.

    Returns a dict with result summary.
    """
    level_config = LEVEL_CONFIGS[level_num - 1]
    level_name = level_config.get("name", f"Level {level_num:02d}")

    print(f"\n{'=' * 70}")
    print(f"  {total_info}")
    print(f"  Model: {model}")
    print(f"  {level_name} | Run {run_num}")
    print(f"{'=' * 70}")

    try:
        runner = LLMRunner(
            domain_path=level_config["domain_path"],
            problem_path=level_config["problem_path"],
            max_steps=level_config["max_steps"],
            max_retries=level_config["max_retries"],
            model=model,
            max_invalid_streak=level_config["max_invalid_streak"],
            loop_threshold=level_config["loop_threshold"],
            stagnation_window=level_config["stagnation_window"],
        )

        result, failure_reason = runner.run(verbose=True, export_results=True)

        return {
            "model": model,
            "level": level_name,
            "level_num": level_num,
            "run": run_num,
            "success": result.success,
            "stop_reason": result.stop_reason.name if result.stop_reason else "N/A",
            "steps_total": result.total_actions,
            "steps_valid": result.valid_actions,
            "tokens_in": result.tokens_in,
            "tokens_out": result.tokens_out,
            "time": result.total_time,
            "error": None,
        }

    except Exception as e:
        print(f"  [ERROR] {model} / {level_name} / run {run_num}: {e}")
        return {
            "model": model,
            "level": level_name,
            "level_num": level_num,
            "run": run_num,
            "success": False,
            "stop_reason": "ERROR",
            "steps_total": 0,
            "steps_valid": 0,
            "tokens_in": 0,
            "tokens_out": 0,
            "time": 0.0,
            "error": str(e),
        }


def print_summary(results: list[dict], models: list[str], levels: list[int], runs: int):
    """Print a summary table of all benchmark results."""
    print(f"\n{'#' * 70}")
    print("  BENCHMARK SUMMARY")
    print(f"  {len(models)} models x {len(levels)} levels x {runs} runs = {len(results)} total runs")
    print(f"{'#' * 70}\n")

    # Group by model
    for model in models:
        model_results = [r for r in results if r["model"] == model]
        if not model_results:
            continue

        total = len(model_results)
        passed = sum(1 for r in model_results if r["success"])
        errors = sum(1 for r in model_results if r["error"])
        total_time = sum(r["time"] for r in model_results)
        total_tokens = sum(r["tokens_in"] + r["tokens_out"] for r in model_results)

        print(f"  {model}")
        print(f"  {'─' * 60}")

        # Per-level breakdown
        for level_num in levels:
            level_results = [r for r in model_results if r["level_num"] == level_num]
            if not level_results:
                continue

            lv_passed = sum(1 for r in level_results if r["success"])
            lv_total = len(level_results)
            level_name = level_results[0]["level"]

            if runs == 1:
                r = level_results[0]
                if r["error"]:
                    status = "ERROR"
                elif r["success"]:
                    status = "PASS"
                else:
                    status = f"FAIL ({r['stop_reason']})"
                print(f"    {level_name}: {status}  [{r['steps_valid']}v/{r['steps_total']}t steps, {r['time']:.1f}s]")
            else:
                rate = lv_passed / lv_total if lv_total > 0 else 0
                print(f"    {level_name}: {lv_passed}/{lv_total} ({rate:.0%})")

        # Model total
        rate = passed / total if total > 0 else 0
        print(f"  {'─' * 60}")
        print(f"    Total: {passed}/{total} ({rate:.0%})  |  {total_time:.1f}s  |  {total_tokens:,} tokens")
        if errors > 0:
            print(f"    API/Runtime errors: {errors}")
        print()


def parse_levels(level_args: Optional[list[str]]) -> list[int]:
    """Parse level arguments (same logic as test_llm.py)."""
    if not level_args:
        return list(range(1, len(LEVEL_CONFIGS) + 1))

    level_numbers = []
    for level_str in level_args:
        if "-" in level_str:
            try:
                start, end = map(int, level_str.split("-"))
                level_numbers.extend(range(start, end + 1))
            except ValueError:
                print(f"[X] Invalid range: {level_str}")
                sys.exit(1)
        elif "," in level_str:
            try:
                level_numbers.extend([int(x.strip()) for x in level_str.split(",")])
            except ValueError:
                print(f"[X] Invalid list: {level_str}")
                sys.exit(1)
        else:
            try:
                level_numbers.append(int(level_str))
            except ValueError:
                print(f"[X] Invalid level number: {level_str}")
                sys.exit(1)

    level_numbers = sorted(set(level_numbers))
    valid = [n for n in level_numbers if 1 <= n <= len(LEVEL_CONFIGS)]
    if not valid:
        print(f"[X] No valid levels. Available: 1-{len(LEVEL_CONFIGS)}")
        sys.exit(1)
    return valid


def main():
    parser = argparse.ArgumentParser(
        description="Benchmark multiple LLM models on PDDL planning levels",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python cli/benchmark.py                                # All models, all levels, 1 run
  python cli/benchmark.py -l 1 3 5                       # All models, levels 1/3/5
  python cli/benchmark.py -l 6 -r 10                     # All models, level 6, 10 runs
  python cli/benchmark.py --models openai/gpt-5.2        # Single model only
  python cli/benchmark.py --models openai/gpt-5.2 google/gemini-2.5-pro -l 1-3 -r 5
        """,
    )

    parser.add_argument(
        "--levels", "-l",
        nargs="+",
        type=str,
        help="Level numbers (e.g., '1 3 5' or '1-3'). Default: all levels.",
    )

    parser.add_argument(
        "--runs", "-r",
        type=int,
        default=1,
        help="Number of runs per model/level (default: 1)",
    )

    parser.add_argument(
        "--models", "-m",
        nargs="+",
        type=str,
        help="Override model list (space-separated). Default: built-in list of 8 models.",
    )

    args = parser.parse_args()

    models = args.models if args.models else DEFAULT_MODELS
    levels = parse_levels(args.levels)
    runs = args.runs

    total_combinations = len(models) * len(levels) * runs

    print(f"\n{'#' * 70}")
    print("  EPOCH-Bench BENCHMARK")
    print(f"{'#' * 70}")
    print(f"  Models: {len(models)}")
    for m in models:
        print(f"    - {m}")
    print(f"  Levels: {levels}")
    print(f"  Runs per combo: {runs}")
    print(f"  Total runs: {total_combinations}")
    print(f"  Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'#' * 70}\n")

    bench_start = time.time()
    all_results = []
    current = 0

    for model in models:
        for level_num in levels:
            for run_num in range(1, runs + 1):
                current += 1
                total_info = f"[{current}/{total_combinations}]"

                result = run_single(model, level_num, run_num, total_info)
                all_results.append(result)

    bench_time = time.time() - bench_start

    # Summary
    print_summary(all_results, models, levels, runs)

    print(f"  Total benchmark time: {bench_time:.1f}s ({bench_time / 60:.1f}min)")
    print("  Results appended to: results/summary/_results.csv")
    print()

    # Return non-zero if any API errors occurred
    errors = sum(1 for r in all_results if r["error"])
    return 1 if errors > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
