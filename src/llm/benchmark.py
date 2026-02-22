"""
P2 — Benchmark Runner

Run N experiments with consistent parameters for model comparison.
"""

import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from src.core.scoring import RunMetrics, BenchmarkReport, compare_models
from .runner import LLMRunner


@dataclass
class BenchmarkConfig:
    """Configuration for benchmark runs"""

    # Problem
    domain_path: str
    problem_path: str

    # Run parameters (same for all runs)
    max_steps: int = 60
    max_invalid_streak: int = 5
    loop_threshold: int = 3
    stagnation_window: int = 10

    # Benchmark parameters
    n_runs: int = 20
    verbose_runs: bool = False  # Show individual run output
    export_individual: bool = False  # Export each run to markdown


@dataclass
class BenchmarkResult:
    """Result of a benchmark (N runs)"""

    config: BenchmarkConfig
    model: str
    metrics: list[RunMetrics] = field(default_factory=list)
    report: Optional[BenchmarkReport] = None
    start_time: datetime = field(default_factory=datetime.now)
    end_time: Optional[datetime] = None

    def to_json(self, path: str):
        """Export full results to JSON"""
        data = {
            "model": self.model,
            "problem": Path(self.config.problem_path).stem,
            "n_runs": self.config.n_runs,
            "config": {
                "max_steps": self.config.max_steps,
                "max_invalid_streak": self.config.max_invalid_streak,
                "loop_threshold": self.config.loop_threshold,
                "stagnation_window": self.config.stagnation_window,
            },
            "runs": [m.to_dict() for m in self.metrics],
            "summary": self.report.to_markdown() if self.report else None,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)


class BenchmarkRunner:
    """
    Run N experiments with consistent parameters for statistical comparison.

    Usage:
        config = BenchmarkConfig(
            domain_path="pddl/domain.pddl",
            problem_path="pddl/problems/level_05_vacuum.pddl",
            n_runs=20,
        )
        runner = BenchmarkRunner(config, model="gpt-4o")
        result = runner.run()
        print(result.report.to_markdown())
    """

    def __init__(self, config: BenchmarkConfig, model: str):
        self.config = config
        self.model = model

    def run(self, progress_callback=None) -> BenchmarkResult:
        """
        Execute N runs and collect metrics.

        Args:
            progress_callback: Optional function(run_id, n_runs, result) called after each run

        Returns:
            BenchmarkResult with all metrics and report
        """
        result = BenchmarkResult(
            config=self.config,
            model=self.model,
            start_time=datetime.now(),
        )

        print(f"\n{'=' * 60}")
        print(f"Benchmark: {Path(self.config.problem_path).stem}")
        print(f"Model: {self.model}")
        print(f"Runs: {self.config.n_runs}")
        print(f"{'=' * 60}\n")

        for run_id in range(self.config.n_runs):
            run_start = time.time()

            # Create fresh runner for each run
            runner = LLMRunner(
                domain_path=self.config.domain_path,
                problem_path=self.config.problem_path,
                max_steps=self.config.max_steps,
                model=self.model,
                max_invalid_streak=self.config.max_invalid_streak,
                loop_threshold=self.config.loop_threshold,
                stagnation_window=self.config.stagnation_window,
            )

            # Execute run
            run_result, _ = runner.run(
                verbose=self.config.verbose_runs,
                export_results=self.config.export_individual,
            )

            # Create metrics from run
            metrics = RunMetrics.from_run_log(
                run_log=run_result.run_log,
                run_id=run_id,
                tokens_in=run_result.tokens_in,
                tokens_out=run_result.tokens_out,
                solved=run_result.success,
            )
            result.metrics.append(metrics)

            # Progress output
            run_time = time.time() - run_start
            status = (
                "✓"
                if metrics.solved
                else f"✗ ({metrics.milestones_reached}/{metrics.milestones_total} milestones)"
            )
            stop = metrics.stop_reason.name if metrics.stop_reason else "?"
            print(
                f"  [{run_id + 1:2d}/{self.config.n_runs}] {status} | {metrics.world_valid_steps}v/{metrics.total_steps}t | {stop} | {run_time:.1f}s"
            )

            if progress_callback:
                progress_callback(run_id, self.config.n_runs, metrics)

        # Generate report
        result.report = BenchmarkReport.from_metrics(result.metrics)
        result.end_time = datetime.now()

        # Summary output
        print(f"\n{'=' * 60}")
        print(result.report.to_markdown())
        print(f"{'=' * 60}\n")

        return result


def run_model_comparison(
    domain_path: str,
    problem_path: str,
    models: list[str],
    n_runs: int = 20,
    **kwargs,
) -> str:
    """
    Run benchmark for multiple models and generate comparison.

    Args:
        domain_path: Path to domain PDDL
        problem_path: Path to problem PDDL
        models: List of model names to compare
        n_runs: Number of runs per model
        **kwargs: Additional config options

    Returns:
        Markdown comparison table
    """
    config = BenchmarkConfig(
        domain_path=domain_path,
        problem_path=problem_path,
        n_runs=n_runs,
        **kwargs,
    )

    output_dir = Path("results/benchmarks")
    output_dir.mkdir(parents=True, exist_ok=True)
    problem_name = Path(problem_path).stem

    reports = []
    results = []

    for model in models:
        print(f"\n{'#' * 60}")
        print(f"# Running benchmark for: {model}")
        print(f"{'#' * 60}")

        runner = BenchmarkRunner(config, model=model)
        result = runner.run()
        results.append(result)
        reports.append(result.report)

        # Save individual results
        result.to_json(str(output_dir / f"{problem_name}_{model}_{n_runs}runs.json"))

    # Generate comparison
    comparison = compare_models(reports)

    # Save comparison
    comparison_path = output_dir / f"{problem_name}_comparison.md"
    with open(comparison_path, "w", encoding="utf-8") as f:
        f.write(comparison)

    print(f"\n{comparison}")
    print(f"\nResults saved to {output_dir}/")

    return comparison
