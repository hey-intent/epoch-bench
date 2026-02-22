"""
Tracing and instrumentation for runs

- StepLog: per-step detailed logging
- RunLog: full run trace with analysis (world_valid_steps, world_invalid_steps)
- StopReason: termination conditions
- CSVTracer: 36-column CSV with two-level metrics (tool call + world action)
"""

import csv
import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from pathlib import Path
from typing import Optional, TYPE_CHECKING
import os
import time
import threading

if TYPE_CHECKING:
    from src.core import scoring


# ============================================
# Stop Reasons
# ============================================

class StopReason(Enum):
    """Why a run terminated"""
    # Success
    SOLVED = auto()

    # Failure - agent issues
    MAX_STEPS = auto()
    MAX_INVALID_STREAK = auto()
    LOOP_DETECTED = auto()
    STAGNATION = auto()

    # Control signals (not errors)
    LLM_STUCK = auto()  # Agent honestly declares stuck (respectable failure)
    LLM_DONE_EARLY = auto()  # Agent claims done but goal not reached

    # Infrastructure failures
    API_FAILURE = auto()  # Repeated API/network errors (not model's fault)

    # Level 06+: Temporal decay failure
    TEMPORAL_DECAY = auto()  # Unstable fact expired after DECAY_WINDOW valid actions (not model-turns)


# ============================================
# Step-level Logging
# ============================================

@dataclass
class StepLog:
    """Detailed log for a single step"""
    step_num: int
    action: str
    valid: bool
    invalid_reason: Optional[str] = None  # precondition_failed | unknown_action | param_count | parse_error | api_error | control_signal
    error_detail: Optional[str] = None
    is_control_signal: bool = False  # True for STUCK/DONE (not counted in error metrics)
    triggered_rules: list[str] = field(default_factory=list)
    state_hash_before: Optional[str] = None
    state_hash_after: Optional[str] = None
    milestones_before: set[str] = field(default_factory=set)
    milestones_after: set[str] = field(default_factory=set)
    timestamp: float = 0.0

    @property
    def milestones_delta(self) -> set[str]:
        """New milestones achieved in this step"""
        return self.milestones_after - self.milestones_before

    def to_dict(self) -> dict:
        return {
            "step": self.step_num,
            "action": self.action,
            "valid": self.valid,
            "invalid_reason": self.invalid_reason,
            "error": self.error_detail,
            "triggered_rules": self.triggered_rules,
            "state_hash": self.state_hash_after,
            "milestones_delta": list(self.milestones_delta),
        }


# ============================================
# Run-level Logging with Stop Detection
# ============================================

@dataclass
class RunLog:
    """Full trace of a run with analysis"""
    problem_name: str
    model: str
    steps: list[StepLog] = field(default_factory=list)
    stop_reason: Optional[StopReason] = None
    start_time: float = field(default_factory=time.time)
    end_time: float = 0.0

    # Configuration for stop rules
    max_steps: int = 60
    max_invalid_streak: int = 5
    loop_threshold: int = 3  # cycle must repeat X times to trigger
    max_cycle_length: int = 4  # detect cycles up to length 4 (A,B,C,D,A,B,C,D...)
    stagnation_window: int = 10  # no new milestone in M steps

    def add_step(self, step: StepLog):
        """Add step"""
        self.steps.append(step)

    def check_stop_conditions(self) -> Optional[StopReason]:
        """Check if run should stop, return reason or None"""
        if not self.steps:
            return None

        # 1. Max steps
        if len(self.steps) >= self.max_steps:
            return StopReason.MAX_STEPS

        # 2a. API error streak — infra failure, not model's fault
        # Hard-coded to 3: if the API is broken, no point retrying further
        api_streak = 0
        for step in reversed(self.steps):
            if step.invalid_reason == "api_error":
                api_streak += 1
            else:
                break
        if api_streak >= 3:
            return StopReason.API_FAILURE

        # 2b. Invalid streak (excludes control signals and API errors)
        invalid_streak = 0
        for step in reversed(self.steps):
            if step.is_control_signal:
                continue  # control signals don't count toward error streaks
            if step.invalid_reason == "api_error":
                continue  # API errors are infra failures, not model errors
            if not step.valid:
                invalid_streak += 1
            else:
                break
        if invalid_streak >= self.max_invalid_streak:
            return StopReason.MAX_INVALID_STREAK

        # 3. Loop detection: recent cycle patterns in valid states
        # Instead of counting total occurrences (false-positives on hub-states
        # and natural A↔B alternation), detect actual repeating cycles in the
        # tail of the state sequence:
        #   length 1: ...,A,A,A           → stuck in same state
        #   length 2: ...,A,B,A,B,A,B     → ping-pong
        #   length k: pattern repeats loop_threshold times consecutively
        valid_hashes = [s.state_hash_after for s in self.steps
                        if s.valid and s.state_hash_after]
        for cycle_len in range(1, self.max_cycle_length + 1):
            needed = cycle_len * self.loop_threshold
            if len(valid_hashes) < needed:
                continue
            tail = valid_hashes[-needed:]
            pattern = tail[:cycle_len]
            if all(tail[i] == pattern[i % cycle_len] for i in range(needed)):
                return StopReason.LOOP_DETECTED

        # 4. Stagnation (no milestone AND no state change in M steps)
        if len(self.steps) >= self.stagnation_window:
            recent_steps = self.steps[-self.stagnation_window:]

            # Check for milestone progress
            any_milestone_progress = any(len(s.milestones_delta) > 0 for s in recent_steps)

            # Check for state exploration (new unique states)
            recent_states = {s.state_hash_after for s in recent_steps if s.state_hash_after}
            prior_states = {s.state_hash_after for s in self.steps[:-self.stagnation_window] if s.state_hash_after}
            new_states_explored = recent_states - prior_states

            # Only stagnate if BOTH no milestones AND no new states
            if not any_milestone_progress and not new_states_explored:
                return StopReason.STAGNATION

        return None

    @property
    def world_valid_steps(self) -> int:
        """Steps that passed PDDL preconditions (excludes control signals STUCK/DONE).
        Used as numerator for world_action_accuracy."""
        return sum(1 for s in self.steps if s.valid and not s.is_control_signal)

    @property
    def world_invalid_steps(self) -> int:
        """All non-control-signal failures: format + precondition + api errors.
        Includes api_errors (subtract them for model-only fault rate)."""
        return sum(1 for s in self.steps if not s.valid and not s.is_control_signal)

    @property
    def total_time(self) -> float:
        return self.end_time - self.start_time if self.end_time > self.start_time else 0

    def to_jsonl(self, path: str):
        """Export steps to JSONL format"""
        with open(path, "w", encoding="utf-8") as f:
            for step in self.steps:
                f.write(json.dumps(step.to_dict()) + "\n")

    def summary(self) -> dict:
        """Summary statistics"""
        return {
            "problem": self.problem_name,
            "model": self.model,
            "stop_reason": self.stop_reason.name if self.stop_reason else None,
            "total_steps": len(self.steps),
            "world_valid_steps": self.world_valid_steps,
            "world_invalid_steps": self.world_invalid_steps,
            "total_time": self.total_time,
            "unique_states": len({s.state_hash_after for s in self.steps if s.state_hash_after}),
        }


class CSVTracer:
    """Tracer that writes test results to CSV file"""

    _lock = threading.Lock()

    # Full header with all RunMetrics indicators
    HEADER = [
        # Identity
        "timestamp",
        "problem",
        "model",
        "run_id",
        # Outcome
        "solved",
        "stop_reason",
        # Step counts
        "total_steps",
        "world_valid_steps",
        "world_invalid_steps",
        # Steps-to-solve metrics
        "steps_to_solve_total",
        "plan_length",
        "error_overhead",
        "overhead_ratio",
        # Tool call metrics
        "tool_calls_total",
        "tool_calls_ok",
        "tool_call_validity_rate",
        # World action metrics
        "world_action_accuracy",
        "invalid_rate",
        "max_invalid_streak",
        "format_errors",
        "precondition_errors",
        "api_errors",
        "control_signals",
        # Recovery analysis
        "recovery_rate",
        "recovered_streaks",
        "total_invalid_streaks",
        # Milestone progress
        "milestones_reached",
        "milestones_total",
        "milestone_progress",
        "causal_efficiency",
        # State analysis
        "unique_states",
        "loop_detected",
        "stagnation_stop",
        # Resources
        "total_time",
        "tokens_in",
        "tokens_out",
        "tokens_reasoning",
    ]

    def __init__(self, csv_path: str = "results/summary/_results.csv"):
        self.csv_path = Path(csv_path)
        self._ensure_header()

    def _ensure_header(self):
        """Ensure CSV file exists with header"""
        # Create parent directory if needed
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.csv_path.exists():
            with open(self.csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(self.HEADER)

    def log_metrics(self, metrics: "scoring.RunMetrics"):
        """
        Log full RunMetrics to CSV

        Args:
            metrics: RunMetrics object with all indicators
        """


        row = [
            # Identity
            metrics.timestamp.isoformat(),
            metrics.problem_name,
            metrics.model,
            metrics.run_id,
            # Outcome
            metrics.solved,
            metrics.stop_reason.name if metrics.stop_reason else "",
            # Step counts
            metrics.total_steps,
            metrics.world_valid_steps,
            metrics.world_invalid_steps,
            # Steps-to-solve metrics
            metrics.steps_to_solve_total or "",
            metrics.plan_length or "",
            metrics.error_overhead or "",
            f"{metrics.overhead_ratio:.3f}" if metrics.overhead_ratio else "",
            # Tool call metrics
            metrics.tool_calls_total,
            metrics.tool_calls_ok,
            f"{metrics.tool_call_validity_rate:.3f}",
            # World action metrics
            f"{metrics.world_action_accuracy:.3f}",
            f"{metrics.invalid_rate:.3f}",
            metrics.max_invalid_streak,
            metrics.format_errors,
            metrics.precondition_errors,
            getattr(metrics, 'api_errors', 0),
            metrics.control_signals,
            # Recovery analysis
            f"{metrics.recovery_rate:.3f}",
            metrics.recovered_streaks,
            metrics.total_invalid_streaks,
            # Milestone progress
            metrics.milestones_reached,
            metrics.milestones_total,
            f"{metrics.milestone_progress:.3f}",
            f"{metrics.causal_efficiency:.3f}",
            # State analysis
            metrics.unique_states,
            metrics.loop_detected,
            metrics.stagnation_stop,
            # Resources
            f"{metrics.total_time:.3f}",
            metrics.tokens_in,
            metrics.tokens_out,
            getattr(metrics, 'tokens_reasoning', 0),
        ]

        with self._lock:
            with open(self.csv_path, "a", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(row)

    def log_result(
        self,
        start: datetime,
        level: str,
        model: str,
        status: str,
        steps_valid: int,
        steps_invalid: int,
        time_sec: float,
        tokens_in: int = 0,
        tokens_out: int = 0,
        failure_reason: Optional[str] = None,
    ):
        """
        Log a test result to CSV (legacy method - prefer log_metrics)

        Args:
            start: Start timestamp
            level: Level identifier (e.g., "Level 01", "level_01_chronojohn")
            model: Model name (e.g., "fast-downward", "gpt-4", "claude-3.5-sonnet")
            status: "PASSED" or "FAILED"
            steps_valid: Number of valid steps
            steps_invalid: Number of invalid steps
            time_sec: Total time in seconds
            tokens_in: Input tokens (for LLM runs)
            tokens_out: Output tokens (for LLM runs)
            failure_reason: Reason for failure if status is FAILED
        """
        # Build a minimal row matching the new header format
        solved = status == "PASSED"
        total_steps = steps_valid + steps_invalid
        invalid_rate = steps_invalid / max(total_steps, 1)

        row = [
            # Identity
            start.isoformat(),
            level,
            model,
            0,  # run_id
            # Outcome
            solved,
            failure_reason or "",
            # Step counts
            total_steps,
            steps_valid,
            steps_invalid,
            # Steps-to-solve metrics (empty for legacy)
            "", "", "", "",
            # Tool call metrics (empty for legacy)
            "", "", "",
            # World action metrics (empty for legacy)
            "",
            f"{invalid_rate:.3f}",
            "", "", "", "", "",
            # Recovery analysis
            "", "", "",
            # Milestone progress
            "", "", "", "",
            # State analysis
            "", "", "",
            # Resources
            f"{time_sec:.3f}",
            tokens_in,
            tokens_out,
            0,  # tokens_reasoning (not available in legacy path)
        ]

        with self._lock:
            with open(self.csv_path, "a", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(row)


# Global tracer instance
_tracer: Optional[CSVTracer] = None


def get_tracer() -> CSVTracer:
    """Get or create global tracer instance"""
    global _tracer
    if _tracer is None:
        csv_path = os.getenv("RESULTS_CSV", "results/summary/_results.csv")
        _tracer = CSVTracer(csv_path)
    return _tracer


def log_solver_result(
    start: datetime,
    level: str,
    solver_name: str,
    success: bool,
    steps_valid: int,
    steps_invalid: int,
    time_sec: float,
    error: Optional[str] = None,
):
    """Log a solver test result"""
    tracer = get_tracer()
    tracer.log_result(
        start=start,
        level=level,
        model=solver_name,
        status="PASSED" if success else "FAILED",
        steps_valid=steps_valid,
        steps_invalid=steps_invalid,
        time_sec=time_sec,
        tokens_in=0,
        tokens_out=0,
        failure_reason=error if not success else None,
    )


def log_llm_result(
    start: datetime,
    level: str,
    model: str,
    success: bool,
    steps_valid: int,
    steps_invalid: int,
    time_sec: float,
    tokens_in: int,
    tokens_out: int,
    failure_reason: Optional[str] = None,
):
    """Log an LLM test result"""
    tracer = get_tracer()
    tracer.log_result(
        start=start,
        level=level,
        model=model,
        status="PASSED" if success else "FAILED",
        steps_valid=steps_valid,
        steps_invalid=steps_invalid,
        time_sec=time_sec,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        failure_reason=failure_reason if not success else None,
    )
