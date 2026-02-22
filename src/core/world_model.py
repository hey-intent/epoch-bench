"""
World Model: Parse PDDL, maintain state, validate and execute actions
"""

from dataclasses import dataclass, field
from typing import Any, Optional
import hashlib
from pathlib import Path
import re

from pddl import parse_domain, parse_problem
from pddl.logic import Predicate
from pddl.logic.base import And, Not
from pddl.logic.predicates import EqualTo
from pddl.core import Domain, Problem

from src.core.hints import suggest_action_for_precondition


@dataclass
class Action:
    name: str
    parameters: list[str]

    def __str__(self) -> str:
        params = ", ".join(self.parameters)
        return f"{self.name}({params})"

    @classmethod
    def from_string(cls, action_str: str) -> "Action":
        """Parse action from string like 'move(hoagie, bathroom-past, garden-past, past)'

        Also handles LLM-generated formats like 'move(char=hoagie, loc=garden)' by
        stripping the 'param=' prefix.
        """
        match = re.match(r"([\w-]+)\(([^)]*)\)", action_str.strip())
        if not match:
            raise ValueError(f"Invalid action format: {action_str}")

        name = match.group(1)
        params_str = match.group(2)
        raw_params = [p.strip() for p in params_str.split(",") if p.strip()]

        # Handle 'param=value' format by extracting just the value
        parameters = []
        for p in raw_params:
            if "=" in p:
                parameters.append(p.split("=", 1)[1].strip())
            else:
                parameters.append(p)

        return cls(name=name, parameters=parameters)


@dataclass
class ActionResult:
    """Result of executing an action in the world model"""
    valid: bool
    new_state: Optional["WorldState"] = None
    error: Optional[str] = None
    goal_reached: bool = False
    # P1 instrumentation
    applied_action: Optional[str] = None
    invalid_reason: Optional[str] = None  # parse_error | unknown_action | param_count | type_error | precondition_failed
    triggered_rules: list[str] = field(default_factory=list)
    state_hash_before: Optional[str] = None
    state_hash_after: Optional[str] = None
    # Temporal decay (Level 06+)
    decay_occurred: bool = False
    decay_messages: list[str] = field(default_factory=list)


# Alias for backward compatibility
StepResult = ActionResult


@dataclass
class WorldState:
    """Represents the current state of the world as a set of predicates"""
    predicates: set[str] = field(default_factory=set)

    def copy(self) -> "WorldState":
        return WorldState(predicates=self.predicates.copy())

    def add(self, predicate: str):
        self.predicates.add(predicate)

    def remove(self, predicate: str):
        self.predicates.discard(predicate)

    def has(self, predicate: str) -> bool:
        return predicate in self.predicates

    def query(self, pattern: str) -> list[str]:
        """Find all predicates matching a pattern (simple substring match)"""
        return [p for p in self.predicates if pattern in p]

    def __str__(self) -> str:
        sorted_preds = sorted(self.predicates)
        return "\n".join(sorted_preds)

    def hash(self) -> str:
        """Return a short hash of the state for loop detection"""
        sorted_preds = sorted(self.predicates)
        content = "|".join(sorted_preds)
        return hashlib.sha256(content.encode()).hexdigest()[:12]


@dataclass
class ActionSchema:
    """Schema for an action from the PDDL domain"""
    name: str
    parameters: list[tuple[str, str]]  # (param_name, type)
    effects_add: list[str]
    effects_remove: list[str]
    raw_precondition: Any = None  # Original PDDL precondition formula
    raw_effect: Any = None  # Original PDDL effect formula


class WorldModel:
    """
    Core world model that:
    - Parses PDDL domain and problem
    - Maintains current state
    - Validates and executes actions
    """

    def __init__(self, domain_path: str, problem_path: str):
        self.domain_path = Path(domain_path)
        self.problem_path = Path(problem_path)

        self.domain: Optional[Domain] = None
        self.problem: Optional[Problem] = None
        self.action_schemas: dict[str, ActionSchema] = {}
        self.constants: dict[str, str] = {}
        self.objects: dict[str, str] = {}
        self.initial_state: WorldState = WorldState()
        self.current_state: WorldState = WorldState()
        self.goal: list[str] = []
        self.goal_predicates: set[str] = set()

        self._parse_domain()
        self._parse_problem()

        self.current_state = self.initial_state.copy()

    def _predicate_to_str(self, pred) -> str:
        """Convert a PDDL predicate to string form"""
        if hasattr(pred, 'name') and hasattr(pred, 'terms'):
            # Use str(t) to preserve the ? prefix for variables
            args = [str(t) for t in pred.terms]
            return f"{pred.name} {' '.join(args)}".strip()
        return str(pred)

    def _parse_domain(self):
        """Parse domain.pddl using pddl library"""
        self.domain = parse_domain(str(self.domain_path))

        # Parse constants
        for const in self.domain.constants:
            type_names = [str(t) for t in const.type_tags] if const.type_tags else ['object']
            self.constants[const.name] = type_names[0] if type_names else 'object'

        # Parse actions
        for action in self.domain.actions:
            params = []
            for param in action.parameters:
                type_names = [str(t) for t in param.type_tags] if param.type_tags else ['object']
                params.append((param.name, type_names[0] if type_names else 'object'))

            # Parse effects
            effects_add = []
            effects_remove = []
            self._extract_effects(action.effect, effects_add, effects_remove)

            self.action_schemas[action.name] = ActionSchema(
                name=action.name,
                parameters=params,
                effects_add=effects_add,
                effects_remove=effects_remove,
                raw_precondition=action.precondition,
                raw_effect=action.effect
            )

    def _extract_effects(self, effect, add_list: list, remove_list: list):
        """Extract add and delete effects from PDDL effect formula"""
        if effect is None:
            return

        if isinstance(effect, And):
            for op in effect.operands:
                self._extract_effects(op, add_list, remove_list)
        elif isinstance(effect, Not):
            # Negative effect (delete)
            inner = effect.argument
            if not isinstance(inner, Predicate):
                raise ValueError(
                    f"Unsupported effect: Not() over {type(inner).__name__} — only atomic predicates supported"
                )
            pred_str = self._predicate_to_str(inner)
            remove_list.append(pred_str)
        elif isinstance(effect, Predicate):
            # Positive effect (add)
            pred_str = self._predicate_to_str(effect)
            add_list.append(pred_str)
        else:
            raise ValueError(
                f"Unsupported effect type: {type(effect).__name__}({effect}) — only And/Not/Predicate supported"
            )

    def _parse_problem(self):
        """Parse problem.pddl using pddl library"""
        self.problem = parse_problem(str(self.problem_path))

        # Parse objects
        for obj in self.problem.objects:
            type_names = [str(t) for t in obj.type_tags] if obj.type_tags else ['object']
            self.objects[obj.name] = type_names[0] if type_names else 'object'

        # Parse initial state
        for pred in self.problem.init:
            pred_str = self._predicate_to_str(pred)
            self.initial_state.add(pred_str)

        # Parse goal
        self._extract_goal(self.problem.goal)

    def _extract_goal(self, goal):
        """Extract goal predicates from PDDL goal formula.

        Only supports conjunctions of positive predicates (STRIPS goals).
        Rejects Not, Or, and other non-positive formulas loudly.
        """
        if goal is None:
            return

        if isinstance(goal, And):
            for op in goal.operands:
                self._extract_goal(op)
        elif isinstance(goal, Not):
            raise ValueError(
                f"Unsupported goal: negated predicate Not({goal.argument}) — only positive predicates supported"
            )
        elif isinstance(goal, Predicate):
            pred_str = self._predicate_to_str(goal)
            self.goal.append(pred_str)
            self.goal_predicates.add(pred_str)
        else:
            raise ValueError(
                f"Unsupported goal formula: {type(goal).__name__}({goal}) — only And/Predicate supported"
            )

    def reset(self):
        """Reset to initial state"""
        self.current_state = self.initial_state.copy()

    def set_state(self, state: WorldState):
        """Set the current state (used by TemporalWorldModel for causal propagation)"""
        self.current_state = state

    def get_available_actions(self) -> list[str]:
        """Return list of action names available in the domain"""
        return list(self.action_schemas.keys())

    def get_state_description(self) -> str:
        """Return human-readable state description"""
        return str(self.current_state)

    def get_goal_description(self) -> str:
        """Return human-readable goal description"""
        return "\n".join(self.goal)

    def is_goal_reached(self) -> bool:
        """Check if current state satisfies the goal"""
        for goal_pred in self.goal_predicates:
            if not self.current_state.has(goal_pred):
                return False
        return True

    def _ground_predicate(self, pred_template: str, param_names: list[str], param_values: list[str]) -> str:
        """Substitute parameter variables with actual values"""
        result = pred_template
        for name, value in zip(param_names, param_values):
            # Parameter names don't have ?, but template has ?name format
            clean_name = name.lstrip('?')
            result = re.sub(rf"\?{clean_name}\b", value, result)
        return result

    def _get_object_type(self, obj_name: str) -> Optional[str]:
        """Get the type of an object (from objects or constants)"""
        if obj_name in self.objects:
            return self.objects[obj_name]
        if obj_name in self.constants:
            return self.constants[obj_name]
        return None

    def _check_parameter_types(self, schema: ActionSchema, param_values: list[str]) -> tuple[bool, str]:
        """
        Check if parameter values have the correct types.

        Returns:
            (True, "") if all types match
            (False, error_message) if type mismatch found
        """
        for (param_name, expected_type), value in zip(schema.parameters, param_values):
            actual_type = self._get_object_type(value)

            if actual_type is None:
                return False, f"TYPE_ERROR: unknown object '{value}' (expected {expected_type})"

            if actual_type != expected_type:
                return False, f"TYPE_ERROR: {value} is {actual_type}, expected {expected_type} for parameter {param_name.lstrip('?')}"

        return True, ""

    def _check_precondition(self, precond, param_names: list[str], param_values: list[str]) -> tuple[bool, str]:
        """Check if a precondition is satisfied"""
        if precond is None:
            return True, ""

        if isinstance(precond, And):
            for op in precond.operands:
                sat, err = self._check_precondition(op, param_names, param_values)
                if not sat:
                    return False, err
            return True, ""

        if isinstance(precond, Not):
            inner = precond.argument

            if isinstance(inner, EqualTo):
                # Evaluate equality, then negate
                sat, _ = self._check_precondition(inner, param_names, param_values)
                if sat:
                    left, right = str(inner.left), str(inner.right)
                    for name, value in zip(param_names, param_values):
                        clean = name.lstrip('?')
                        left = left.replace(f"?{clean}", value)
                        right = right.replace(f"?{clean}", value)
                    return False, f"PRECONDITION_FAILED: ({left} == {right}) must be FALSE -> use different parameters"
                return True, ""

            if not isinstance(inner, Predicate):
                raise ValueError(
                    f"Unsupported precondition: Not() over {type(inner).__name__} — only atomic formulas supported"
                )

            # Check that the inner predicate is NOT satisfied
            sat, _ = self._check_precondition(inner, param_names, param_values)
            if sat:
                grounded = self._ground_predicate(self._predicate_to_str(inner), param_names, param_values)
                parts = grounded.split()
                pred_formatted = f"{parts[0]}({', '.join(parts[1:])})" if len(parts) >= 2 else grounded
                hint = suggest_action_for_precondition(grounded)
                hint_str = f" {hint}" if hint else ""
                return False, f"PRECONDITION_FAILED: {pred_formatted} must be FALSE{hint_str}"
            return True, ""

        # Check for equality predicate (EqualTo type)
        if isinstance(precond, EqualTo):
            left = str(precond.left)
            right = str(precond.right)
            # Substitute parameters
            for name, value in zip(param_names, param_values):
                clean_name = name.lstrip('?')
                if left == f"?{clean_name}":
                    left = value
                if right == f"?{clean_name}":
                    right = value
            if left == right:
                return True, ""
            else:
                return False, f"PRECONDITION_FAILED: {left} != {right} -> check parameter values"

        # Regular predicate check
        pred_template = self._predicate_to_str(precond)
        grounded = self._ground_predicate(pred_template, param_names, param_values)

        if not self.current_state.has(grounded):
            # P5: Actionable error message with suggestion
            parts = grounded.split()
            if len(parts) >= 2:
                # Format as predicate(args) for clarity
                pred_formatted = f"{parts[0]}({', '.join(parts[1:])})"
            else:
                pred_formatted = grounded
            hint = suggest_action_for_precondition(grounded)
            hint_str = f" {hint}" if hint else ""
            return False, f"PRECONDITION_FAILED: {pred_formatted} is FALSE{hint_str}"

        return True, ""

    def step(self, action_str: str) -> ActionResult:
        """Execute an action and return the result"""
        state_hash_before = self.current_state.hash()

        try:
            action = Action.from_string(action_str)
        except ValueError as e:
            return ActionResult(
                valid=False,
                error=f"PARSE_ERROR: {e}",
                applied_action=action_str,
                invalid_reason="parse_error",
                state_hash_before=state_hash_before,
                state_hash_after=state_hash_before
            )

        # Find action schema
        schema = self.action_schemas.get(action.name)
        if not schema:
            return ActionResult(
                valid=False,
                error=f"UNKNOWN_ACTION: '{action.name}' is not a valid action",
                applied_action=action_str,
                invalid_reason="unknown_action",
                state_hash_before=state_hash_before,
                state_hash_after=state_hash_before
            )

        # Check parameter count
        if len(action.parameters) != len(schema.parameters):
            return ActionResult(
                valid=False,
                error=f"PARAM_COUNT: {action.name} expects {len(schema.parameters)} args, got {len(action.parameters)}",
                applied_action=action_str,
                invalid_reason="param_count",
                state_hash_before=state_hash_before,
                state_hash_after=state_hash_before
            )

        # Check parameter types (P11: type safety)
        type_ok, type_error = self._check_parameter_types(schema, action.parameters)
        if not type_ok:
            return ActionResult(
                valid=False,
                error=type_error,
                applied_action=action_str,
                invalid_reason="type_error",
                state_hash_before=state_hash_before,
                state_hash_after=state_hash_before
            )

        # Get parameter names for substitution
        param_names = [p[0] for p in schema.parameters]
        param_values = action.parameters

        # Check preconditions using raw PDDL formula
        satisfied, error_msg = self._check_precondition(schema.raw_precondition, param_names, param_values)
        if not satisfied:
            return ActionResult(
                valid=False,
                error=error_msg,
                applied_action=action_str,
                invalid_reason="precondition_failed",
                state_hash_before=state_hash_before,
                state_hash_after=state_hash_before
            )

        # Apply effects
        new_state = self.current_state.copy()

        for effect in schema.effects_remove:
            grounded = self._ground_predicate(effect, param_names, param_values)
            new_state.remove(grounded)

        for effect in schema.effects_add:
            grounded = self._ground_predicate(effect, param_names, param_values)
            new_state.add(grounded)

        self.current_state = new_state

        return ActionResult(
            valid=True,
            new_state=new_state,
            goal_reached=self.is_goal_reached(),
            applied_action=action_str,
            state_hash_before=state_hash_before,
            state_hash_after=new_state.hash()
        )
