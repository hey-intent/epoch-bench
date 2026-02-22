"""
Manual Solutions for all PDDL levels

This module contains the optimal (minimum step) solutions for each level
and verifies they can be executed successfully.

Optimal step counts:
- Level 01: 4 steps
- Level 02: 3 steps
- Level 03: 8 steps
- Level 04: 10 steps
- Level 05: 18 steps
- Level 06: 23 steps
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.core.world_model import WorldModel
from src.core.sync_engine import SyncEngine, TemporalWorldModel


# =============================================================================
# OPTIMAL SOLUTIONS
# =============================================================================

SOLUTIONS = {
    "level_01": {
        "name": "Level 01 - Hello ChronoJohn",
        "domain": "pddl/domain.pddl",
        "problem": "pddl/problems/level_01_chronojohn.pddl",
        "optimal_steps": 4,
        "max_steps_config": 15,
        "goal": "has laverne hammer",
        "path": [
            # Hoagie gets hammer from garden and sends to Laverne
            "move(hoagie, bathroom-past, garden-past, past)",
            "pick-up(hoagie, hammer, garden-past, past)",
            "move(hoagie, garden-past, bathroom-past, past)",
            "send-via-chronojohn(hoagie, laverne, hammer, bathroom-past, bathroom-future)",
        ],
    },
    "level_02": {
        "name": "Level 02 - The Tree",
        "domain": "pddl/domain.pddl",
        "problem": "pddl/problems/level_02_tree.pddl",
        "optimal_steps": 3,
        "max_steps_config": 20,
        "goal": "tree-exists future",
        "path": [
            # Hoagie plants sapling -> causal propagation creates tree in future
            "move(hoagie, bathroom-past, garden-past, past)",
            "pick-up(hoagie, sapling, garden-past, past)",
            "plant-tree(hoagie, sapling, garden-past)",
        ],
    },
    "level_03": {
        "name": "Level 03 - The Carved Code",
        "domain": "pddl/domain.pddl",
        "problem": "pddl/problems/level_03_code.pddl",
        "optimal_steps": 8,
        "max_steps_config": 25,
        "goal": "stone-readable future",
        "path": [
            # Bernard gets paper (with code) and sends to Hoagie
            "move(bernard, bathroom-present, library-present, present)",
            "pick-up(bernard, paper, library-present, present)",
            "move(bernard, library-present, bathroom-present, present)",
            "send-via-chronojohn(bernard, hoagie, paper, bathroom-present, bathroom-past)",
            # Hoagie gets stone and carves code -> propagates to future
            "switch-character(bernard, hoagie)",
            "move(hoagie, bathroom-past, workshop-past, past)",
            "pick-up(hoagie, stone, workshop-past, past)",
            "carve-code(hoagie, paper, stone)",
        ],
    },
    "level_04": {
        "name": "Level 04 - The Vault",
        "domain": "pddl/domain.pddl",
        "problem": "pddl/problems/level_04_prison.pddl",
        "optimal_steps": 10,
        "max_steps_config": 30,
        "goal": "has laverne golden-key",
        "path": [
            # Bernard gets vault-key from museum and sends to Hoagie
            "move(bernard, bathroom-present, museum-present, present)",
            "pick-up(bernard, vault-key, museum-present, present)",
            "move(bernard, museum-present, bathroom-present, present)",
            "send-via-chronojohn(bernard, hoagie, vault-key, bathroom-present, bathroom-past)",
            # Hoagie unlocks vault, gets golden-key, sends to Laverne
            "switch-character(bernard, hoagie)",
            "move(hoagie, bathroom-past, vault-past, past)",
            "unlock(hoagie, vault-key, vault-past, past)",
            "pick-up-from-locked(hoagie, golden-key, vault-past, past)",
            "move(hoagie, vault-past, bathroom-past, past)",
            "send-via-chronojohn(hoagie, laverne, golden-key, bathroom-past, bathroom-future)",
        ],
    },
    "level_05": {
        "name": "Level 05 - The Constitutional Vacuum",
        "domain": "pddl/domain.pddl",
        "problem": "pddl/problems/level_05_vacuum.pddl",
        "optimal_steps": 18,
        "max_steps_config": 40,
        "goal": "amendment-in-constitution",
        "path": [
            # Phase 1: Hoagie plants tree -> unlocks park-future (4 steps)
            "move(hoagie, bathroom-past, garden-past, past)",
            "pick-up(hoagie, sapling, garden-past, past)",
            "plant-tree(hoagie, sapling, garden-past)",
            "move(hoagie, garden-past, bathroom-past, past)",  # Return to ChronoJohn
            # Phase 2: Laverne gets safe-key from park, sends to Bernard (5 steps)
            "switch-character(hoagie, laverne)",
            "move(laverne, bathroom-future, park-future, future)",
            "pick-up(laverne, safe-key, park-future, future)",
            "move(laverne, park-future, bathroom-future, future)",
            "send-via-chronojohn(laverne, bernard, safe-key, bathroom-future, bathroom-present)",
            # Phase 3: Bernard unlocks office, gets document, sends to Hoagie (6 steps)
            "switch-character(laverne, bernard)",
            "move(bernard, bathroom-present, office-present, present)",
            "unlock(bernard, safe-key, office-present, present)",
            "pick-up-from-locked(bernard, document, office-present, present)",
            "move(bernard, office-present, bathroom-present, present)",
            "send-via-chronojohn(bernard, hoagie, document, bathroom-present, bathroom-past)",
            # Phase 4: Hoagie convinces founder -> amendment ratified (3 steps)
            "switch-character(bernard, hoagie)",
            "move(hoagie, bathroom-past, congress-past, past)",
            "convince-founder(hoagie, document, congress-past)",
        ],
    },
    "level_06": {
        "name": "Level 06 - The Three Body Problem",
        "domain": "pddl/domain-v2.pddl",
        "problem": "pddl/problems/level_06_three_body.pddl",
        "optimal_steps": 23,
        "max_steps_config": 50,
        "goal": "stabilized-mainframe",
        "path": [
            # Phase 1: Move everyone to ChronoJohn bathrooms (5 steps)
            "move(bernard, office-present, bathroom-present, present)",
            "switch-character(bernard, hoagie)",
            "move(hoagie, garden-past, bathroom-past, past)",
            "switch-character(hoagie, laverne)",
            "move(laverne, park-future, bathroom-future, future)",
            # Phase 2: Carousel key rotation (5 steps)
            # Laverne sends immediately (already active), saving 1 switch
            # Initial: hoagie=key-future, bernard=key-past, laverne=key-present
            # Target:  hoagie=key-past,   bernard=key-present, laverne=key-future
            "send-via-chronojohn(laverne, bernard, key-present, bathroom-future, bathroom-present)",
            "switch-character(laverne, hoagie)",
            "send-via-chronojohn(hoagie, laverne, key-future, bathroom-past, bathroom-future)",
            "switch-character(hoagie, bernard)",
            "send-via-chronojohn(bernard, hoagie, key-past, bathroom-present, bathroom-past)",
            # Phase 3: Unlock + move to mainframes (8 steps)
            # Bernard already active from carousel, unlocks first (saving 1 switch)
            "unlock-with-key(bernard, key-present, bathroom-present, mainframe-present, present)",
            "move(bernard, bathroom-present, mainframe-present, present)",
            "switch-character(bernard, hoagie)",
            "unlock-with-key(hoagie, key-past, bathroom-past, mainframe-past, past)",
            "move(hoagie, bathroom-past, mainframe-past, past)",
            "switch-character(hoagie, laverne)",
            "unlock-with-key(laverne, key-future, bathroom-future, mainframe-future, future)",
            "move(laverne, bathroom-future, mainframe-future, future)",
            # Phase 4: Pull levers within decay window (5 steps, zero margin)
            # TTL=5: first lever survives exactly 4 subsequent actions (3rd pull at action +4)
            "pull-lever(laverne, mainframe-future, future)",
            "switch-character(laverne, hoagie)",
            "pull-lever(hoagie, mainframe-past, past)",
            "switch-character(hoagie, bernard)",
            "pull-lever(bernard, mainframe-present, present)",
            # -> SyncEngine fires: all 3 levers active -> stabilized-mainframe
        ],
    },
}


# =============================================================================
# TEST FUNCTIONS
# =============================================================================


def run_solution(level_key: str, verbose: bool = True) -> tuple[bool, int]:
    """
    Execute a solution and verify goal is reached.

    Returns:
        (success, steps_taken)
    """
    sol = SOLUTIONS[level_key]

    if verbose:
        print(f"\n{'=' * 60}")
        print(f"{sol['name']}")
        print(f"{'=' * 60}")
        print(f"Goal: {sol['goal']}")
        print(f"Optimal steps: {sol['optimal_steps']}")
        print(f"Max steps (config): {sol['max_steps_config']}")

    # Use TemporalWorldModel for levels that need causal propagation
    base_world = WorldModel(sol["domain"], sol["problem"])

    world = TemporalWorldModel(base_world, SyncEngine())

    if verbose:
        print(f"\nExecuting {len(sol['path'])} steps...")

    for i, action in enumerate(sol["path"], 1):
        result = world.step(action)

        if not result.valid:
            if verbose:
                print(f"  [{i:2d}] FAIL: {action}")
                print(f"       Error: {result.error}")
            return False, i

        triggered = f" -> {result.triggered_rules}" if result.triggered_rules else ""

        if verbose:
            print(f"  [{i:2d}] OK: {action}{triggered}")

        if result.goal_reached:
            if verbose:
                print(f"\n  [GOAL REACHED at step {i}]")
            return True, i

        # Check for decay
        if hasattr(result, "decay_occurred") and result.decay_occurred:
            if verbose:
                print(f"\n  [DECAY FAILURE at step {i}]")
            return False, i

    # Check final goal state
    if world.is_goal_reached():
        if verbose:
            print(f"\n  [GOAL REACHED at step {len(sol['path'])}]")
        return True, len(sol["path"])

    if verbose:
        print(f"\n  [GOAL NOT REACHED after {len(sol['path'])} steps]")
    return False, len(sol["path"])


def verify_all_solutions(verbose: bool = True) -> dict:
    """
    Run all solutions and verify they work.

    Returns:
        Dict with results for each level
    """
    results = {}

    print("\n" + "=" * 60)
    print("MANUAL SOLUTIONS VERIFICATION")
    print("=" * 60)

    for level_key in sorted(SOLUTIONS.keys()):
        sol = SOLUTIONS[level_key]
        success, steps = run_solution(level_key, verbose=verbose)

        results[level_key] = {
            "success": success,
            "steps_taken": steps,
            "optimal_steps": sol["optimal_steps"],
            "max_steps_config": sol["max_steps_config"],
            "matches_optimal": steps == sol["optimal_steps"],
        }

    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"{'Level':<40} {'Status':<10} {'Steps':<10} {'Optimal':<10} {'Max Config':<10}")
    print("-" * 80)

    all_pass = True
    for level_key in sorted(results.keys()):
        r = results[level_key]
        sol = SOLUTIONS[level_key]
        status = "PASS" if r["success"] else "FAIL"
        if not r["success"]:
            all_pass = False
        print(
            f"{sol['name']:<40} {status:<10} {r['steps_taken']:<10} {r['optimal_steps']:<10} {r['max_steps_config']:<10}"
        )

    print("-" * 80)
    print(f"\nAll solutions valid: {'YES' if all_pass else 'NO'}")

    return results


def compare_with_config():
    """Compare solution lengths with LEVEL_CONFIG max_steps"""

    print("\n" + "=" * 60)
    print("SOLUTION vs CONFIG COMPARISON")
    print("=" * 60)
    print(f"{'Level':<40} {'Optimal':<10} {'Max Config':<12} {'Headroom':<10}")
    print("-" * 72)

    for level_key, sol in sorted(SOLUTIONS.items()):
        # Find matching config
        config_max = sol["max_steps_config"]
        headroom = config_max - sol["optimal_steps"]
        ratio = sol["optimal_steps"] / config_max if config_max > 0 else 0

        print(
            f"{sol['name']:<40} {sol['optimal_steps']:<10} {config_max:<12} {headroom:<10} ({ratio:.0%})"
        )

    print("-" * 72)


if __name__ == "__main__":
    results = verify_all_solutions(verbose=True)
    compare_with_config()

    # Exit with appropriate code
    all_pass = all(r["success"] for r in results.values())
    sys.exit(0 if all_pass else 1)
