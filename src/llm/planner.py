"""
LLM Planner using OpenRouter API with tool/function calling.
Each PDDL action is exposed as a separate tool with typed parameters.
"""

import json
import time
from dataclasses import dataclass
from typing import Optional

from openrouter import OpenRouter

from src.config import get_settings
from .prompts import (
    build_system_prompt,
    build_state_prompt,
    build_error_prompt,
    HistoryEntry,
)


@dataclass
class LLMResponse:
    raw: str
    action: Optional[str] = None
    is_done: bool = False
    is_stuck: bool = False
    stuck_reason: Optional[str] = None
    parse_error: Optional[str] = None
    tool_call_id: Optional[str] = None  # P12: propagate for role="tool" injection


def build_tools_schema(world_model=None) -> list[dict]:
    """
    Build OpenAI-compatible tools schema from available PDDL actions.

    Generates one tool per PDDL action with typed parameters, plus done/stuck.
    Actions handled automatically by the SyncEngine are excluded.
    """
    tools = []

    # Generate one tool per PDDL action from world model
    if world_model and hasattr(world_model, "action_schemas"):
        for action_name, schema in world_model.action_schemas.items():
            # Build properties from action parameters
            properties = {}
            required = []

            for param_name, param_type in schema.parameters:
                # Remove ? prefix from param names for cleaner API
                clean_name = param_name.lstrip("?")
                properties[clean_name] = {
                    "type": "string",
                    "description": f"A {param_type} object",
                }
                required.append(clean_name)

            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": action_name,
                        "description": f"Execute the {action_name} action",
                        "parameters": {
                            "type": "object",
                            "properties": properties,
                            "required": required,
                            "additionalProperties": False,
                        },
                    },
                }
            )

    # Add done tool - signal goal achieved
    tools.append(
        {
            "type": "function",
            "function": {
                "name": "done",
                "description": "Signal that the goal has been achieved. Call this ONLY when all goal predicates are satisfied in the current state.",
                "parameters": {
                    "type": "object",
                    "properties": {},
                    "required": [],
                    "additionalProperties": False,
                },
            },
        }
    )

    # Add stuck tool - signal impossible objective
    tools.append(
        {
            "type": "function",
            "function": {
                "name": "stuck",
                "description": (
                    "Use this tool ONLY when you are CERTAIN that the objective cannot be achieved. "
                    "This means you have exhausted all possible actions, explored every character, "
                    "every epoch, every item combination, and there is no remaining path to the goal. "
                    "Do NOT call this if there are untried actions or unexplored paths. "
                    "Calling this tool terminates the run immediately."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "reason": {
                            "type": "string",
                            "description": "Detailed explanation of why the goal is impossible to achieve",
                        },
                    },
                    "required": ["reason"],
                    "additionalProperties": False,
                },
            },
        }
    )

    return tools


class LLMPlanner:
    """
    LLM-based planner using OpenRouter API with tool/function calling.
    Each PDDL action is exposed as a separate tool with typed parameters.
    """

    def __init__(
        self,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        world_model=None,
        hint: Optional[str] = None,
        max_retries: Optional[int] = None,
        sync_engine=None,
    ):
        settings = get_settings()
        self.model = model or settings.open_router_model
        if not self.model:
            raise ValueError(
                "No model specified. Set OPEN_ROUTER_MODEL in .env file or pass model parameter."
            )
        self.max_tokens = settings.llm_max_tokens
        api_key = api_key or settings.open_router_api_key or None
        if not api_key:
            raise ValueError(
                "No API key specified. Set OPEN_ROUTER_API_KEY in .env file or pass api_key parameter."
            )
        self.client = OpenRouter(api_key=api_key)
        self.world_model = world_model
        self.hint = hint  # Level-specific strategic hint
        self.sync_engine = sync_engine
        self.max_retries = (
            max_retries if max_retries is not None else settings.max_retries
        )
        self.max_conversation_turns = settings.max_conversation_turns

        # Initialize conversation history with system prompt
        system_prompt = build_system_prompt(world_model, hint=hint, sync_engine=sync_engine)
        self.conversation_history: list[dict] = [
            {"role": "system", "content": system_prompt}
        ]

        # Build tools schema from PDDL actions
        self.tools = build_tools_schema(world_model)
        self.tool_names = {t["function"]["name"] for t in self.tools}

        # Token tracking
        self._last_prompt_tokens = 0
        self._last_completion_tokens = 0
        self._last_reasoning_tokens = 0
        self._total_prompt_tokens = 0
        self._total_completion_tokens = 0
        self._total_reasoning_tokens = 0

        # Effective call parameters (updated on each API call)
        self._call_params: dict = {}

    def reset(self):
        """Reset conversation history and token usage"""
        system_prompt = build_system_prompt(self.world_model, hint=self.hint, sync_engine=self.sync_engine)
        self.conversation_history = [{"role": "system", "content": system_prompt}]
        self.reset_token_usage()

    def get_action(
        self,
        state_description: str = None,
        goal_description: str = None,
        action_history: list = None,  # list[HistoryEntry] or list[str]
        last_error: str = None,
        last_raw_response: str = None,
        trigger_log: list = None,  # P8: list[TriggerLogEntry] - accumulated causal triggers
    ) -> LLMResponse:
        """
        Get next action from LLM

        Args:
            state_description: Current world state as string (optional if world_model provided)
            goal_description: Goal to achieve (optional if world_model provided)
            action_history: List of HistoryEntry (preferred) or strings (legacy)
            last_error: Error from last invalid action (if any)
            last_raw_response: Raw LLM output from last failed step (for FORMAT_FAILURE feedback)
            trigger_log: P8 - Accumulated list of TriggerLogEntry (shows last 3 in prompt)

        Returns:
            LLMResponse with parsed action or status
        """

        # Build user message
        if last_error:
            # Get the last action from history (handle both HistoryEntry and string)
            last_action = "unknown"
            if action_history:
                last_entry = action_history[-1]
                last_action = (
                    last_entry.action
                    if isinstance(last_entry, HistoryEntry)
                    else last_entry
                )
            user_message = build_error_prompt(
                action=last_action,
                error=last_error,
                raw_response=last_raw_response or "",
            )
        else:
            user_message = build_state_prompt(
                world_model=self.world_model,
                state_description=state_description,
                goal_description=goal_description,
                history=action_history,
                trigger_log=trigger_log,  # P8: Pass accumulated trigger log
            )

        # Add to conversation history
        self.conversation_history.append({"role": "user", "content": user_message})

        # Ensure system prompt is at the start
        messages = self.conversation_history.copy()
        if not messages or messages[0].get("role") != "system":
            system_prompt = build_system_prompt(self.world_model, hint=self.hint, sync_engine=self.sync_engine)
            messages.insert(0, {"role": "system", "content": system_prompt})

        # Prune to sliding window: keep system prompt + last N messages (target).
        # P12b: After slicing, orphan role="tool" or assistant(tool_calls)
        # messages may appear anywhere. Drop them so the API doesn't
        # reject the payload. Actual count may be slightly under the target.
        max_msgs = self.max_conversation_turns * 2
        if len(messages) > max_msgs + 1:  # +1 for system prompt
            messages = [messages[0]] + messages[-(max_msgs):]
            messages = self._drop_orphan_tool_messages(messages)

        # Call OpenRouter
        if not self.client:
            raise ValueError("OpenRouter client not initialized. Check API key.")

        effective_max_tokens = max(int(self.max_tokens or 0), 4096)

        request_kwargs = {
            "model": self.model,
            "messages": messages,
            "max_tokens": effective_max_tokens,
            "temperature": 0,
            "tools": self.tools,
            "tool_choice": "auto",
        }

        # Snapshot effective call parameters (exclude messages/tools payload)
        self._call_params = {
            k: v for k, v in request_kwargs.items()
            if k not in ("messages", "tools")
        }

        max_retries = max(int(self.max_retries or 0), 0)
        attempt = 0
        while True:
            try:
                response = self.client.chat.send(**request_kwargs)
                break
            except (ConnectionError, TimeoutError) as e:
                if attempt >= max_retries:
                    return LLMResponse(
                        raw="", parse_error=f"NETWORK_ERROR: {str(e)[:80]}"
                    )
                # Exponential backoff with a small cap
                delay = min(0.5 * (2**attempt), 4.0)
                time.sleep(delay)
                attempt += 1
            except Exception as e:
                # Other API errors (rate limit, auth, etc.)
                error_type = type(e).__name__
                error_msg = str(e)[:80]
                # P11: Extract rich error details from OpenRouter SDK exceptions
                status = getattr(e, "status_code", None)
                body = getattr(e, "body", None)
                # Extract the actual provider error from nested JSON
                raw_reason = None
                if body:
                    try:
                        body_obj = json.loads(body) if isinstance(body, str) else body
                        # OpenRouter wraps: {"error":{"message":...,"metadata":{"raw":"..."}}}
                        meta = body_obj.get("error", {}).get("metadata", {})
                        raw_str = meta.get("raw", "")
                        if raw_str:
                            raw_obj = json.loads(raw_str) if isinstance(raw_str, str) else raw_str
                            raw_reason = raw_obj.get("error", {}).get("message", "")
                        if not raw_reason:
                            raw_reason = body_obj.get("error", {}).get("message", "")
                    except Exception:
                        raw_reason = str(body)[:200]
                detail_parts = [f"[{error_type}]"]
                if status:
                    detail_parts.append(f"HTTP {status}")
                if raw_reason:
                    detail_parts.append(raw_reason[:200])
                else:
                    detail_parts.append(error_msg)
                detail = " ".join(detail_parts)
                return LLMResponse(
                    raw="", parse_error=f"API_ERROR: {detail}"
                )

        # Handle missing or empty response
        if not response or not hasattr(response, "choices") or not response.choices:
            return LLMResponse(raw="", parse_error="API_ERROR: no choices in response")

        choice = response.choices[0]
        message = choice.message

        # Track token usage (including reasoning/thinking tokens)
        usage = getattr(response, "usage", None)
        if usage:
            # Handle both dict and object access
            if isinstance(usage, dict):
                self._last_prompt_tokens = usage.get("prompt_tokens", 0)
                self._last_completion_tokens = usage.get("completion_tokens", 0)
                details = usage.get("completion_tokens_details") or {}
                self._last_reasoning_tokens = (
                    details.get("reasoning_tokens", 0) if isinstance(details, dict) else 0
                )
            else:
                self._last_prompt_tokens = getattr(usage, "prompt_tokens", 0)
                self._last_completion_tokens = getattr(usage, "completion_tokens", 0)
                details = getattr(usage, "completion_tokens_details", None)
                if details:
                    self._last_reasoning_tokens = (
                        details.get("reasoning_tokens", 0) if isinstance(details, dict)
                        else getattr(details, "reasoning_tokens", 0)
                    )
                else:
                    self._last_reasoning_tokens = 0
            self._total_prompt_tokens += self._last_prompt_tokens
            self._total_completion_tokens += self._last_completion_tokens
            self._total_reasoning_tokens += self._last_reasoning_tokens
        else:
            self._last_prompt_tokens = 0
            self._last_completion_tokens = 0
            self._last_reasoning_tokens = 0

        # Parse tool calls (preferred path when enabled)
        tool_calls = getattr(message, "tool_calls", None)
        if tool_calls and len(tool_calls) > 0:
            return self._parse_tool_call(tool_calls[0], message)

        # STRICT: no tool_calls => immediate failure, no coaching
        # Gemini may return empty content (HTTP 400 on next turn) or
        # parrot-loop the error message (16K+ chars of garbage in history).
        # Normalize to a short placeholder in both cases.
        assistant_message = (message.content or "").strip()
        if len(assistant_message) > 200 or not assistant_message:
            assistant_message = "(no action)"
        self.conversation_history.append(
            {"role": "assistant", "content": assistant_message}
        )
        return LLMResponse(
            raw=assistant_message,
            parse_error="FORMAT_FAILURE: NO_TOOL_CALL",
        )
      

    def _parse_tool_call(self, tool_call, message) -> LLMResponse:
        """Parse a tool call response into LLMResponse"""
        try:
            # Get function name and arguments
            function = tool_call.function
            func_name = function.name
            args_str = function.arguments

            # Parse arguments JSON
            try:
                args = json.loads(args_str)
            except json.JSONDecodeError as e:
                # Still add assistant message to history to avoid consecutive user messages
                self.conversation_history.append(
                    {
                        "role": "assistant",
                        "content": f"[Failed tool call: {func_name}({args_str[:80]})]",
                    }
                )
                return LLMResponse(
                    raw=args_str,
                    parse_error=f"TOOL_ERROR: Invalid JSON in arguments: {str(e)[:50]}",
                )

            # Validate tool name against known tools (Fix #7)
            if func_name not in self.tool_names:
                self.conversation_history.append(
                    {
                        "role": "assistant",
                        "content": f"[Unknown tool call: {func_name}]",
                    }
                )
                return LLMResponse(
                    raw=args_str,
                    parse_error=f"FORMAT_FAILURE: UNKNOWN_TOOL {func_name}",
                )

            # Add tool call to history
            self.conversation_history.append(
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": getattr(tool_call, "id", "call_1"),
                            "type": "function",
                            "function": {"name": func_name, "arguments": args_str},
                        }
                    ],
                }
            )

            # Capture tool_call_id for role="tool" injection (P12)
            tc_id = getattr(tool_call, "id", "call_1")

            # Handle done tool
            if func_name == "done":
                return LLMResponse(raw=args_str, is_done=True, tool_call_id=tc_id)

            # Handle stuck tool
            if func_name == "stuck":
                reason = args.get("reason", "")
                return LLMResponse(
                    raw=args_str,
                    is_stuck=True,
                    stuck_reason=reason or "No reason provided",
                    tool_call_id=tc_id,
                )

            # Handle PDDL action tools
            if self.world_model and func_name in self.world_model.action_schemas:
                schema = self.world_model.action_schemas[func_name]
                # Validate required args present (Fix #6)
                required_params = [p.lstrip("?") for p, _ in schema.parameters]
                missing = [p for p in required_params if p not in args]
                if missing:
                    return LLMResponse(
                        raw=args_str,
                        parse_error=f"FORMAT_FAILURE: SCHEMA_MISMATCH missing={missing}",
                        tool_call_id=tc_id,
                    )
                # Build params in correct order from schema
                params = [args[p] for p in required_params]
            else:
                # Fallback: use args values in order they appear
                params = list(args.values())

            # Build action string: action_name(param1, param2, ...)
            action_str = f"{func_name}({', '.join(str(p) for p in params)})"
            return LLMResponse(raw=args_str, action=action_str, tool_call_id=tc_id)

        except Exception as e:
            # Add placeholder to avoid consecutive user messages
            self.conversation_history.append(
                {
                    "role": "assistant",
                    "content": f"[Failed tool call: {str(e)[:80]}]",
                }
            )
            return LLMResponse(
                raw=str(tool_call),
                parse_error=f"TOOL_ERROR: {type(e).__name__}: {str(e)[:60]}",
            )
    @staticmethod
    def _drop_orphan_tool_messages(messages: list[dict]) -> list[dict]:
        """
        Scan pruned message list and drop orphan tool-call pairs.

        Matches assistant(tool_calls) with role="tool" responses by tool_call_id,
        regardless of adjacency. Drops any unmatched assistant(tool_calls) or
        orphan role="tool" messages.
        """
        # Collect all tool_call_ids that have a matching role="tool" response
        response_ids = {
            m.get("tool_call_id")
            for m in messages
            if m.get("role") == "tool" and m.get("tool_call_id")
        }
        # Collect all tool_call_ids declared by assistant messages
        request_ids = set()
        for m in messages:
            if m.get("role") == "assistant" and m.get("tool_calls"):
                for tc in m["tool_calls"]:
                    tc_id = tc.get("id")
                    if tc_id:
                        request_ids.add(tc_id)
        # A pair is complete only if both sides exist
        matched_ids = response_ids & request_ids

        out = []
        for m in messages:
            if m.get("role") == "assistant" and m.get("tool_calls"):
                # Keep if any of its tool_call ids are matched
                tc_ids = {tc.get("id") for tc in m["tool_calls"]}
                if tc_ids & matched_ids:
                    out.append(m)
                # else drop orphan assistant(tool_calls)
            elif m.get("role") == "tool":
                if m.get("tool_call_id") in matched_ids:
                    out.append(m)
                # else drop orphan tool response
            else:
                out.append(m)
        return out

    def get_token_usage(self) -> tuple[int, int, int]:
        """Get total token usage (prompt_tokens, completion_tokens, reasoning_tokens)"""
        return (self._total_prompt_tokens, self._total_completion_tokens, self._total_reasoning_tokens)

    def get_last_step_tokens(self) -> tuple[int, int, int]:
        """Get token usage for the last API call (prompt_tokens, completion_tokens, reasoning_tokens)"""
        return (self._last_prompt_tokens, self._last_completion_tokens, self._last_reasoning_tokens)

    def reset_token_usage(self):
        """Reset token usage counters"""
        self._total_prompt_tokens = 0
        self._total_completion_tokens = 0
        self._total_reasoning_tokens = 0

    def get_call_params(self) -> dict:
        """Get the effective API call parameters (max_tokens, reasoning, tool_choice, etc.)"""
        return dict(self._call_params)
