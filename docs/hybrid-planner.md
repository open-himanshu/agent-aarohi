# Hybrid planner contract (Phase 1B.2)

## Contract version 1

A plan is a JSON-compatible object with exactly four top-level fields: `version`, `goal`, `rationale`, and `steps`. Each step has exactly `step_id`, `description`, `tool_name`, `arguments`, and `expected_result`. Unknown fields are rejected rather than silently ignored.

- Version must be integer `1`.
- Goal must exactly match the user's submitted goal after trimming whitespace.
- Plans contain 1–20 steps.
- Step IDs are unique and restricted to letters, digits, `_` and `-`.
- Tool names must match the registered-tool naming pattern and resolve in the current `ToolRegistry`.
- Arguments must be a JSON-compatible object.
- Description, rationale and expected result must be non-empty and bounded in length.
- Risk is derived from the registered `ToolSpec`; provider-supplied risk is not accepted or trusted.

## Hybrid behaviour

`HybridPlanner` calls an injected `PlannerProvider` when configured. The provider returns untrusted data; `validate_plan()` independently validates it. If the provider raises or returns invalid output, the planner uses `DeterministicPlanner`. Without a provider, deterministic fallback is used directly. The result reports whether fallback was used and the provider error category/message for diagnostics.

The deterministic fallback creates one read-only `planning.capture_goal` step. The application must register that internal planning tool in its registry. It is a placeholder for goal capture, not permission to access files, run shell commands, or perform external actions.

## Trust and boundaries

- Provider output is never executed by this module.
- A provider cannot invent a tool: every step must reference an existing registry entry.
- A provider cannot downgrade risk: risk is copied from the registered tool specification.
- This milestone does not yet define per-tool argument schemas or enforce workspace path scope; those belong to Phase 1B.3 tool contracts and configured-workspace filesystem tools.
- This milestone does not persist plans, invoke tools, request approvals, or advance tasks. Persistence/execution integration comes later with the execution controller.
- No live LLM provider is included. A fake/test provider can implement `PlannerProvider` without network access or API cost.
