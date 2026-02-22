"""
Test the core world model and sync engine
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.core.world_model import WorldModel, Action
from src.core.sync_engine import SyncEngine, TemporalWorldModel


def test_parse_domain_and_problem():
    """Test that we can parse PDDL files"""
    print("=" * 50)
    print("TEST: Parse domain and problem")
    print("=" * 50)
    
    wm = WorldModel(
        domain_path="pddl/domain.pddl",
        problem_path="pddl/problems/level_01_chronojohn.pddl"
    )
    
    print(f"\n-> Parsed domain: {wm.domain_path}")
    print(f"-> Parsed problem: {wm.problem_path}")
    print(f"\nActions disponibles: {wm.get_available_actions()}")
    print(f"\nÉtat initial:\n{wm.get_state_description()}")
    print(f"\nObjectif:\n{wm.get_goal_description()}")
    print(f"\nGoal reached? {wm.is_goal_reached()}")


def test_action_parsing():
    """Test action string parsing"""
    print("\n" + "=" * 50)
    print("TEST: Action parsing")
    print("=" * 50)
    
    test_cases = [
        "move(hoagie, bathroom-past, garden-past, past)",
        "pick-up(hoagie, hammer, garden-past, past)",
        "send-via-chronojohn(hoagie, laverne, hammer, bathroom-past, bathroom-future)",
    ]
    
    for action_str in test_cases:
        action = Action.from_string(action_str)
        print(f"\n  Input:  {action_str}")
        print(f"  Parsed: {action.name}({', '.join(action.parameters)})")


def test_execute_plan():
    """Test executing the full solution for level 1"""
    print("\n" + "=" * 50)
    print("TEST: Execute plan for Level 1")
    print("=" * 50)
    
    wm = WorldModel(
        domain_path="pddl/domain.pddl",
        problem_path="pddl/problems/level_01_chronojohn.pddl"
    )
    
    plan = [
        "move(hoagie, bathroom-past, garden-past, past)",
        "pick-up(hoagie, hammer, garden-past, past)",
        "move(hoagie, garden-past, bathroom-past, past)",
        "send-via-chronojohn(hoagie, laverne, hammer, bathroom-past, bathroom-future)",
    ]
    
    print(f"\nPlan à exécuter ({len(plan)} actions):")
    for i, action in enumerate(plan, 1):
        print(f"  {i}. {action}")
    
    print("\nExécution:")
    for i, action_str in enumerate(plan, 1):
        result = wm.step(action_str)
        
        if result.valid:
            status = "->"
            detail = "goal reached!" if result.goal_reached else "ok"
        else:
            status = "X"
            detail = result.error
        
        print(f"  {i}. {status} {action_str}")
        print(f"       -> {detail}")
        
        if result.goal_reached:
            print(f"\n[OK] GOAL REACHED après {i} actions!")
            break
    
    if not wm.is_goal_reached():
        print("\n[FAIL] Goal not reached")
        print(f"État final:\n{wm.get_state_description()}")


def test_invalid_action():
    """Test that invalid actions are rejected"""
    print("\n" + "=" * 50)
    print("TEST: Invalid actions")
    print("=" * 50)
    
    wm = WorldModel(
        domain_path="pddl/domain.pddl",
        problem_path="pddl/problems/level_01_chronojohn.pddl"
    )
    
    invalid_actions = [
        ("pick-up(hoagie, hammer, garden-past, past)", "Hoagie not at garden-past"),
        ("move(bernard, bathroom-present, garden-past, present)", "garden-past not in present epoch"),
        ("send-via-chronojohn(hoagie, laverne, hammer, bathroom-past, bathroom-future)", "Hoagie doesn't have hammer"),
    ]
    
    for action_str, expected_reason in invalid_actions:
        result = wm.step(action_str)
        status = "->" if not result.valid else "X"
        print(f"\n  {status} {action_str}")
        print(f"       Expected: {expected_reason}")
        print(f"       Got: {result.error if result.error else 'VALID (unexpected!)'}")
        
        # Reset for next test
        wm.reset()


def test_temporal_sync():
    """Test causal propagation with sync engine"""
    print("\n" + "=" * 50)
    print("TEST: Temporal sync engine")
    print("=" * 50)

    # This would need level 2 problem with tree planting
    # For now, test the sync engine directly

    from src.core.world_model import WorldState

    sync = SyncEngine()

    # Simulate state where tree was just planted
    state = WorldState()
    state.add("tree-planted")

    print("\nEtat avant propagation:")
    print(f"  {state.predicates}")

    new_state, triggered = sync.propagate(state)

    print(f"\nRegles declenchees: {triggered}")
    print("\nEtat apres propagation:")
    print(f"  {new_state.predicates}")

    assert new_state.has("tree-exists present"), "Tree should exist in present"
    assert new_state.has("tree-exists future"), "Tree should exist in future"
    print("\n-> Propagation temporelle OK!")


def test_temporal_decay():
    """Test that unstable facts (lever-pulled) decay after DECAY_WINDOW actions"""
    print("\n" + "=" * 50)
    print("TEST: Temporal decay")
    print("=" * 50)

    # Use Level 06 which has the lever-pulled decay mechanism
    base_world = WorldModel(
        domain_path="pddl/domain-v2.pddl",
        problem_path="pddl/problems/level_06_three_body.pddl"
    )
    world = TemporalWorldModel(base_world, SyncEngine())

    # First, set up: move everyone to bathrooms, rotate keys, unlock mainframes
    setup_actions = [
        # Move to ChronoJohns
        "move(bernard, office-present, bathroom-present, present)",
        "switch-character(bernard, hoagie)",
        "move(hoagie, garden-past, bathroom-past, past)",
        "switch-character(hoagie, laverne)",
        "move(laverne, park-future, bathroom-future, future)",
        # Key rotation
        "switch-character(laverne, hoagie)",
        "send-via-chronojohn(hoagie, laverne, key-future, bathroom-past, bathroom-future)",
        "switch-character(hoagie, laverne)",
        "send-via-chronojohn(laverne, bernard, key-present, bathroom-future, bathroom-present)",
        "switch-character(laverne, bernard)",
        "send-via-chronojohn(bernard, hoagie, key-past, bathroom-present, bathroom-past)",
        # Unlock mainframes
        "switch-character(bernard, hoagie)",
        "unlock-with-key(hoagie, key-past, bathroom-past, mainframe-past, past)",
        "move(hoagie, bathroom-past, mainframe-past, past)",
        "switch-character(hoagie, bernard)",
        "unlock-with-key(bernard, key-present, bathroom-present, mainframe-present, present)",
        "move(bernard, bathroom-present, mainframe-present, present)",
        "switch-character(bernard, laverne)",
        "unlock-with-key(laverne, key-future, bathroom-future, mainframe-future, future)",
        "move(laverne, bathroom-future, mainframe-future, future)",
    ]

    print(f"\nSetup: executing {len(setup_actions)} actions...")
    for action in setup_actions:
        result = world.step(action)
        assert result.valid, f"Setup failed: {action} - {result.error}"

    print(f"  Setup complete at step {world.current_step}")

    # Now pull the first lever
    result = world.step("pull-lever(laverne, mainframe-future, future)")
    assert result.valid, "Pull lever should succeed"
    lever_step = world.current_step
    print(f"\n  [{lever_step}] Pulled lever-future")

    # Verify lever-pulled is in state
    state = world.base_world.current_state
    assert state.has("lever-pulled mainframe-future"), "lever-pulled should exist"
    print("       State has: lever-pulled mainframe-future")

    # Execute 6 more actions (exceeds DECAY_WINDOW=5)
    delay_actions = [
        "switch-character(laverne, bernard)",  # step +1
        "switch-character(bernard, hoagie)",   # step +2
        "switch-character(hoagie, laverne)",   # step +3
        "switch-character(laverne, bernard)",  # step +4
        "switch-character(bernard, hoagie)",   # step +5
        "switch-character(hoagie, laverne)",   # step +6 -> DECAY should occur
    ]

    print(f"\n  Executing {len(delay_actions)} delay actions (DECAY_WINDOW=5)...")
    decay_occurred = False
    for i, action in enumerate(delay_actions, 1):
        result = world.step(action)
        age = world.current_step - lever_step
        print(f"    [{world.current_step}] {action} (lever age: {age})")

        if hasattr(result, 'decay_occurred') and result.decay_occurred:
            decay_occurred = True
            print(f"       -> DECAY detected: {result.decay_messages}")
            break

    # Verify decay occurred
    assert decay_occurred, "Decay should have occurred after 6 actions"

    # Verify lever-pulled is no longer in state
    state = world.base_world.current_state
    assert not state.has("lever-pulled mainframe-future"), "lever-pulled should have decayed"

    print("\n-> Temporal decay OK!")


def run_all_tests():
    """Run all tests"""
    print("\n" + "=" * 50)
    print("DOTT World Model - Tests")
    print("=" * 50)

    try:
        test_parse_domain_and_problem()
        test_action_parsing()
        test_execute_plan()
        test_invalid_action()
        test_temporal_sync()
        test_temporal_decay()

        print("\n" + "=" * 50)
        print("-> ALL TESTS PASSED")
        print("=" * 50)

    except Exception as e:
        print(f"\nTEST FAILED: {e}")
        import traceback
        traceback.print_exc()
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(run_all_tests())