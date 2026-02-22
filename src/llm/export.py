"""
Export utilities for LLM run results
"""

import json
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from src.core.scoring import RunMetrics

if TYPE_CHECKING:
    from .runner import LLMRunResult


def _tool_to_signature(tool: dict) -> str:
    """
    Convert an OpenAI-compatible tool schema into a compact signature:
    `name(param1, param2, ...)`.
    """
    if not isinstance(tool, dict):
        return ""

    fn = tool.get("function", {})
    if not isinstance(fn, dict):
        fn = {}

    name = fn.get("name") or tool.get("name") or ""
    if not name:
        return ""

    params = fn.get("parameters", {})
    if not isinstance(params, dict):
        params = {}

    props = params.get("properties", {})
    if not isinstance(props, dict):
        props = {}

    required = params.get("required", [])
    if not isinstance(required, list):
        required = []

    ordered: list[str] = [str(p) for p in required]
    for k in props.keys():
        if k not in ordered:
            ordered.append(str(k))

    return f"{name}({', '.join(ordered)})"


def format_metrics_markdown(metrics: RunMetrics) -> str:
    """Format RunMetrics as a markdown section"""
    lines = [
        "## Run Metrics",
        "",
        "### Outcome",
        f"- **Solved**: {metrics.solved}",
        f"- **Stop Reason**: {metrics.stop_reason.name if metrics.stop_reason else 'N/A'}",
        "",
        "### Step Counts",
        f"- **Total Steps**: {metrics.total_steps}",
        f"- **Tool calls**: {metrics.tool_calls_ok}/{metrics.tool_calls_total}"
        f" ({metrics.tool_call_validity_rate:.0%})"
        f" | **World actions**: {metrics.world_valid_steps}/{metrics.tool_calls_ok}"
        f" ({metrics.world_action_accuracy:.0%})",
        f"- **World Valid Steps**: {metrics.world_valid_steps}",
        f"- **World Invalid Steps**: {metrics.world_invalid_steps}",
        "",
    ]

    # Steps-to-solve metrics (only if solved)
    if metrics.solved and metrics.steps_to_solve_total is not None:
        lines.extend(
            [
                "### Steps to Solve",
                f"- **Total Steps to Solve**: {metrics.steps_to_solve_total}",
                f"- **Plan Length** (valid only): {metrics.plan_length}",
                f"- **Error Overhead**: {metrics.error_overhead}",
                f"- **Overhead Ratio**: {metrics.overhead_ratio:.2f}x"
                if metrics.overhead_ratio
                else "- **Overhead Ratio**: N/A",
                "",
            ]
        )

    # Error analysis
    lines.extend(
        [
            "### Error Analysis",
            f"- **Tool Call Validity Rate**: {metrics.tool_call_validity_rate:.1%}",
            f"- **World Action Accuracy**: {metrics.world_action_accuracy:.1%}",
            f"- **Invalid Rate**: {metrics.invalid_rate:.1%}",
            f"- **Max Invalid Streak**: {metrics.max_invalid_streak}",
            f"- **Format Errors**: {metrics.format_errors}",
            f"- **Precondition Errors**: {metrics.precondition_errors}",
            f"- **API Errors**: {getattr(metrics, 'api_errors', 0)}",
            f"- **Control Signals**: {metrics.control_signals}",
            "",
        ]
    )

    # Recovery analysis
    lines.extend(
        [
            "### Recovery Analysis",
            f"- **Recovery Rate**: {metrics.recovery_rate:.1%}",
            f"- **Recovered Streaks**: {metrics.recovered_streaks}",
            f"- **Total Invalid Streaks**: {metrics.total_invalid_streaks}",
            "",
        ]
    )

    # Milestone progress
    lines.extend(
        [
            "### Milestone Progress",
            f"- **Milestones Reached**: {metrics.milestones_reached} / {metrics.milestones_total}",
            f"- **Milestone Progress**: {metrics.milestone_progress:.1%}",
            f"- **Causal Efficiency**: {metrics.causal_efficiency:.2f} milestones/valid_step",
        ]
    )
    if metrics.milestones_list:
        lines.append(f"- **Milestones**: {', '.join(metrics.milestones_list)}")
    lines.append("")

    # State analysis
    lines.extend(
        [
            "### State Analysis",
            f"- **Unique States**: {metrics.unique_states}",
            f"- **Loop Detected**: {metrics.loop_detected}",
            f"- **Stagnation Stop**: {metrics.stagnation_stop}",
            "",
        ]
    )

    # Resources
    lines.extend(
        [
            "### Resources",
            f"- **Total Time**: {metrics.total_time:.2f}s",
            f"- **Tokens In**: {metrics.tokens_in:,}",
            f"- **Tokens Out**: {metrics.tokens_out:,}",
            f"- **Tokens Reasoning**: {getattr(metrics, 'tokens_reasoning', 0):,}",
            "",
        ]
    )

    return "\n".join(lines)


def export_to_markdown(
    result: "LLMRunResult",
    problem_path: str,
    metrics: Optional[RunMetrics] = None,
    system_prompt: Optional[str] = None,
    first_user_prompt: Optional[str] = None,
    hint: Optional[str] = None,
    tools: Optional[list[dict]] = None,
    call_params: Optional[dict] = None,
) -> Path:
    """
    Export LLM run results to a Markdown file in results/ directory.

    Args:
        result: LLMRunResult to export
        problem_path: Path to the problem file
        metrics: Optional pre-computed metrics
        system_prompt: The system prompt used for this run (for traceability)
        first_user_prompt: The first user prompt sent to the LLM
        hint: Level-specific strategic hint if provided
        tools: Optional OpenAI-compatible tools schema used for this run (exported as signatures)

    Returns:
        Path to the created Markdown file
    """
    # Write to results/raw/{model}/ for proper git tracking
    model_short = result.model.split("/")[-1]
    results_dir = Path("results") / "raw" / model_short
    results_dir.mkdir(parents=True, exist_ok=True)

    # Generate filename: provider_model_problem_date_timestamp.md
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    safe_model = result.model.replace("/", "_").replace(":", "_")
    filename = f"{safe_model}_{result.problem_name}_{timestamp}.md"
    filepath = results_dir / filename

    # Calculate relative timestamps (time since start)
    relative_timestamps = []
    for step in result.steps:
        relative_time = step.timestamp - result.start_time
        relative_timestamps.append(relative_time)

    # Build Markdown content
    # Compute tool call / world action summary for the header
    _metrics_tmp = None
    if result.run_log is not None:
        _metrics_tmp = RunMetrics.from_run_log(
            run_log=result.run_log,
            run_id=0,
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            tokens_reasoning=getattr(result, 'tokens_reasoning', 0),
            solved=result.success,
        )
    _tc_line = ""
    if _metrics_tmp:
        _tc_line = (
            f"- **Tool calls**: {_metrics_tmp.tool_calls_ok}/{_metrics_tmp.tool_calls_total}"
            f" ({_metrics_tmp.tool_call_validity_rate:.0%})"
            f" | **World actions**: {_metrics_tmp.world_valid_steps}/{_metrics_tmp.tool_calls_ok}"
            f" ({_metrics_tmp.world_action_accuracy:.0%})\n"
        )

    md_content = f"""# LLM Planning Results

## Execution Summary

- **Model**: `{result.model}`
- **Problem**: `{result.problem_name}`
- **Date**: {date_str}
- **Status**: {"SUCCESS" if result.success else "FAILED"}
- **Total Time**: {result.total_time:.2f}s
{_tc_line}- **Total Steps**: {len(result.steps)}

"""

    # Show API call parameters (temperature, tool_choice, etc.)
    if call_params:
        params_display = ", ".join(
            f"{k}={v}" for k, v in sorted(call_params.items())
            if k != "model"  # already shown above
        )
        md_content += f"**Call Params**: `{params_display}`\n\n"

    if result.stuck_reason:
        md_content += f"**Stuck Reason**: {result.stuck_reason}\n\n"

    # Add hint section if provided
    if hint:
        md_content += f"""## Level-Specific Hint

```
{hint}
```

"""

    # Add system prompt section for traceability
    if system_prompt:
        md_content += f"""## System Prompt

<details>
<summary>Click to expand system prompt</summary>

```
{system_prompt}
```

</details>

"""

    # Add tools section (function calling) for traceability (signatures only)
    if tools is not None:
        tool_sigs = sorted([s for s in (_tool_to_signature(t) for t in tools) if s])

        md_content += "## Available Tools\n\n"
        if tool_sigs:
            md_content += "\n".join([f"- `{sig}`" for sig in tool_sigs]) + "\n\n"
        else:
            md_content += "- *(none)*\n\n"

    # Add first user prompt section for traceability
    if first_user_prompt:
        md_content += f"""## First User Prompt

<details>
<summary>Click to expand first user prompt</summary>

```
{first_user_prompt}
```

</details>

"""

    # Extract goal from problem file
    goal_text = "N/A"
    if Path(problem_path).exists():
        try:
            problem_content = Path(problem_path).read_text()
            if "(:goal" in problem_content:
                # Extract goal section (handle nested parentheses)
                start_idx = problem_content.find("(:goal")
                if start_idx != -1:
                    # Find the matching closing parenthesis
                    depth = 0
                    in_goal = False
                    goal_start = start_idx + len("(:goal")
                    goal_end = goal_start

                    for i, char in enumerate(problem_content[goal_start:], goal_start):
                        if char == "(":
                            depth += 1
                            in_goal = True
                        elif char == ")":
                            if depth == 0 and in_goal:
                                goal_end = i
                                break
                            depth -= 1

                    goal_text = problem_content[goal_start:goal_end].strip()
        except Exception:
            goal_text = "Could not extract goal"

    md_content += f"""## Goal

```
{goal_text}
```

## Action Timeline

| Step | Action | Status | Error | Triggered | Time (s) | Tokens |
|------|--------|--------|-------|-----------|----------|--------|
"""

    for i, (step, rel_time) in enumerate(zip(result.steps, relative_timestamps), 1):
        status = "OK" if step.valid else "FAIL"
        if step.goal_reached:
            status += " GOAL"

        time_diff = rel_time - (relative_timestamps[i - 2] if i > 1 else 0)

        # Truncate error for table display
        error_str = ""
        if not step.valid and step.error:
            error_str = step.error[:40] + "..." if len(step.error) > 40 else step.error

        # Show triggered rules (causal propagation) - safe accessor for backward compat
        rules = getattr(step, "triggered_rules", []) or []
        triggered_str = ", ".join(rules)

        # Per-step token usage
        step_tokens_in = getattr(step, "tokens_in", 0)
        step_tokens_out = getattr(step, "tokens_out", 0)
        tokens_str = (
            f"{step_tokens_in}/{step_tokens_out}"
            if step_tokens_in or step_tokens_out
            else "—"
        )

        md_content += f"| {i} | `{step.action}` | {status} | {error_str} | {triggered_str} | {time_diff:.2f} | {tokens_str} |\n"

    md_content += f"""
## Final State

```
{result.final_state or "N/A"}
```

## Statistics

- **Average time per action**: {result.total_time / max(len(result.steps), 1):.2f}s
- **Success rate**: {(result.valid_actions / max(result.total_actions, 1) * 100):.1f}%
- **Actions per second**: {len(result.steps) / max(result.total_time, 0.001):.2f}
- **Tokens**: {result.tokens_in:,} in / {result.tokens_out:,} out / {getattr(result, 'tokens_reasoning', 0):,} reasoning ({result.tokens_in + result.tokens_out:,} total)

"""

    # Add RunMetrics section if available
    if metrics is not None:
        md_content += format_metrics_markdown(metrics) + "\n"
    elif result.run_log is not None:
        # Compute metrics from run_log
        computed_metrics = RunMetrics.from_run_log(
            run_log=result.run_log,
            run_id=0,
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            tokens_reasoning=getattr(result, 'tokens_reasoning', 0),
            solved=result.success,
        )
        md_content += format_metrics_markdown(computed_metrics) + "\n"

    # Add error sections if there are any
    if result.parse_errors:
        md_content += """## Parse Errors (LLM Response Issues)

The following errors occurred when parsing LLM responses:

"""
        for error in result.parse_errors:
            md_content += f"- {error}\n"
        md_content += "\n"

    if result.action_errors:
        md_content += """## Action Execution Errors (Tool Misuse)

The following errors occurred when executing actions (wrong parameters, etc.):

"""
        for error in result.action_errors:
            md_content += f"- {error}\n"
        md_content += "\n"

    md_content += f"""---
*Generated on {date_str}*
"""

    # Write to file
    filepath.write_text(md_content, encoding="utf-8")

    return filepath


def export_to_json(
    result: "LLMRunResult",
    problem_path: str,
    metrics: Optional[RunMetrics] = None,
    system_prompt: Optional[str] = None,
    first_user_prompt: Optional[str] = None,
    hint: Optional[str] = None,
    conversation_history: Optional[list] = None,
    tools: Optional[list[dict]] = None,
    call_params: Optional[dict] = None,
) -> Path:
    """
    Export LLM run results to a JSON file for complete traceability.

    Args:
        result: LLMRunResult to export
        problem_path: Path to the problem file
        metrics: Optional pre-computed metrics
        system_prompt: The system prompt used for this run
        first_user_prompt: The first user prompt sent to the LLM
        hint: Level-specific strategic hint if provided
        conversation_history: Full conversation history (list of {role, content} dicts)
        tools: Optional OpenAI-compatible tools schema used for this run (exported as signatures)
        call_params: Effective API call parameters (max_tokens, reasoning, tool_choice, etc.)

    Returns:
        Path to the created JSON file
    """
    # Write to results/raw/{model}/ for proper git tracking
    model_short = result.model.split("/")[-1]
    results_dir = Path("results") / "raw" / model_short
    results_dir.mkdir(parents=True, exist_ok=True)

    # Generate filename: provider_model_problem_date_timestamp.json
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_model = result.model.replace("/", "_").replace(":", "_")
    filename = f"{safe_model}_{result.problem_name}_{timestamp}.json"
    filepath = results_dir / filename

    # Build steps data with per-step token usage
    steps_data = []
    for i, step in enumerate(result.steps, 1):
        step_dict = {
            "step_num": i,
            "action": step.action,
            "valid": step.valid,
            "timestamp": step.timestamp,
            "relative_time": step.timestamp - result.start_time,
            "error": step.error,
            "goal_reached": step.goal_reached,
            "parse_error": step.parse_error,
            "action_error": step.action_error,
            "triggered_rules": step.triggered_rules,
            "tokens_in": getattr(step, "tokens_in", 0),
            "tokens_out": getattr(step, "tokens_out", 0),
            "tokens_reasoning": getattr(step, "tokens_reasoning", 0),
        }
        steps_data.append(step_dict)

    # Build metrics data if available
    metrics_data = None
    if metrics is not None:
        metrics_data = metrics.to_dict()
    elif result.run_log is not None:
        computed_metrics = RunMetrics.from_run_log(
            run_log=result.run_log,
            run_id=0,
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            tokens_reasoning=getattr(result, 'tokens_reasoning', 0),
            solved=result.success,
        )
        metrics_data = computed_metrics.to_dict()

    # Extract goal from problem file
    goal_text = None
    if Path(problem_path).exists():
        try:
            problem_content = Path(problem_path).read_text()
            if "(:goal" in problem_content:
                start_idx = problem_content.find("(:goal")
                if start_idx != -1:
                    depth = 0
                    in_goal = False
                    goal_start = start_idx + len("(:goal")
                    goal_end = goal_start
                    for i, char in enumerate(problem_content[goal_start:], goal_start):
                        if char == "(":
                            depth += 1
                            in_goal = True
                        elif char == ")":
                            if depth == 0 and in_goal:
                                goal_end = i
                                break
                            depth -= 1
                    goal_text = problem_content[goal_start:goal_end].strip()
        except Exception:
            goal_text = None

    # Build complete JSON structure
    json_data = {
        "meta": {
            "export_timestamp": datetime.now().isoformat(),
            "export_version": "1.0",
        },
        "execution": {
            "model": result.model,
            "problem_name": result.problem_name,
            "problem_path": str(problem_path),
            "start_time": result.start_time,
            "end_time": result.end_time,
            "total_time": result.total_time,
            "success": result.success,
            "stop_reason": result.stop_reason.name if result.stop_reason else None,
            "stuck_reason": result.stuck_reason,
            "call_params": call_params or {},
        },
        "statistics": {
            "total_steps": len(result.steps),
            "world_valid_steps": result.valid_actions,
            "world_invalid_steps": result.invalid_actions,
            "total_tokens_in": result.tokens_in,
            "total_tokens_out": result.tokens_out,
            "total_tokens_reasoning": getattr(result, "tokens_reasoning", 0),
            "total_tokens": result.tokens_in + result.tokens_out,
        },
        "goal": goal_text,
        "hint": hint,
        "prompts": {
            "system_prompt": system_prompt,
            "first_user_prompt": first_user_prompt,
            "tools": (
                sorted([s for s in (_tool_to_signature(t) for t in (tools or [])) if s])
                if tools is not None
                else None
            ),
        },
        "steps": steps_data,
        "final_state": result.final_state,
        "errors": {
            "parse_errors": result.parse_errors,
            "action_errors": result.action_errors,
        },
        "metrics": metrics_data,
        "conversation_history": conversation_history or [],
    }

    # Write JSON file
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(json_data, f, indent=2, ensure_ascii=False)

    return filepath


def export_to_model_log(
    result: "LLMRunResult",
    problem_path: str,
    conversation_history: Optional[list] = None,
) -> Path:
    """
    Append one JSONL record to a per-model log file in results/logs/.

    Each model gets its own file. Records accumulate across runs, ordered by date.

    Args:
        result: LLMRunResult to log
        problem_path: Path to the problem file
        conversation_history: Full conversation history (raw messages)

    Returns:
        Path to the model log file
    """
    logs_dir = Path("results/logs")
    logs_dir.mkdir(parents=True, exist_ok=True)

    safe_model = result.model.replace("/", "_").replace(":", "_")
    filepath = logs_dir / f"{safe_model}.jsonl"

    # Build per-step data
    steps_data = []
    for i, step in enumerate(result.steps, 1):
        steps_data.append({
            "step": i,
            "action": step.action,
            "raw": getattr(step, "raw_llm_response", None) or step.action,
            "valid": step.valid,
            "error": step.error,
            "triggered_rules": getattr(step, "triggered_rules", []) or [],
            "tokens_in": getattr(step, "tokens_in", 0),
            "tokens_out": getattr(step, "tokens_out", 0),
            "tokens_reasoning": getattr(step, "tokens_reasoning", 0),
        })

    record = {
        "timestamp": datetime.now().isoformat(),
        "model": result.model,
        "problem": result.problem_name,
        "solved": result.success,
        "stop_reason": result.stop_reason.name if result.stop_reason else None,
        "total_time": round(result.total_time, 3),
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
        "tokens_reasoning": getattr(result, "tokens_reasoning", 0),
        "steps": steps_data,
        "conversation_history": conversation_history or [],
    }

    with open(filepath, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    return filepath
