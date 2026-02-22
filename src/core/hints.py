"""
Precondition Hints - Actionable error messages for LLM feedback

P5 optimizations: actionable error messages with hints
"""

# Map predicate patterns to action suggestions
PRECONDITION_HINTS = {
    "has": "-> Execute acquisition schema: pick-up or receive-via-chronojohn",
    "in": "-> Modify object coordinates: drop or send-via-chronojohn",
    "at": "-> Execute spatial transition: move",
    "active": "-> Shift control focus: switch-character",
    "unlocked": "-> Satisfy access requirements: unlock, unlock-vault, or unlock-with-key",
    "item-locked-in": "-> Resolve containment dependency: parent location must be unlocked",
    "tree-exists": "-> Invoke temporal causality: execute plant-tree in 'past' epoch",
    "tree-planted": "-> Execute botanical seeding: plant-tree",
    "has-chronojohn": "-> Geographic constraint: agent must occupy a ChronoJohn node",
    # Level 06+ Mainframe synchronization
    "lever-pulled": "-> Execute mainframe activation: pull-lever (requires unlocked mainframe)",
    "is-mainframe-node": "-> Constraint: location must be a designated mainframe node",
    "stabilized-mainframe": "-> Auto-triggered by SyncEngine when all three levers are pulled",
    "unlocks": "-> Key-lock mapping: use unlock-with-key with matching key",
}


def suggest_action_for_precondition(predicate_str: str) -> str:
    """
    Suggest an action to satisfy a missing precondition.
    Returns hint string like '-> use pick-up' or empty string if no suggestion.
    """
    parts = predicate_str.split()
    if not parts:
        return ""

    pred_name = parts[0]
    return PRECONDITION_HINTS.get(pred_name, "")
