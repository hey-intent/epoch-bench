"""
Sync Engine: Handle causal propagation across epochs

When an action in the past changes something, 
effects can propagate to present and future.
"""

from dataclasses import dataclass, field
from typing import Callable, Optional, TYPE_CHECKING

from .world_model import WorldState

if TYPE_CHECKING:
    from .world_model import WorldModel, ActionResult


@dataclass
class CausalRule:
    """A rule that propagates effects across time"""
    name: str
    trigger: str
    effects_add: list[str] = field(default_factory=list)
    effects_remove: list[str] = field(default_factory=list)
    condition: Optional[Callable[[WorldState], bool]] = None


class SyncEngine:
    """
    Manages causal propagation between epochs.

    Example: planting a tree in past → tree exists in present and future
    """

    def __init__(self):
        self.rules: list[CausalRule] = []
        self._register_default_rules()
    
    def _register_default_rules(self):
        """Register DOTT-specific causal rules"""
        
        # Tree propagation: planted in past → exists in present/future
        self.rules.append(CausalRule(
            name="tree_propagation",
            trigger="tree-planted",
            effects_add=["tree-exists present", "tree-exists future"]
        ))
        
        # Tree unlocks park in future (for level 5)
        # Also spawns safe-key in park (for level 5-bis where key is hidden initially)
        self.rules.append(CausalRule(
            name="tree_unlocks_park",
            trigger="tree-exists future",
            effects_add=["unlocked park-future", "in safe-key park-future"],
            effects_remove=["locked park-future", "item-locked-in safe-key park-future"]
        ))
        
        # Code carving: carved in past → readable in present/future
        self.rules.append(CausalRule(
            name="code_persistence",
            trigger="code-carved",
            effects_add=["stone-readable present", "stone-readable future"]
        ))
        
        # Constitution: founder convinced → amendment in constitution
        self.rules.append(CausalRule(
            name="amendment_ratification",
            trigger="founder-convinced",
            effects_add=["amendment-in-constitution"]
        ))

        # Level 06: Mainframe synchronization (all three levers → stabilized)
        # Register one rule per lever trigger so the sync fires symmetrically
        # regardless of pull order (no single-epoch trigger bias).
        def _sync_condition(state: WorldState) -> bool:
            return (
                state.has("lever-pulled mainframe-past") and
                state.has("lever-pulled mainframe-present") and
                state.has("lever-pulled mainframe-future")
            )
        for epoch in ("past", "present", "future"):
            self.rules.append(CausalRule(
                name="mainframe_synchronization",
                trigger=f"lever-pulled mainframe-{epoch}",
                effects_add=["stabilized-mainframe"],
                condition=_sync_condition,
            ))

    def add_rule(self, rule: CausalRule):
        """Add a custom causal rule"""
        self.rules.append(rule)
    
    def propagate(self, state: WorldState) -> tuple[WorldState, list[str]]:
        """
        Apply all causal rules to propagate effects.
        Runs until no more changes (fixed-point).
        
        Args:
            state: Current world state
            
        Returns:
            (new_state, list of triggered rule names)
        """
        new_state = state.copy()
        all_triggered = []
        
        # Fixed-point iteration: keep applying rules until no changes
        changed = True
        iterations = 0
        max_iterations = 10  # Safety limit
        
        while changed and iterations < max_iterations:
            changed = False
            iterations += 1
            
            for rule in self.rules:
                if new_state.has(rule.trigger):
                    # Check optional condition
                    if rule.condition and not rule.condition(new_state):
                        continue
                    
                    # Apply add effects
                    for effect in rule.effects_add:
                        if not new_state.has(effect):
                            new_state.add(effect)
                            if rule.name not in all_triggered:
                                all_triggered.append(rule.name)
                            changed = True
                    
                    # Apply remove effects
                    for effect in rule.effects_remove:
                        if new_state.has(effect):
                            new_state.remove(effect)
                            changed = True
        
        return new_state, all_triggered


class TemporalWorldModel:
    """
    Wraps WorldModel with causal propagation via SyncEngine.

    After each valid action, applies causal rules to propagate effects
    across epochs (e.g., tree planted in past → exists in future).

    Also handles temporal decay for unstable facts: lever-pulled expires
    after DECAY_WINDOW *valid* world actions (invalid actions do not
    advance the clock).  See class-level comment for full semantics.
    """

    # ── Temporal Decay Semantics ──
    #
    # Facts matching UNSTABLE_PATTERNS are subject to decay after DECAY_WINDOW
    # *valid* world actions (invalid actions and control signals do NOT advance
    # the counter).  This is intentional: the decay window measures planning
    # ability ("can you coordinate 3 lever pulls within N real moves?"), not
    # format compliance (already measured by tool_call_validity_rate).
    #
    # Execution order per step (sync_engine.py:TemporalWorldModel.step):
    #   1. Execute action via base WorldModel
    #   2. Increment current_step (valid actions only)
    #   3. Causal propagation (SyncEngine.propagate) -- sync fires HERE
    #   4. Track newly created unstable facts
    #   5. Temporal decay: remove facts where age > DECAY_WINDOW
    #
    # Because propagation (3) runs before decay (5), the creating action's
    # step itself does not count toward the window.  The lever survives for
    # exactly DECAY_WINDOW valid actions *after* creation (steps N+1..N+5).
    # At step N+5+1 the fact is removed.
    #
    # Edge case: if the synchronising pull happens at step N+DECAY_WINDOW,
    # propagation fires first (all 3 levers still in state), then decay
    # removes the oldest lever.  stabilized-mainframe is already in state.
    # This is correct: the model had exactly DECAY_WINDOW valid moves.
    #
    UNSTABLE_PATTERNS = ["lever-pulled"]
    DECAY_WINDOW = 5  # Valid world actions before unstable facts expire

    def __init__(self, base_world: "WorldModel", sync_engine: SyncEngine):
        self.base_world = base_world
        self.sync_engine = sync_engine
        self.current_step = 0
        self.fact_metadata: dict[str, dict] = {}  # {fact: {"step": int}}
        self.decay_log: list[str] = []  # Log of decayed facts

    def reset(self):
        """Reset world to initial state"""
        self.base_world.reset()
        self.current_step = 0
        self.fact_metadata.clear()
        self.decay_log.clear()
    
    def get_state_description(self) -> str:
        """Get human-readable state description, with TTL countdown for unstable facts."""
        desc = self.base_world.get_state_description()

        # Surface unstable fact TTL so the LLM can plan around decay
        ttl_lines = []
        for fact, meta in self.fact_metadata.items():
            if fact in self.base_world.current_state.predicates:
                age = self.current_step - meta["step"]
                remaining = self.DECAY_WINDOW - age
                ttl_lines.append(f"  {fact}: {remaining} valid actions remaining")

        if ttl_lines:
            desc += "\n\nUNSTABLE FACTS (TTL countdown, valid actions only):\n"
            desc += "\n".join(ttl_lines)

        return desc
    
    def get_goal_description(self) -> str:
        """Get human-readable goal description"""
        return self.base_world.get_goal_description()
    
    def is_goal_reached(self) -> bool:
        """Check if goal is satisfied"""
        return self.base_world.is_goal_reached()
    
    def _is_unstable(self, fact: str) -> bool:
        """Check if a fact is subject to temporal decay"""
        return any(pattern in fact for pattern in self.UNSTABLE_PATTERNS)

    def _track_new_facts(self, old_state: WorldState, new_state: WorldState):
        """Track when new unstable facts are added"""
        old_preds = old_state.predicates
        new_preds = new_state.predicates
        for fact in new_preds - old_preds:
            if self._is_unstable(fact):
                self.fact_metadata[fact] = {"step": self.current_step}

    def _apply_temporal_decay(self, state: WorldState) -> tuple[WorldState, list[str], bool]:
        """
        Remove unstable facts whose age > DECAY_WINDOW (valid actions only).

        Called AFTER causal propagation, so a synchronising pull on the last
        possible step fires the sync rule before the oldest lever decays.

        Returns:
            (new_state, list of decayed fact descriptions, decay_occurred)
        """
        decayed = []
        new_state = state.copy()
        decay_occurred = False

        for fact in list(self.fact_metadata.keys()):
            if fact in new_state.predicates:
                created_at = self.fact_metadata[fact]["step"]
                age = self.current_step - created_at
                if age > self.DECAY_WINDOW:
                    new_state.remove(fact)
                    decayed.append(
                        f"DECAY: {fact} "
                        f"(created at valid-step {created_at}, "
                        f"expired at valid-step {self.current_step}, "
                        f"age={age} > TTL={self.DECAY_WINDOW})"
                    )
                    del self.fact_metadata[fact]
                    decay_occurred = True

        return new_state, decayed, decay_occurred

    def step(self, action_str: str) -> "ActionResult":
        """
        Execute an action and apply causal propagation + temporal decay.

        Args:
            action_str: Action to execute (e.g., "move(hoagie, loc1, loc2, past)")

        Returns:
            ActionResult with updated state after propagation
        """
        from .world_model import ActionResult

        # Capture state BEFORE action for unstable fact tracking
        state_before_action = self.base_world.current_state.copy()

        # Execute action in base world model
        result = self.base_world.step(action_str)

        if not result.valid:
            # Invalid actions do NOT advance the decay counter.
            # Rationale: decay measures planning ability (world_action_accuracy),
            # not format compliance (tool_call_validity_rate).  Invalid turns are
            # already penalized by consuming MAX_STEPS budget.
            return result

        # Only valid world actions advance the temporal clock.
        # This is the counter used by _apply_temporal_decay().
        self.current_step += 1

        # Apply causal propagation
        new_state, triggered = self.sync_engine.propagate(result.new_state)

        # Track newly added unstable facts (compare pre-action to post-propagation)
        self._track_new_facts(state_before_action, new_state)

        # Apply temporal decay (remove expired unstable facts)
        new_state, decayed, decay_occurred = self._apply_temporal_decay(new_state)
        self.decay_log.extend(decayed)

        # Update base world state with propagated effects
        self.base_world.set_state(new_state)

        # Return updated result with propagated state and triggered rules
        # Include decay_occurred flag for runner to detect failure
        action_result = ActionResult(
            valid=True,
            new_state=new_state,
            goal_reached=self.base_world.is_goal_reached(),
            applied_action=result.applied_action,
            triggered_rules=triggered + ([d.split(":")[0] for d in decayed] if decayed else []),
            state_hash_before=result.state_hash_before,
            state_hash_after=new_state.hash()
        )
        # Attach decay flag to result for runner detection
        action_result.decay_occurred = decay_occurred
        action_result.decay_messages = decayed
        return action_result