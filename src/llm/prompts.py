"""
Prompt templates for LLM planner - dynamically generated from PDDL

P3 optimizations:
- Strict output format (no invitation to "analyze")
- History with ✅/❌ status + error reason
- Triggered rules visible after each action

P5 optimizations:
- Actionable error messages with hints (see hints.py)
"""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional, Sequence, Union

# Re-export hints for convenience

if TYPE_CHECKING:
    from src.core.world_model import WorldModel


# ============================================
# History Entry (action + outcome)
# ============================================


@dataclass
class HistoryEntry:
    """Single action in history with outcome"""

    action: str
    valid: bool
    error: Optional[str] = None  # Short error if invalid
    triggered_rules: list[str] = field(default_factory=list)  # Causal rules triggered

    def format(self, index: int) -> str:
        """Format for prompt display (ASCII-safe for Windows)"""
        status = "OK" if self.valid else "FAIL"
        line = f"  {index}. [{status}] {self.action}"
        if not self.valid and self.error:
            # Truncate long errors
            short_error = (
                self.error[:50] + "..." if len(self.error) > 50 else self.error
            )
            line += f" -> {short_error}"
        if self.valid and self.triggered_rules:
            line += f" [triggered: {', '.join(self.triggered_rules)}]"
        return line


@dataclass
class TriggerLogEntry:
    """Record of causal rules triggered at a step"""

    step: int
    rules: list[str]
    added_facts: list[str]  # Facts added by these rules

    def format(self) -> str:
        """Format for prompt display"""
        rules_str = ", ".join(self.rules)
        facts_str = ", ".join(self.added_facts[:3])  # Max 3 facts for brevity
        if len(self.added_facts) > 3:
            facts_str += f" (+{len(self.added_facts) - 3} more)"
        return f"  Step {self.step}: {rules_str} -> {facts_str}"


def extract_state_description(world_model: "WorldModel") -> str:
    """
    Extract current state in a readable format, grouped by category.
    """
    state = world_model.current_state

    # Group predicates by type
    characters = []
    locations = []
    items = []
    other = []

    for pred in sorted(state.predicates):
        if pred.startswith("at "):
            characters.append(pred)
        elif pred.startswith("in "):
            items.append(pred)
        elif pred.startswith("has "):
            items.append(pred)
        elif pred.startswith("loc-in-epoch") or pred.startswith("char-in-epoch"):
            locations.append(pred)
        elif pred.startswith("active"):
            characters.insert(0, pred)  # Active first
        else:
            other.append(pred)

    sections = []

    if characters:
        sections.append("CHARACTERS:\n  " + "\n  ".join(characters))
    if items:
        sections.append("ITEMS:\n  " + "\n  ".join(items))
    if locations:
        sections.append("LOCATIONS & EPOCHS:\n  " + "\n  ".join(locations))
    if other:
        sections.append("OTHER:\n  " + "\n  ".join(other))

    return "\n\n".join(sections)


def extract_objects_description(world_model: "WorldModel") -> str:
    """
    Extract objects from problem, grouped by type.
    """
    # Group objects by type
    by_type = {}
    for obj, typ in world_model.objects.items():
        if typ not in by_type:
            by_type[typ] = []
        by_type[typ].append(obj)

    lines = []
    for typ, objs in sorted(by_type.items()):
        lines.append(f"  {typ}: {', '.join(sorted(objs))}")

    return "\n".join(lines)


def extract_goal_description(world_model: "WorldModel") -> str:
    """
    Extract goal predicates.
    """
    return "\n".join(sorted(world_model.goal))


def extract_epoch_info(world_model: "WorldModel") -> str:
    """
    Extract which character/location belongs to which epoch.
    """
    state = world_model.current_state

    epochs = {"past": [], "present": [], "future": [], "limbo": []}

    for pred in state.predicates:
        if pred.startswith("char-in-epoch"):
            parts = pred.split()
            if len(parts) >= 3:
                char, epoch = parts[1], parts[2]
                # Initialize epoch if not present (for dynamic epochs)
                if epoch not in epochs:
                    epochs[epoch] = []
                epochs[epoch].append(f"{char} (character)")
        elif pred.startswith("loc-in-epoch"):
            parts = pred.split()
            if len(parts) >= 3:
                loc, epoch = parts[1], parts[2]
                # Initialize epoch if not present (for dynamic epochs)
                if epoch not in epochs:
                    epochs[epoch] = []
                epochs[epoch].append(loc)

    lines = []
    for epoch in ["past", "present", "future", "limbo"]:
        if epochs.get(epoch):  # Use .get() to safely handle missing epochs
            lines.append(f"  {epoch.upper()}: {', '.join(sorted(epochs[epoch]))}")

    return "\n".join(lines)


def extract_causal_effects(sync_engine: object) -> str:
    """
    Extract causal effects from SyncEngine rules for prompt generation.
    Generates the CAUSAL EFFECTS section dynamically instead of hardcoding.
    Duck-typed: any object with a .rules iterable works.
    """
    rules = getattr(sync_engine, "rules", None)
    if not rules:
        return ""

    lines = []
    seen_names = set()
    for rule in rules:
        # Skip mainframe sync rules — handled in MAINFRAME SYNCHRONIZATION section
        if rule.name == "mainframe_synchronization":
            continue
        # Deduplicate by rule name (e.g. multiple triggers for same rule)
        if rule.name in seen_names:
            continue
        seen_names.add(rule.name)
        effects = ", ".join(rule.effects_add)
        conditional = " (conditional)" if rule.condition else ""
        lines.append(f"- {rule.trigger} -> {effects}{conditional}")

    return "\n".join(lines)


def extract_chronojohn_locations(world_model: "WorldModel") -> str:
    """
    Extract ChronoJohn locations.
    """
    state = world_model.current_state
    locations = []

    for pred in state.predicates:
        if pred.startswith("has-chronojohn"):
            parts = pred.split()
            if len(parts) >= 2:
                locations.append(parts[1])

    return ", ".join(sorted(locations)) if locations else "none"


def get_output_format_instructions() -> str:
    """
    Get standardized output format instructions for LLM prompts.
    Tools are self-documenting via schema.
    """
    return """OUTPUT: Call exactly ONE tool per turn.

RULES:
- Use done() only when all goal predicates are satisfied
- Use stuck(reason="...") ONLY when you are CERTAIN the objective is impossible
- stuck() terminates the run - do NOT use it if there are untried actions
- If blocked: switch character, explore other epochs, try different items
- Explore ALL options before considering stuck()"""


def build_system_prompt(
    world_model: Optional["WorldModel"] = None,
    hint: Optional[str] = None,
    sync_engine: object = None,
) -> str:
    """
    Build system prompt dynamically from PDDL domain and problem.
    Actions are provided as tools (self-documenting via schema).

    Args:
        world_model: The world model containing PDDL domain and problem
        hint: Optional level-specific strategic hint to include in the prompt
        sync_engine: Optional SyncEngine (or duck-typed object with .rules attribute)
    """

    if world_model:
        objects_section = extract_objects_description(world_model)
        epochs_section = extract_epoch_info(world_model)
        chronojohn_section = extract_chronojohn_locations(world_model)
    else:
        # Fallback if no world model
        objects_section = "(objects not available)"
        epochs_section = "(epochs not available)"
        chronojohn_section = "(not available)"

    # Generate causal effects from SyncEngine rules (no more hardcoding)
    if sync_engine:
        causal_section = extract_causal_effects(sync_engine)
    else:
        causal_section = "(causal rules not available)"

    prompt = f"""You are an Autonomous Rational Agent operating within a multi-epoch state-space.

OPERATIONAL FRAMEWORK:
You manage multiple localized agents across a temporal hierarchy (Past, Present, Future, Limbo).
State transitions are governed by strict spatial and temporal constraints.

AGENT SYNCHRONIZATION:
- Only the 'Active' agent is authorized to execute state-changing operators.
- Inter-epoch object transfer requires co-location at 'ChronoJohn' nodes.
- Epoch-specific constraints: Agents are physically bounded to their respective epochs.

FORMAL CAUSAL PROPAGATION:
1. Temporal Persistence: Operators in 'Past' modify predicates in 'Present' and 'Future'.
2. Dependency Chains: Access to locked nodes requires possession of unique key identifiers.
3. Environmental Triggers: Actions like 'plant-tree' initiate long-term state modifications.

STRATEGIC OBJECTIVE:
Maintain the goal state while minimizing failed transitions and maximizing plan efficiency.

EPOCHS AND LOCATIONS:
{epochs_section}

CHRONOJOHN LOCATIONS (can send/receive items):
{chronojohn_section}

OBJECTS IN THIS PROBLEM:
{objects_section}

RULES:
1. Only the active character can act (check "active" predicate)
2. Characters can only move to locations in their own epoch
3. To send via ChronoJohn, both sender and receiver must be at a ChronoJohn location
4. You must have an item to send/drop/use it
5. Locked locations must be unlocked with a key before picking up items inside
6. Items with "item-locked-in" require the location to be unlocked first

CAUSAL EFFECTS (actions in past affect future):
{causal_section}
"""

    # Only include mainframe section when the domain has pull-lever
    has_mainframe = (
        world_model
        and hasattr(world_model, "action_schemas")
        and "pull-lever" in world_model.action_schemas
    )
    if has_mainframe:
        prompt += """
MAINFRAME SYNCHRONIZATION:
- pull-lever at a mainframe produces lever-pulled for that mainframe
- lever-pulled is UNSTABLE: TTL = 5 valid actions, then the predicate is removed
  (only actions that succeed count; failed actions do NOT shorten the window)
- The decay window starts from the valid action immediately after the creating pull-lever
- IF lever-pulled(mainframe-past) AND lever-pulled(mainframe-present) AND lever-pulled(mainframe-future) → stabilized-mainframe
- Use unlock-with-key (not unlock) for mainframe doors with matching keys
"""

    # Add level-specific strategic hint if provided
    if hint:
        prompt += f"""
LEVEL-SPECIFIC STRATEGY:
{hint}
"""

    prompt += get_output_format_instructions()

    return prompt


def build_state_prompt(
    world_model: Optional["WorldModel"] = None,
    state_description: Optional[str] = None,
    goal_description: Optional[str] = None,
    history: Optional[Sequence[Union[HistoryEntry, str]]] = None,
    trigger_log: Optional[Sequence[TriggerLogEntry]] = None,
) -> str:
    """
    Build the user prompt with current state and goal.
    Can use world_model directly or pre-formatted strings.

    Args:
        history: List of HistoryEntry (preferred) or plain strings (legacy)
        trigger_log: Accumulated list of TriggerLogEntry (shows last 3)
    """

    if world_model:
        state_desc = extract_state_description(world_model)
        goal_desc = extract_goal_description(world_model)
    else:
        state_desc = state_description or "(state not available)"
        goal_desc = goal_description or "(goal not available)"

    prompt = f"""CURRENT STATE:
{state_desc}

GOAL:
{goal_desc}
"""

    # P8: Show recent causal triggers (last 3) for context preservation
    if trigger_log:
        recent_triggers = trigger_log[-3:]  # Last 3 triggers for token efficiency
        prompt += "\nRECENT CAUSAL TRIGGERS:\n"
        for entry in recent_triggers:
            if isinstance(entry, TriggerLogEntry):
                prompt += entry.format() + "\n"
            else:
                # Fallback for dict format
                prompt += f"  Step {entry.get('step', '?')}: {entry.get('rules', [])} -> {entry.get('added_facts', [])}\n"

    if history:
        prompt += f"\nACTIONS TAKEN ({len(history)} so far):\n"
        # Show last 10 actions to save tokens
        recent = history[-10:] if len(history) > 10 else history
        start = len(history) - len(recent) + 1

        for i, entry in enumerate(recent, start):
            if isinstance(entry, HistoryEntry):
                prompt += entry.format(i) + "\n"
            else:
                # Legacy string format
                prompt += f"  {i}. {entry}\n"

    # NOTE: output format instructions already included in system prompt,
    # no need to duplicate them here (saves tokens across benchmark runs)

    return prompt


def build_error_prompt(action: str, error: str, raw_response: str = "") -> str:
    """Build prompt after an invalid action.

    Handles two cases:
    - NO_TOOL_CALL: shows raw assistant output snippet (no stale action reference)
    - Everything else (precondition, type, unknown_tool, etc.): shows action + error
    """
    if "NO_TOOL_CALL" in error:
        return "[SYSTEM] No tool call detected. Respond with exactly one tool call now."

    return f"""INVALID ACTION.
Action: {action}
Error: {error}

Call a different tool with corrected parameters.
Do NOT repeat the same invalid action."""
