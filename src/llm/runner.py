"""
LLM Runner: Execute LLM planner against world model
"""

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, List, Dict, Any

from src.config import get_settings
from src.core.world_model import WorldModel
from src.core.sync_engine import TemporalWorldModel, SyncEngine
from src.core.tracing import RunLog, StepLog, StopReason, get_tracer
from src.core.scoring import RunMetrics
from .planner import LLMPlanner
from .prompts import HistoryEntry, TriggerLogEntry
from .export import export_to_markdown, export_to_json, export_to_model_log


@dataclass
class LLMStepResult:
    """Result of a single LLM action step (distinct from core.world_model.ActionResult)"""

    action: str
    valid: bool
    timestamp: float
    error: Optional[str] = None
    goal_reached: bool = False
    parse_error: Optional[str] = None  # LLM parse errors (empty response, etc.)
    action_error: Optional[str] = None  # Action execution errors (wrong params, etc.)
    triggered_rules: list[str] = field(
        default_factory=list
    )  # SyncEngine rules triggered
    # Per-step token usage
    tokens_in: int = 0  # Prompt tokens for this step
    tokens_out: int = 0  # Completion tokens for this step
    tokens_reasoning: int = 0  # Reasoning/thinking tokens for this step
    # Raw LLM response (tool call JSON or plain text)
    raw_llm_response: Optional[str] = None


def get_failure_reason(result: "LLMRunResult") -> Optional[str]:
    """Extract failure reason from LLM run result"""
    if result.success:
        return None
    if result.stuck_reason:
        return f"STUCK: {result.stuck_reason}"
    elif result.parse_errors:
        return f"Parse errors: {len(result.parse_errors)}"
    elif result.action_errors:
        return f"Action errors: {len(result.action_errors)}"
    else:
        return "Max steps reached or goal not reached"


@dataclass
class LLMRunResult:
    success: bool
    model: str
    problem_name: str
    start_time: float
    end_time: float
    steps: list[LLMStepResult] = field(default_factory=list)
    total_actions: int = 0
    invalid_actions: int = 0
    final_state: Optional[str] = None
    stuck_reason: Optional[str] = None
    parse_errors: list[str] = field(default_factory=list)  # List of parse errors
    action_errors: list[str] = field(
        default_factory=list
    )  # List of action execution errors
    tokens_in: int = 0  # Total input tokens
    tokens_out: int = 0  # Total output tokens
    tokens_reasoning: int = 0  # Total reasoning/thinking tokens
    # P1 instrumentation
    run_log: Optional[RunLog] = None
    stop_reason: Optional[StopReason] = None

    @property
    def valid_actions(self) -> int:
        return max(0, self.total_actions - self.invalid_actions)

    @property
    def total_time(self) -> float:
        """Total execution time in seconds"""
        return self.end_time - self.start_time


class LLMRunner:
    """
    Runs LLM planner against world model with retry logic
    """

    def __init__(
        self,
        domain_path: str,
        problem_path: str,
        max_steps: int = None,
        max_retries: int = None,
        model: str = None,
        # P1: Stop condition configuration
        max_invalid_streak: int = None,
        loop_threshold: int = None,
        stagnation_window: int = None,
        # Level-specific strategic hint
        hint: str = None,
    ):
        settings = get_settings()

        self.domain_path = domain_path
        self.problem_path = problem_path
        self.max_steps = max_steps if max_steps is not None else settings.max_steps
        self.max_retries = (
            max_retries if max_retries is not None else settings.max_retries
        )
        # P1: Store stop condition config
        self.max_invalid_streak = (
            max_invalid_streak
            if max_invalid_streak is not None
            else settings.max_invalid_streak
        )
        self.loop_threshold = (
            loop_threshold if loop_threshold is not None else settings.loop_threshold
        )
        self.stagnation_window = (
            stagnation_window
            if stagnation_window is not None
            else settings.stagnation_window
        )

        # Store hint for export traceability
        self.hint = hint

        # Initialize world model with sync
        base_world = WorldModel(domain_path, problem_path)
        self.world = TemporalWorldModel(base_world, SyncEngine())

        # Initialize LLM planner with world model for dynamic prompts
        self.planner = LLMPlanner(
            model=model,
            world_model=base_world,
            hint=hint,
            max_retries=self.max_retries,
            sync_engine=self.world.sync_engine,
        )

    def _has_tool_output(self, tool_call_id: str) -> bool:
        """Check if a role='tool' response already exists for this tool_call_id"""
        for msg in reversed(self.planner.conversation_history):
            if msg.get("role") == "tool" and msg.get("tool_call_id") == tool_call_id:
                return True
            if msg.get("role") == "assistant":
                break  # stop at the originating assistant message
        return False

    def _get_milestones(self) -> set[str]:
        """Extract milestone predicates from current state (causal markers)"""
        milestones = set()
        state = self.world.base_world.current_state
        # Track causal markers as milestones
        for pred in state.predicates:
            if any(
                marker in pred
                for marker in [
                    "tree-planted",
                    "tree-exists",
                    "code-carved",
                    "stone-readable",
                    "founder-convinced",
                    "amendment-in-constitution",
                    "unlocked",
                    # Level 06 mainframe milestones
                    "lever-pulled",
                    "stabilized-mainframe",
                ]
            ):
                milestones.add(pred)
            # Track key possession milestones (Level 04: vault-key, golden-key;
            # Level 06: key-past, key-present, key-future)
            if pred.startswith("has ") and "key" in pred:
                milestones.add(pred)
        return milestones

    def run(
        self, verbose: bool = True, export_results: bool = True
    ) -> tuple[LLMRunResult, Optional[str]]:
        """
        Run LLM planner until goal reached, stuck, or max steps

        Args:
            verbose: Print progress
            export_results: Export results to Markdown file

        Returns:
            Tuple of (LLMRunResult, failure_reason) where failure_reason is None if successful
        """
        self.world.reset()
        self.planner.reset()

        start_time = time.time()
        problem_name = Path(self.problem_path).stem

        # P1: Initialize RunLog for instrumentation
        run_log = RunLog(
            problem_name=problem_name,
            model=self.planner.model,
            start_time=start_time,
            max_steps=self.max_steps,
            max_invalid_streak=self.max_invalid_streak,
            loop_threshold=self.loop_threshold,
            stagnation_window=self.stagnation_window,
        )

        result = LLMRunResult(
            success=False,
            model=self.planner.model,
            problem_name=problem_name,
            start_time=start_time,
            end_time=start_time,
            run_log=run_log,
        )
        # P3: Use HistoryEntry for richer feedback to LLM
        action_history: list[HistoryEntry] = []
        # P8: Accumulated trigger log (persists across errors, shows last 3 in prompt)
        trigger_log: list[TriggerLogEntry] = []

        if verbose:
            print(f"\n{'=' * 50}")
            print("LLM Planner Execution")
            print(f"{'=' * 50}")
            print(f"\nGoal: {self.world.get_goal_description()}")
            print("\n Starting World Model...\n")

        for step in range(self.max_steps):
            # P1: Check stop conditions before each step
            stop_reason = run_log.check_stop_conditions()
            if stop_reason:
                result.stop_reason = stop_reason
                run_log.stop_reason = stop_reason
                if verbose:
                    print(f"  [STOP] {stop_reason.name}")
                break

            # Get current state and milestones
            state_desc = self.world.get_state_description()
            goal_desc = self.world.get_goal_description()
            milestones_before = self._get_milestones()

            # Get action from LLM
            last_error = None
            last_raw_response = None
            if result.steps and not result.steps[-1].valid:
                last_error = result.steps[-1].error
                last_raw_response = getattr(result.steps[-1], 'raw_llm_response', None)

            llm_response = self.planner.get_action(
                state_description=state_desc,
                goal_description=goal_desc,
                action_history=action_history,
                last_error=last_error,
                last_raw_response=last_raw_response,
                trigger_log=trigger_log,  # P8: Pass accumulated trigger log
            )

            # Handle special responses
            if llm_response.is_done:
                # Inject role="tool" to close any orphaned tool call
                if llm_response.tool_call_id and not self._has_tool_output(llm_response.tool_call_id):
                    self.planner.conversation_history.append({
                        "role": "tool",
                        "tool_call_id": llm_response.tool_call_id,
                        "content": "DONE signal acknowledged.",
                    })
                goal_reached = self.world.is_goal_reached()
                if goal_reached:
                    result.success = True
                    result.stop_reason = StopReason.SOLVED
                    run_log.stop_reason = StopReason.SOLVED
                    if verbose:
                        print(f"  [{step + 1}] DONE - Goal reached! OK")
                else:
                    result.stop_reason = StopReason.LLM_DONE_EARLY
                    run_log.stop_reason = StopReason.LLM_DONE_EARLY
                    if verbose:
                        print(f"  [{step + 1}] DONE - But goal NOT reached! FAIL")
                # BUG FIX: Log <done> step to RunLog (was missing, causing
                # RunMetrics.total_steps to undercount by 1 on solved runs)
                done_step_log = StepLog(
                    step_num=step + 1,
                    action="<done>",
                    valid=goal_reached,
                    invalid_reason=None if goal_reached else "control_signal",
                    is_control_signal=True,
                    milestones_before=milestones_before,
                    milestones_after=milestones_before,
                    timestamp=time.time(),
                )
                run_log.add_step(done_step_log)
                # Record step result so per-step token accounting is complete
                step_tokens_in, step_tokens_out, step_tokens_reasoning = self.planner.get_last_step_tokens()
                result.steps.append(
                    LLMStepResult(
                        action="<done>",
                        valid=goal_reached,
                        timestamp=time.time(),
                        goal_reached=goal_reached,
                        tokens_in=step_tokens_in,
                        tokens_out=step_tokens_out,
                        tokens_reasoning=step_tokens_reasoning,
                        raw_llm_response=llm_response.raw,
                    )
                )
                break

            if llm_response.is_stuck:
                # P9: STUCK is a control signal, NOT an error
                # Honest models that detect dead-ends should not be penalized
                result.stuck_reason = llm_response.stuck_reason
                result.stop_reason = StopReason.LLM_STUCK
                run_log.stop_reason = StopReason.LLM_STUCK

                # Log as control signal (does NOT count toward invalid_actions or streaks)
                step_log = StepLog(
                    step_num=step + 1,
                    action="<stuck>",
                    valid=True,  # P9: Not a real action, but valid=True prevents poisoning invalid metrics
                    invalid_reason=None,
                    error_detail=llm_response.stuck_reason,
                    is_control_signal=True,  # P9: Excluded from both valid/invalid step counts
                    milestones_before=milestones_before,
                    milestones_after=milestones_before,
                    timestamp=time.time(),
                )
                run_log.add_step(step_log)

                # Get token usage for this step
                step_tokens_in, step_tokens_out, step_tokens_reasoning = self.planner.get_last_step_tokens()
                result.steps.append(
                    LLMStepResult(
                        action="<stuck>",
                        valid=False,
                        timestamp=time.time(),
                        error=f"STUCK: {llm_response.stuck_reason}",
                        tokens_in=step_tokens_in,
                        tokens_out=step_tokens_out,
                        tokens_reasoning=step_tokens_reasoning,
                        raw_llm_response=llm_response.raw,
                    )
                )
                # P9: Do NOT increment invalid_actions - STUCK is a respectable exit

                # Inject role="tool" to close any orphaned tool call
                if llm_response.tool_call_id and not self._has_tool_output(llm_response.tool_call_id):
                    self.planner.conversation_history.append({
                        "role": "tool",
                        "tool_call_id": llm_response.tool_call_id,
                        "content": f"FAILED: {llm_response.stuck_reason}",
                    })

                if verbose:
                    print(
                        f"  [{step + 1}] STUCK: {llm_response.stuck_reason} - run terminated (respectable failure)"
                    )
                break  # P9: Terminate run, don't continue

            if llm_response.parse_error:
                parse_error_msg = f"Step {step + 1}: {llm_response.parse_error}"
                result.parse_errors.append(parse_error_msg)
                if verbose:
                    print(f"  [{step + 1}] Parse error: {llm_response.parse_error}")
                # Classify: API/NETWORK errors are infra failures, not model errors
                err = llm_response.parse_error
                if err.startswith("API_ERROR:") or err.startswith("NETWORK_ERROR:"):
                    invalid_reason = "api_error"
                else:
                    invalid_reason = "parse_error"
                # Log as invalid step with appropriate reason
                step_log = StepLog(
                    step_num=step + 1,
                    action="<parse_error>",
                    valid=False,
                    invalid_reason=invalid_reason,
                    error_detail=llm_response.parse_error,
                    milestones_before=milestones_before,
                    milestones_after=milestones_before,
                    timestamp=time.time(),
                )
                run_log.add_step(step_log)
                # Count parse errors as invalid actions for reporting consistency
                result.total_actions += 1
                result.invalid_actions += 1
                step_tokens_in, step_tokens_out, step_tokens_reasoning = self.planner.get_last_step_tokens()
                result.steps.append(
                    LLMStepResult(
                        action="<parse_error>",
                        valid=False,
                        timestamp=time.time(),
                        error=llm_response.parse_error,
                        parse_error=llm_response.parse_error,
                        tokens_in=step_tokens_in,
                        tokens_out=step_tokens_out,
                        tokens_reasoning=step_tokens_reasoning,
                        raw_llm_response=llm_response.raw,
                    )
                )
                # Append to action_history so error prompts reference the
                # actual failure, not a stale action from earlier steps
                action_history.append(HistoryEntry(
                    action=f"<no_tool_call: {llm_response.raw[:60]}>"
                           if llm_response.raw else "<no_tool_call>",
                    valid=False,
                    error=llm_response.parse_error,
                ))
                # Inject role="tool" if planner appended assistant(tool_calls)
                # to avoid orphaned tool call in conversation history
                if llm_response.tool_call_id and not self._has_tool_output(llm_response.tool_call_id):
                    self.planner.conversation_history.append({
                        "role": "tool",
                        "tool_call_id": llm_response.tool_call_id,
                        "content": f"FAILED: {llm_response.parse_error}",
                    })
                continue

            # Execute action
            action = llm_response.action
            result.total_actions += 1
            action_timestamp = time.time()

            exec_result = self.world.step(action)
            milestones_after = self._get_milestones()

            # P12: Inject role="tool" message into conversation history
            # OpenAI API requires: assistant(tool_call) → tool(result) → next message
            # Without this, providers like GPT-5.2 return HTTP 400:
            # "No tool output found for function call <id>"
            if llm_response.tool_call_id and not self._has_tool_output(llm_response.tool_call_id):
                tool_content = (
                    "OK. Action executed successfully."
                    if exec_result.valid
                    else f"FAILED: {exec_result.error}"
                )
                self.planner.conversation_history.append({
                    "role": "tool",
                    "tool_call_id": llm_response.tool_call_id,
                    "content": tool_content,
                })

            # P1: Create detailed step log
            step_log = StepLog(
                step_num=step + 1,
                action=action,
                valid=exec_result.valid,
                invalid_reason=exec_result.invalid_reason,
                error_detail=exec_result.error,
                triggered_rules=exec_result.triggered_rules,
                state_hash_before=exec_result.state_hash_before,
                state_hash_after=exec_result.state_hash_after,
                milestones_before=milestones_before,
                milestones_after=milestones_after,
                timestamp=action_timestamp,
            )
            run_log.add_step(step_log)

            # Track action errors (wrong parameters, etc.)
            action_error = None
            if not exec_result.valid and exec_result.error:
                if any(
                    keyword in exec_result.error.lower()
                    for keyword in ["parameter", "wrong", "count", "expected", "got"]
                ):
                    action_error = f"Step {step + 1}: {action} - {exec_result.error}"
                    result.action_errors.append(action_error)

            # Get token usage for this step
            step_tokens_in, step_tokens_out, step_tokens_reasoning = self.planner.get_last_step_tokens()
            step_result = LLMStepResult(
                action=action,
                valid=exec_result.valid,
                timestamp=action_timestamp,
                error=exec_result.error if not exec_result.valid else None,
                action_error=action_error,
                goal_reached=exec_result.goal_reached,
                triggered_rules=exec_result.triggered_rules or [],
                tokens_in=step_tokens_in,
                tokens_out=step_tokens_out,
                tokens_reasoning=step_tokens_reasoning,
                raw_llm_response=llm_response.raw,
            )
            result.steps.append(step_result)

            # P3: Add to history with HistoryEntry (both valid and invalid)
            history_entry = HistoryEntry(
                action=action,
                valid=exec_result.valid,
                error=exec_result.error if not exec_result.valid else None,
                triggered_rules=exec_result.triggered_rules
                if exec_result.valid
                else [],
            )
            action_history.append(history_entry)

            if exec_result.valid:
                # P8: Append to trigger_log (accumulates, never cleared)
                if exec_result.triggered_rules:
                    # Extract added facts from milestone delta
                    added_facts = (
                        list(step_log.milestones_delta)
                        if step_log.milestones_delta
                        else []
                    )
                    trigger_log.append(
                        TriggerLogEntry(
                            step=step + 1,
                            rules=exec_result.triggered_rules,
                            added_facts=added_facts,
                        )
                    )

                # Check for temporal decay (Level 06+)
                if getattr(exec_result, "decay_occurred", False):
                    result.stop_reason = StopReason.TEMPORAL_DECAY
                    run_log.stop_reason = StopReason.TEMPORAL_DECAY
                    decay_msgs = getattr(exec_result, "decay_messages", [])
                    result.stuck_reason = f"Temporal decay: {'; '.join(decay_msgs)}"
                    if verbose:
                        for msg in decay_msgs:
                            print(f"  [DECAY] {msg}")
                        print(
                            "  [FAILURE] Synchronization window missed - temporal decay triggered"
                        )
                    break

                # P1: Show triggered rules and milestone progress
                if verbose:
                    status = "OK goal!" if exec_result.goal_reached else "OK"
                    extras = []
                    if exec_result.triggered_rules:
                        extras.append(f"rules:{exec_result.triggered_rules}")
                    if step_log.milestones_delta:
                        extras.append(f"+{list(step_log.milestones_delta)}")
                    extra_str = f" {' '.join(extras)}" if extras else ""
                    print(f"  [{step + 1}] {action} - {status}{extra_str}")

                if exec_result.goal_reached:
                    result.success = True
                    result.stop_reason = StopReason.SOLVED
                    run_log.stop_reason = StopReason.SOLVED
                    break
            else:
                result.invalid_actions += 1
                # P8: trigger_log is NOT cleared on error (context preserved)

                if verbose:
                    print(f"  [{step + 1}] {action} - FAIL {exec_result.error}")

        # Final stop reason if loop exited without setting one
        if result.stop_reason is None:
            result.stop_reason = StopReason.MAX_STEPS
            run_log.stop_reason = StopReason.MAX_STEPS

        result.end_time = time.time()
        run_log.end_time = result.end_time
        result.final_state = self.world.get_state_description()

        # Get token usage from planner
        tokens_in, tokens_out, tokens_reasoning = self.planner.get_token_usage()
        result.tokens_in = tokens_in
        result.tokens_out = tokens_out
        result.tokens_reasoning = tokens_reasoning

        if verbose:
            print(f"\n{'=' * 50}")
            print(f"Result: {'SUCCESS' if result.success else 'FAILED'}")
            print(
                f"Stop reason: {result.stop_reason.name if result.stop_reason else 'N/A'}"
            )
            print(f"World valid: {result.valid_actions} | World invalid: {result.invalid_actions} | Total steps: {result.total_actions}")
            print(f"Total time: {result.total_time:.2f}s")
            if tokens_in > 0 or tokens_out > 0:
                reasoning_str = f", {tokens_reasoning} reasoning" if tokens_reasoning > 0 else ""
                print(f"Tokens: {tokens_in} in, {tokens_out} out{reasoning_str}")
            print(f"{'=' * 50}")

        # Export results to Markdown and JSON
        if export_results:
            try:
                # Extract prompts for traceability
                system_prompt = None
                first_user_prompt = None
                if self.planner.conversation_history:
                    for msg in self.planner.conversation_history:
                        if msg.get("role") == "system" and system_prompt is None:
                            system_prompt = msg.get("content")
                        elif msg.get("role") == "user" and first_user_prompt is None:
                            first_user_prompt = msg.get("content")
                        if system_prompt and first_user_prompt:
                            break

                # Export to Markdown
                export_path_md = export_to_markdown(
                    result,
                    self.problem_path,
                    system_prompt=system_prompt,
                    first_user_prompt=first_user_prompt,
                    hint=self.hint,
                    tools=self.planner.tools,
                    call_params=self.planner.get_call_params(),
                )

                # Export to JSON (full traceability with per-step tokens)
                export_path_json = export_to_json(
                    result,
                    self.problem_path,
                    system_prompt=system_prompt,
                    first_user_prompt=first_user_prompt,
                    hint=self.hint,
                    conversation_history=self.planner.conversation_history,
                    tools=self.planner.tools,
                    call_params=self.planner.get_call_params(),
                )

                # Append to per-model JSONL log
                export_path_log = export_to_model_log(
                    result,
                    self.problem_path,
                    conversation_history=self.planner.conversation_history,
                )

                if verbose:
                    print(f"Results exported to: {export_path_md}")
                    print(f"JSON trace exported to: {export_path_json}")
                    print(f"Model log appended to: {export_path_log}")
            except Exception as e:
                print(f"[WARN] Export failed: {e}")

        # Log metrics to CSV
        try:
            metrics = RunMetrics.from_run_log(
                run_log=run_log,
                run_id=0,
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
                tokens_reasoning=result.tokens_reasoning,
                solved=result.success,
            )
            tracer = get_tracer()
            tracer.log_metrics(metrics)
            if verbose:
                print("Metrics logged to CSV")
        except Exception as e:
            print(f"[WARN] CSV logging failed: {e}")

        failure_reason = get_failure_reason(result)
        return result, failure_reason


def run_levels(
    level_configs: List[Dict[str, Any]],
    model: Optional[str] = None,
    verbose: bool = True,
    export_results: bool = True,
) -> list[tuple[str, LLMRunResult, Optional[str]]]:
    """
    Run multiple levels sequentially.

    Args:
        level_configs: List of level configurations, each containing:
            - name: Level name/identifier
            - domain_path: Path to domain PDDL file
            - problem_path: Path to problem PDDL file
            - max_steps: Maximum steps for this level (optional)
            - max_retries: Maximum retries for this level (optional)
            - max_invalid_streak: Maximum invalid action streak (optional, default: 5)
            - loop_threshold: Loop detection threshold (optional, default: 3)
            - stagnation_window: Stagnation detection window (optional, default: 10)
        model: LLM model to use (optional, uses default from config if not provided)
        verbose: Print progress for each level
        export_results: Export results to Markdown files

    Returns:
        List of tuples (level_name, LLMRunResult, failure_reason) where
        failure_reason is None if the level was solved successfully.
    """
    results = []

    for i, config in enumerate(level_configs):
        level_name = config.get("name", f"Level {i + 1}")
        domain_path = config["domain_path"]
        problem_path = config["problem_path"]
        max_steps = config.get("max_steps")
        max_retries = config.get("max_retries")
        max_invalid_streak = config.get("max_invalid_streak", 5)
        loop_threshold = config.get("loop_threshold", 3)
        stagnation_window = config.get("stagnation_window", 10)
        hint = config.get("hint")  # Level-specific strategic hint

        if verbose:
            print(f"\n{'=' * 60}")
            print(f"Running {level_name}")
            print(f"{'=' * 60}")

        runner = LLMRunner(
            domain_path=domain_path,
            problem_path=problem_path,
            max_steps=max_steps,
            max_retries=max_retries,
            model=model,
            max_invalid_streak=max_invalid_streak,
            loop_threshold=loop_threshold,
            stagnation_window=stagnation_window,
            hint=hint,
        )

        result, failure_reason = runner.run(
            verbose=verbose, export_results=export_results
        )
        results.append((level_name, result, failure_reason))

    return results
