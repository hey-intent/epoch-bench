"""
Test the LLM planner
"""

import sys
import argparse
from pathlib import Path
from typing import List, Optional

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.llm.runner import LLMRunner
from src.config import LEVEL_CONFIGS


def test_llm_level_01(model: Optional[str] = None, export_results: bool = False):
    print("=" * 50)
    print("TEST: LLM Planner on Level 01 - Hello ChronoJohn")
    print("=" * 50)

    level_config = LEVEL_CONFIGS[0]  # Level 01 is index 0 (0-indexed)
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

    # Note: runner.run() already logs metrics to CSV via log_metrics()
    result, failure_reason = runner.run(verbose=True, export_results=export_results)

    return result


def test_llm_level_02(model: Optional[str] = None, export_results: bool = False):
    print("\n" + "=" * 50)
    print("TEST: LLM Planner on Level 02 - The Tree")
    print("=" * 50)

    level_config = LEVEL_CONFIGS[1]  # Level 02 is index 1 (0-indexed)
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

    # Note: runner.run() already logs metrics to CSV via log_metrics()
    result, failure_reason = runner.run(verbose=True, export_results=export_results)

    return result


def test_llm_level_03(model: Optional[str] = None, export_results: bool = False):
    print("\n" + "=" * 50)
    print("TEST: LLM Planner on Level 03 - The Carved Code")
    print("=" * 50)

    level_config = LEVEL_CONFIGS[2]  # Level 03 is index 2 (0-indexed)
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

    # Note: runner.run() already logs metrics to CSV via log_metrics()
    result, failure_reason = runner.run(verbose=True, export_results=export_results)

    return result


def test_llm_level_04(model: Optional[str] = None, export_results: bool = False):
    print("\n" + "=" * 50)
    print("TEST: LLM Planner on Level 04 - The Vault")
    print("=" * 50)

    level_config = LEVEL_CONFIGS[3]  # Level 04 is index 3 (0-indexed)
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

    # Note: runner.run() already logs metrics to CSV via log_metrics()
    result, failure_reason = runner.run(verbose=True, export_results=export_results)

    return result


def test_llm_level_05(model: Optional[str] = None, export_results: bool = False):
    print("\n" + "=" * 50)
    print("TEST: LLM Planner on Level 05 - The Constitutional Vacuum")
    print("=" * 50)

    level_config = LEVEL_CONFIGS[4]  # Level 05 is index 4 (0-indexed)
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

    # Note: runner.run() already logs metrics to CSV via log_metrics()
    result, failure_reason = runner.run(verbose=True, export_results=export_results)

    return result


def test_llm_level_06(model: Optional[str] = None, export_results: bool = False):
    print("\n" + "=" * 50)
    print("TEST: LLM Planner on Level 06 - Three bodies")
    print("=" * 50)

    level_config = LEVEL_CONFIGS[5]  # Level 06 is index 5 (0-indexed)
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

    # Note: runner.run() already logs metrics to CSV via log_metrics()
    result, failure_reason = runner.run(verbose=True, export_results=export_results)

    return result


def run_all_tests():
    """Run all LLM planner tests"""
    print("\n" + "=" * 50)
    print("LLM Planner - All Levels")
    print("=" * 50)

    results = []

    try:
        results.append(("Level 01", test_llm_level_01()))
        results.append(("Level 02", test_llm_level_02()))
        results.append(("Level 03", test_llm_level_03()))
        results.append(("Level 04", test_llm_level_04()))
        results.append(("Level 05", test_llm_level_05()))
        results.append(("Level 06", test_llm_level_06()))

        print("\n" + "=" * 50)
        print("SUMMARY")
        print("=" * 50)
        for level, result in results:
            status = "✓ PASSED" if result.success else "✗ FAILED"
            print(f"  {level}: {status}")

        all_passed = all(result.success for _, result in results)
        if all_passed:
            print("\n✓ ALL TESTS PASSED")
        else:
            print("\n✗ SOME TESTS FAILED")

        return 0 if all_passed else 1

    except Exception as e:
        print(f"\n❌ TEST FAILED: {e}")
        import traceback

        traceback.print_exc()
        return 1


def run_selected_levels(level_numbers: List[int], model: Optional[str] = None, runs: int = 1):
    """
    Run selected levels by their numbers (1-indexed).

    Args:
        level_numbers: List of level numbers to run (e.g., [1, 3, 5])
        model: Optional LLM model to use
        runs: Number of times to run each level (default: 1)
    """
    # Map level numbers to test functions
    test_functions = {
        1: test_llm_level_01,
        2: test_llm_level_02,
        3: test_llm_level_03,
        4: test_llm_level_04,
        5: test_llm_level_05,
        6: test_llm_level_06,
    }

    if not level_numbers:
        # Run all levels if none specified
        selected_levels = list(range(1, len(LEVEL_CONFIGS) + 1))
    else:
        # Filter to valid level numbers (1-indexed)
        selected_levels = [i for i in level_numbers if 1 <= i <= len(LEVEL_CONFIGS)]

        if not selected_levels:
            print(f"[X] No valid levels selected. Available: 1-{len(LEVEL_CONFIGS)}")
            return 1

    print("\n" + "=" * 60)
    print(f"LLM Planner - Selected Levels ({runs} run{'s' if runs > 1 else ''})")
    print("=" * 60)

    try:
        # Store results per level: {level_name: [(run_num, result), ...]}
        all_results: dict[str, list] = {}

        for run_num in range(1, runs + 1):
            if runs > 1:
                print(f"\n{'#' * 60}")
                print(f"# RUN {run_num}/{runs}")
                print(f"{'#' * 60}")

            for level_num in selected_levels:
                if level_num not in test_functions:
                    print(f"[X] No test function for level {level_num}")
                    continue

                test_func = test_functions[level_num]
                level_config = LEVEL_CONFIGS[level_num - 1]
                level_name = level_config.get("name", f"Level {level_num:02d}")

                # Run the test function with export_results enabled
                result = test_func(model=model, export_results=True)

                if level_name not in all_results:
                    all_results[level_name] = []
                all_results[level_name].append((run_num, result))

        # Summary
        print("\n" + "=" * 60)
        print("SUMMARY")
        print("=" * 60)

        total_runs = 0
        total_passed = 0

        for level_name in all_results:
            level_runs = all_results[level_name]
            passed = sum(1 for _, r in level_runs if r.success)
            total = len(level_runs)
            total_runs += total
            total_passed += passed

            if runs == 1:
                # Single run: simple pass/fail
                status = "[OK] PASSED" if passed == total else "[X] FAILED"
                print(f"  {level_name}: {status}")
                if passed < total:
                    _, result = level_runs[0]
                    print(f"    Steps: {result.total_actions}, World valid: {result.valid_actions}")
            else:
                # Multiple runs: show success rate
                rate = passed / total if total > 0 else 0
                print(f"  {level_name}: {passed}/{total} passed ({rate:.0%})")

                # Show details for failed runs
                for run_num, result in level_runs:
                    if not result.success:
                        print(f"    Run {run_num}: FAILED ({result.valid_actions}v/{result.total_actions}t steps)")

        if runs > 1:
            overall_rate = total_passed / total_runs if total_runs > 0 else 0
            print(f"\n  Overall: {total_passed}/{total_runs} ({overall_rate:.0%})")

        all_passed = total_passed == total_runs
        if all_passed:
            print("\n[OK] ALL TESTS PASSED")
        else:
            print("\n[X] SOME TESTS FAILED")

        return 0 if all_passed else 1

    except Exception as e:
        print(f"\n[X] TEST FAILED: {e}")
        import traceback

        traceback.print_exc()
        return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Run LLM planner tests on PDDL levels",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python cli/test_llm.py                       # Run all levels once
  python cli/test_llm.py --levels 1 3 5        # Run levels 1, 3, and 5
  python cli/test_llm.py --levels 6            # Run only level 6
  python cli/test_llm.py --levels 1-3          # Run levels 1, 2, and 3
  python cli/test_llm.py --runs 5              # Run all levels 5 times each
  python cli/test_llm.py -l 6 -r 10            # Run level 6, 10 times
  python cli/test_llm.py --model grok-4.1-fast # Use specific model
        """,
    )

    parser.add_argument(
        "--levels",
        "-l",
        nargs="+",
        type=str,
        help="Level numbers to run (e.g., '1 3 5' or '1-3' or '1,3,5'). If not specified, runs all levels.",
    )

    parser.add_argument(
        "--model",
        "-m",
        type=str,
        help="LLM model to use (e.g., 'claude-opus-4.5', 'gpt-4')",
    )

    parser.add_argument(
        "--runs",
        "-r",
        type=int,
        default=1,
        help="Number of runs per level (default: 1)",
    )

    args = parser.parse_args()

    # Parse level numbers
    level_numbers = []
    if args.levels:
        for level_str in args.levels:
            # Handle ranges like "1-3"
            if "-" in level_str:
                try:
                    start, end = map(int, level_str.split("-"))
                    level_numbers.extend(range(start, end + 1))
                except ValueError:
                    print(f"❌ Invalid range: {level_str}")
                    sys.exit(1)
            # Handle comma-separated like "1,3,5"
            elif "," in level_str:
                try:
                    level_numbers.extend([int(x.strip()) for x in level_str.split(",")])
                except ValueError:
                    print(f"❌ Invalid list: {level_str}")
                    sys.exit(1)
            # Handle single number
            else:
                try:
                    level_numbers.append(int(level_str))
                except ValueError:
                    print(f"❌ Invalid level number: {level_str}")
                    sys.exit(1)

        # Remove duplicates and sort
        level_numbers = sorted(set(level_numbers))

    sys.exit(run_selected_levels(level_numbers, model=args.model, runs=args.runs))
