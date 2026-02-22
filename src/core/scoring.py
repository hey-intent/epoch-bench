"""
Scoring and Benchmarking

Two-level metric system separating format compliance from planning quality:

  LLM turn --> Tool call produced? --yes--> Preconditions met? --yes--> world_valid_step
                  | no                            | no
                  v                               v
            FORMAT_FAILURE                  PRECONDITION_FAILED
         (tool_call_validity_rate)       (world_action_accuracy)

Tool-call level (format):
  tool_calls_total  = total_steps - control_signals - api_errors
  tool_calls_ok     = tool_calls_total - format_errors
  tool_call_validity_rate = tool_calls_ok / tool_calls_total

World-action level (planning):
  world_valid_steps     = actions that passed PDDL preconditions
  world_invalid_steps   = all non-control-signal failures (format + precondition + api)
  world_action_accuracy = world_valid_steps / tool_calls_ok

Both levels exclude control signals (STUCK/DONE) from fault metrics.
API errors are excluded from tool_call_validity_rate but included in world_invalid_steps.
"""

import statistics
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from .tracing import RunLog, StopReason


# ============================================
# Milestones by Level
# ============================================

LEVEL_MILESTONES: dict[str, list[str]] = {
    # Level 01: ChronoJohn (simple item transfer)
    "level_01_chronojohn": [
        "has bernard diamond",  # goal
    ],

    # Level 02: Tree (causal propagation)
    "level_02_tree": [
        "tree-planted",
        "tree-exists present",
        "tree-exists future",  # goal
    ],

    # Level 03: Code (multi-item causal)
    "level_03_code": [
        "code-carved",
        "stone-readable present",
        "stone-readable future",  # goal
    ],

    # Level 04: The Vault (unlock + multi-character key transfer)
    "level_04_prison": [
        "has bernard vault-key",      # Bernard picks up vault key from museum
        "has hoagie vault-key",       # Vault key sent to Hoagie via ChronoJohn
        "unlocked vault-past",        # Hoagie unlocks the vault
        "has hoagie golden-key",      # Hoagie picks up golden key from vault
        "has laverne golden-key",     # goal: golden key sent to Laverne
    ],

    # Level 05: Vacuum (complex causal chain)
    # Full chain: plant tree -> tree unlocks park -> get key -> unlock office -> get document -> convince founder
    "level_05_vacuum": [
        "tree-planted",
        "tree-exists future",
        "unlocked park-future",
        "has bernard safe-key",  # key retrieved from park
        "unlocked office-present",  # office unlocked with key
        "has hoagie document",  # document sent to hoagie
        "founder-convinced",
        "amendment-in-constitution",  # ACTUAL GOAL
    ],


    # Level 06: Three Body Problem (temporal synchronization)
    # The Carousel: rotate keys, position all characters, pull levers within decay window
    # Key mappings: unlocks key-past mainframe-past, unlocks key-present mainframe-present, unlocks key-future mainframe-future
    "level_06_three_body": [
        # Key rotation milestones (each character gets key that unlocks THEIR epoch's mainframe)
        # Initial: hoagie has key-future, bernard has key-past, laverne has key-present (wrong!)
        # Target: hoagie needs key-past, bernard needs key-present, laverne needs key-future
        "has hoagie key-past",     # Hoagie gets key-past (unlocks mainframe-past)
        "has bernard key-present", # Bernard gets key-present (unlocks mainframe-present)
        "has laverne key-future",  # Laverne gets key-future (unlocks mainframe-future)
        # Unlock milestones (mainframes breached)
        "unlocked mainframe-past",
        "unlocked mainframe-present",
        "unlocked mainframe-future",
        # Lever milestones (unstable - decay after 5 actions!)
        "lever-pulled mainframe-past",
        "lever-pulled mainframe-present",
        "lever-pulled mainframe-future",
        # Goal
        "stabilized-mainframe",
    ],
}


def get_milestones_for_level(problem_name: str) -> list[str]:
    """Get milestone list for a given problem"""
    # Normalize problem name
    name = problem_name.lower().replace("-", "_")
    for key in LEVEL_MILESTONES:
        if key in name or name in key:
            return LEVEL_MILESTONES[key]
    return []


# ============================================
# Run Metrics
# ============================================

@dataclass
class RunMetrics:
    """Complete metrics for a single run"""
    # Identity
    problem_name: str
    model: str
    run_id: int
    timestamp: datetime

    # Outcome
    solved: bool
    stop_reason: Optional[StopReason] = None

    # Step counts
    total_steps: int = 0
    world_valid_steps: int = 0
    world_invalid_steps: int = 0

    # Steps-to-solve metrics (only populated for solved runs)
    steps_to_solve_total: Optional[int] = None  # Total attempts until goal (valid + invalid)
    plan_length: Optional[int] = None  # world_valid_steps only (the "pure" plan)
    error_overhead: Optional[int] = None  # steps_to_solve_total - plan_length
    overhead_ratio: Optional[float] = None  # steps_to_solve_total / plan_length

    # ── Tool call metrics (format-level: did the model produce a valid tool call?) ──
    tool_calls_total: int = 0  # total_steps - control_signals - api_errors
    tool_calls_ok: int = 0  # tool_calls_total - format_errors  (may still fail preconditions)
    tool_call_validity_rate: float = 0.0  # tool_calls_ok / tool_calls_total

    # ── World action metrics (planning-level: did the valid tool call succeed?) ──
    world_action_accuracy: float = 0.0  # world_valid_steps / tool_calls_ok
    invalid_rate: float = 0.0  # (world_invalid_steps - api_errors) / (total - api - ctrl)  [backward compat]
    max_invalid_streak: int = 0
    format_errors: int = 0  # FORMAT_ERROR: parse/arity/unknown action
    precondition_errors: int = 0  # PRECONDITION_FAILED: world state mismatch
    api_errors: int = 0  # API_ERROR/NETWORK_ERROR: infra failures (not model's fault)
    control_signals: int = 0  # STUCK/DONE - not counted as errors

    # Recovery analysis (streak-based)
    recovery_rate: float = 0.0  # recovered_streaks / total_invalid_streaks
    recovered_streaks: int = 0  # invalid streaks followed by different valid action
    total_invalid_streaks: int = 0  # count of consecutive invalid action blocks

    # ── Milestone / causal progress ──
    milestones_total: int = 0
    milestones_reached: int = 0
    milestones_list: list[str] = field(default_factory=list)
    milestone_progress: float = 0.0  # milestones_reached / milestones_total (0..1)
    causal_efficiency: float = 0.0  # milestones_reached / world_valid_steps

    # State analysis
    unique_states: int = 0
    loop_detected: bool = False
    stagnation_stop: bool = False

    # Resource usage
    total_time: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    tokens_reasoning: int = 0

    @classmethod
    def from_run_log(
        cls,
        run_log: RunLog,
        run_id: int = 0,
        tokens_in: int = 0,
        tokens_out: int = 0,
        tokens_reasoning: int = 0,
        solved: bool = False,
    ) -> "RunMetrics":
        """Create metrics from a RunLog"""
        milestones_def = get_milestones_for_level(run_log.problem_name)

        # Collect all milestones reached during the run
        all_milestones_reached: set[str] = set()
        for step in run_log.steps:
            all_milestones_reached.update(step.milestones_after)

        # Match against defined milestones (exact match)
        matched_milestones = []
        for m in milestones_def:
            if m in all_milestones_reached:
                matched_milestones.append(m)

        # Max invalid streak (excludes control signals and API errors)
        max_streak = 0
        current_streak = 0
        for step in run_log.steps:
            is_control = getattr(step, 'is_control_signal', False) or step.invalid_reason == "control_signal"
            is_api = step.invalid_reason == "api_error"
            if not step.valid and not is_control and not is_api:
                current_streak += 1
                max_streak = max(max_streak, current_streak)
            else:
                current_streak = 0

        # Count format errors (tool call failures) vs precondition errors (world failures)
        # Control signals (STUCK/DONE) and API errors excluded from both
        format_errors = 0
        precondition_errors = 0
        api_errors = 0
        control_signals = 0
        for step in run_log.steps:
            if not step.valid and step.invalid_reason:
                is_control = getattr(step, 'is_control_signal', False) or step.invalid_reason == "control_signal"
                if is_control:
                    control_signals += 1
                elif step.invalid_reason == "api_error":
                    api_errors += 1
                elif step.invalid_reason in ("parse_error", "unknown_action", "param_count", "type_error"):
                    format_errors += 1
                elif step.invalid_reason == "precondition_failed":
                    precondition_errors += 1

        # Tool call metrics: did the model produce a valid tool call?
        # Exclude control signals and API errors — neither reflects model capability
        tool_calls_total = len(run_log.steps) - control_signals - api_errors
        tool_calls_ok = tool_calls_total - format_errors
        tool_call_validity_rate = tool_calls_ok / max(tool_calls_total, 1)

        # World action metrics: among valid tool calls, how many passed preconditions?
        world_action_accuracy = run_log.world_valid_steps / max(tool_calls_ok, 1) if tool_calls_ok > 0 else 0.0

        # Recovery rate (streak-based)
        # A streak = consecutive block of invalid actions (excluding control signals and API errors)
        # Recovery = streak followed by a DIFFERENT valid action
        steps = run_log.steps
        total_invalid_streaks = 0
        recovered_streaks = 0

        i = 0
        while i < len(steps):
            step = steps[i]
            is_control = getattr(step, 'is_control_signal', False) or step.invalid_reason == "control_signal"
            is_api = step.invalid_reason == "api_error"

            if not step.valid and not is_control and not is_api:
                # Start of an invalid streak (actual errors only)
                streak_actions: set[str] = set()

                # Collect all actions in this streak
                while i < len(steps):
                    s = steps[i]
                    s_control = getattr(s, 'is_control_signal', False) or s.invalid_reason == "control_signal"
                    s_api = s.invalid_reason == "api_error"
                    if not s.valid and not s_control and not s_api:
                        if s.action:
                            streak_actions.add(s.action)
                        i += 1
                    else:
                        break

                total_invalid_streaks += 1

                # Check if streak is followed by a different valid action
                if i < len(steps) and steps[i].valid:
                    next_action = steps[i].action
                    if next_action and next_action not in streak_actions:
                        recovered_streaks += 1
            else:
                i += 1

        recovery_rate = recovered_streaks / max(total_invalid_streaks, 1) if total_invalid_streaks > 0 else 1.0

        # Unique states
        unique_states = len({s.state_hash_after for s in run_log.steps if s.state_hash_after})

        # Steps-to-solve metrics (only for solved runs)
        steps_to_solve_total: Optional[int] = None
        plan_length: Optional[int] = None
        error_overhead: Optional[int] = None
        overhead_ratio: Optional[float] = None

        if solved:
            steps_to_solve_total = len(run_log.steps)  # Total LLM turns
            plan_length = run_log.world_valid_steps  # Valid actions only
            error_overhead = steps_to_solve_total - plan_length
            overhead_ratio = steps_to_solve_total / max(plan_length, 1)

        return cls(
            problem_name=run_log.problem_name,
            model=run_log.model,
            run_id=run_id,
            timestamp=datetime.now(),
            solved=solved,
            stop_reason=run_log.stop_reason,
            total_steps=len(run_log.steps),
            world_valid_steps=run_log.world_valid_steps,
            world_invalid_steps=run_log.world_invalid_steps,
            steps_to_solve_total=steps_to_solve_total,
            plan_length=plan_length,
            error_overhead=error_overhead,
            overhead_ratio=overhead_ratio,
            tool_calls_total=tool_calls_total,
            tool_calls_ok=tool_calls_ok,
            tool_call_validity_rate=tool_call_validity_rate,
            world_action_accuracy=world_action_accuracy,
            # invalid_rate: model-caused failures / model-caused turns
            # world_invalid_steps includes api_errors, so subtract them from both num & denom
            invalid_rate=(run_log.world_invalid_steps - api_errors) / max(len(run_log.steps) - api_errors - control_signals, 1),
            max_invalid_streak=max_streak,
            format_errors=format_errors,
            precondition_errors=precondition_errors,
            api_errors=api_errors,
            control_signals=control_signals,
            recovery_rate=recovery_rate,
            recovered_streaks=recovered_streaks,
            total_invalid_streaks=total_invalid_streaks,
            milestones_total=len(milestones_def),
            milestones_reached=len(matched_milestones),
            milestones_list=matched_milestones,
            milestone_progress=len(matched_milestones) / max(len(milestones_def), 1),
            causal_efficiency=len(matched_milestones) / max(run_log.world_valid_steps, 1) if run_log.world_valid_steps > 0 else 0.0,
            unique_states=unique_states,
            loop_detected=run_log.stop_reason == StopReason.LOOP_DETECTED,
            stagnation_stop=run_log.stop_reason == StopReason.STAGNATION,
            total_time=run_log.total_time,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            tokens_reasoning=tokens_reasoning,
        )

    def to_dict(self) -> dict:
        return {
            "problem": self.problem_name,
            "model": self.model,
            "run_id": self.run_id,
            "timestamp": self.timestamp.isoformat(),
            "solved": self.solved,
            "stop_reason": self.stop_reason.name if self.stop_reason else None,
            "total_steps": self.total_steps,
            "world_valid_steps": self.world_valid_steps,
            "world_invalid_steps": self.world_invalid_steps,
            "steps_to_solve_total": self.steps_to_solve_total,
            "plan_length": self.plan_length,
            "error_overhead": self.error_overhead,
            "overhead_ratio": round(self.overhead_ratio, 3) if self.overhead_ratio else None,
            # Tool call metrics
            "tool_calls_total": self.tool_calls_total,
            "tool_calls_ok": self.tool_calls_ok,
            "tool_call_validity_rate": round(self.tool_call_validity_rate, 3),
            # World action metrics
            "world_action_accuracy": round(self.world_action_accuracy, 3),
            "invalid_rate": round(self.invalid_rate, 3),
            "max_invalid_streak": self.max_invalid_streak,
            "format_errors": self.format_errors,
            "precondition_errors": self.precondition_errors,
            "api_errors": self.api_errors,
            "control_signals": self.control_signals,
            "recovery_rate": round(self.recovery_rate, 3),
            "recovered_streaks": self.recovered_streaks,
            "total_invalid_streaks": self.total_invalid_streaks,
            "milestones_reached": self.milestones_reached,
            "milestones_total": self.milestones_total,
            "milestone_progress": round(self.milestone_progress, 3),
            "causal_efficiency": round(self.causal_efficiency, 3),
            "unique_states": self.unique_states,
            "loop_detected": self.loop_detected,
            "stagnation_stop": self.stagnation_stop,
            "total_time": round(self.total_time, 2),
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "tokens_reasoning": self.tokens_reasoning,
        }


# ============================================
# Benchmark Report (N runs comparison)
# ============================================

@dataclass
class BenchmarkReport:
    """Aggregated statistics over N runs for model comparison"""
    problem_name: str
    model: str
    n_runs: int

    # Success
    success_count: int = 0
    success_rate: float = 0.0

    # Steps to solve (only successful runs)
    steps_total_p50: Optional[float] = None
    steps_total_p90: Optional[float] = None
    steps_total_mean: Optional[float] = None
    plan_length_mean: Optional[float] = None  # world_valid_steps mean
    overhead_ratio_mean: Optional[float] = None

    # Milestones (all runs)
    milestones_mean: float = 0.0
    milestones_p50: float = 0.0
    milestone_progress_mean: float = 0.0

    # Tool call & world action rates
    tool_call_validity_rate_mean: float = 0.0
    world_action_accuracy_mean: float = 0.0
    causal_efficiency_mean: float = 0.0
    invalid_rate_mean: float = 0.0
    invalid_rate_p90: float = 0.0

    # Stop reason distribution
    stop_reasons: dict[str, int] = field(default_factory=dict)

    # Resource usage
    time_mean: float = 0.0
    tokens_in_total: int = 0
    tokens_out_total: int = 0
    tokens_reasoning_total: int = 0

    @classmethod
    def from_metrics(cls, metrics_list: list[RunMetrics]) -> "BenchmarkReport":
        """Create report from list of run metrics"""
        if not metrics_list:
            raise ValueError("Cannot create report from empty metrics list")

        problem_name = metrics_list[0].problem_name
        model = metrics_list[0].model
        n_runs = len(metrics_list)

        # Success stats
        success_count = sum(1 for m in metrics_list if m.solved)
        success_rate = success_count / n_runs

        # Steps to solve (successful runs only)
        solved_total = [m.steps_to_solve_total for m in metrics_list if m.solved and m.steps_to_solve_total]
        solved_plan = [m.plan_length for m in metrics_list if m.solved and m.plan_length]
        solved_overhead = [m.overhead_ratio for m in metrics_list if m.solved and m.overhead_ratio]

        steps_total_p50 = None
        steps_total_p90 = None
        steps_total_mean = None
        plan_length_mean = None
        overhead_ratio_mean = None

        if solved_total:
            sorted_steps = sorted(solved_total)
            steps_total_p50 = _percentile(sorted_steps, 50)
            steps_total_p90 = _percentile(sorted_steps, 90)
            steps_total_mean = statistics.mean(solved_total)
        if solved_plan:
            plan_length_mean = statistics.mean(solved_plan)
        if solved_overhead:
            overhead_ratio_mean = statistics.mean(solved_overhead)

        # Milestones (all runs)
        milestones_reached = [m.milestones_reached for m in metrics_list]
        milestone_progress = [m.milestone_progress for m in metrics_list]
        milestones_mean = statistics.mean(milestones_reached)
        milestones_p50 = _percentile(sorted(milestones_reached), 50)
        milestone_progress_mean = statistics.mean(milestone_progress)

        # Tool call & world action rates
        tool_call_validity_rate_mean = statistics.mean([m.tool_call_validity_rate for m in metrics_list])
        world_action_accuracy_mean = statistics.mean([m.world_action_accuracy for m in metrics_list])
        causal_efficiency_mean = statistics.mean([m.causal_efficiency for m in metrics_list])
        invalid_rates = [m.invalid_rate for m in metrics_list]
        invalid_rate_mean = statistics.mean(invalid_rates)
        invalid_rate_p90 = _percentile(sorted(invalid_rates), 90)

        # Stop reasons
        stop_reasons: dict[str, int] = {}
        for m in metrics_list:
            reason = m.stop_reason.name if m.stop_reason else "UNKNOWN"
            stop_reasons[reason] = stop_reasons.get(reason, 0) + 1

        # Resource usage
        time_mean = statistics.mean([m.total_time for m in metrics_list])
        tokens_in_total = sum(m.tokens_in for m in metrics_list)
        tokens_out_total = sum(m.tokens_out for m in metrics_list)
        tokens_reasoning_total = sum(getattr(m, 'tokens_reasoning', 0) for m in metrics_list)

        return cls(
            problem_name=problem_name,
            model=model,
            n_runs=n_runs,
            success_count=success_count,
            success_rate=success_rate,
            steps_total_p50=steps_total_p50,
            steps_total_p90=steps_total_p90,
            steps_total_mean=steps_total_mean,
            plan_length_mean=plan_length_mean,
            overhead_ratio_mean=overhead_ratio_mean,
            milestones_mean=milestones_mean,
            milestones_p50=milestones_p50,
            milestone_progress_mean=milestone_progress_mean,
            tool_call_validity_rate_mean=tool_call_validity_rate_mean,
            world_action_accuracy_mean=world_action_accuracy_mean,
            causal_efficiency_mean=causal_efficiency_mean,
            invalid_rate_mean=invalid_rate_mean,
            invalid_rate_p90=invalid_rate_p90,
            stop_reasons=stop_reasons,
            time_mean=time_mean,
            tokens_in_total=tokens_in_total,
            tokens_out_total=tokens_out_total,
            tokens_reasoning_total=tokens_reasoning_total,
        )

    def to_markdown(self) -> str:
        """Generate markdown report"""
        lines = [
            f"## Benchmark Report: {self.problem_name}",
            f"**Model:** {self.model}",
            f"**Runs:** {self.n_runs}",
            "",
            "### Success",
            f"- Success rate: **{self.success_rate:.1%}** ({self.success_count}/{self.n_runs})",
            "",
        ]

        if self.steps_total_p50 is not None:
            lines.extend([
                "### Steps to Solve (successful runs)",
                f"- Total steps p50: {self.steps_total_p50:.1f}",
                f"- Total steps p90: {self.steps_total_p90:.1f}",
                f"- Total steps mean: {self.steps_total_mean:.1f}",
                f"- Plan length mean: {self.plan_length_mean:.1f}" if self.plan_length_mean else "",
                f"- Overhead ratio mean: {self.overhead_ratio_mean:.2f}x" if self.overhead_ratio_mean else "",
                "",
            ])

        lines.extend([
            "### Milestone Progress (all runs)",
            f"- Mean milestones: {self.milestones_mean:.1f}",
            f"- p50 milestones: {self.milestones_p50:.1f}",
            f"- Mean progress: {self.milestone_progress_mean:.1%}",
            "",
            "### Tool Call & World Action Rates",
            f"- Tool call validity (mean): {self.tool_call_validity_rate_mean:.1%}",
            f"- World action accuracy (mean): {self.world_action_accuracy_mean:.1%}",
            f"- Causal efficiency (mean): {self.causal_efficiency_mean:.2f}",
            f"- Invalid rate (mean): {self.invalid_rate_mean:.1%}",
            f"- Invalid rate (p90): {self.invalid_rate_p90:.1%}",
            "",
            "### Stop Reasons",
        ])

        for reason, count in sorted(self.stop_reasons.items(), key=lambda x: -x[1]):
            pct = count / self.n_runs
            lines.append(f"- {reason}: {count} ({pct:.0%})")

        lines.extend([
            "",
            "### Resources",
            f"- Mean time: {self.time_mean:.2f}s",
            f"- Total tokens: {self.tokens_in_total:,} in, {self.tokens_out_total:,} out, {self.tokens_reasoning_total:,} reasoning",
        ])

        return "\n".join(lines)


def _percentile(sorted_data: list, p: float) -> float:
    """Calculate percentile from sorted data"""
    if not sorted_data:
        return 0.0
    k = (len(sorted_data) - 1) * (p / 100)
    f = int(k)
    c = f + 1 if f + 1 < len(sorted_data) else f
    return sorted_data[f] + (sorted_data[c] - sorted_data[f]) * (k - f)


# ============================================
# Multi-Model Comparison
# ============================================

def compare_models(reports: list[BenchmarkReport]) -> str:
    """Generate comparative markdown table for multiple models"""
    if not reports:
        return "No reports to compare"

    problem = reports[0].problem_name

    lines = [
        f"# Model Comparison: {problem}",
        "",
        "| Model | Success | Steps p50 | Plan Len | Overhead | TC Valid | World Acc | Caus Eff | Milestones |",
        "|-------|---------|-----------|----------|----------|---------|-----------|----------|------------|",
    ]

    for r in sorted(reports, key=lambda x: -x.success_rate):
        steps_p50 = f"{r.steps_total_p50:.0f}" if r.steps_total_p50 else "—"
        plan_len = f"{r.plan_length_mean:.0f}" if r.plan_length_mean else "—"
        overhead = f"{r.overhead_ratio_mean:.2f}x" if r.overhead_ratio_mean else "—"

        lines.append(
            f"| {r.model} | {r.success_rate:.0%} | {steps_p50} | {plan_len} | "
            f"{overhead} | {r.tool_call_validity_rate_mean:.0%} | "
            f"{r.world_action_accuracy_mean:.0%} | {r.causal_efficiency_mean:.2f} | {r.milestones_mean:.1f} |"
        )

    return "\n".join(lines)
