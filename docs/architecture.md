# Architecture

The project is organized around a loop:

1. Collect observation from Android through ADB.
2. Convert screenshots, XML, OCR, and activity metadata into a unified UI State.
3. Ground a natural-language goal to a target UI element or coordinate.
4. Emit a structured action.
5. Execute the action through ADB.
6. Re-observe and verify the state change.
7. Save the trajectory for debugging, benchmark, and future training data.

Implemented phases now include device control, observation collection, UI State parsing, OCR fusion, structured action execution, rule-based planning, and state-diff verification. Later phases fill in recovery, benchmark, exploration, and safety modules.

## Model Layer

Model calls are isolated under `mobile_agent/models`.

- `BaseLLMClient` and `BaseVLMClient` define the interfaces.
- `DeepSeekClient` is the preferred LLM client for task planning, action generation, and reflection when `DEEPSEEK_API_KEY` is configured.
- `MockLLMClient` keeps the project runnable without an API key.
- `QwenVLClient` is a VLM placeholder; `vlm.enabled` defaults to `false`.

Models only return structured JSON actions. They never execute ADB operations directly; outputs still pass through validation, safety policy, and the executor.

## Verification

After each non-terminal action, the runner collects an after-state and compares it with the before-state. The verifier currently reports:

- `no_change`
- `page_transition`
- `input_success`
- `popup_blocked`
- `changed`
- `execution_failed`
- `done`

## Reflection And Recovery

When verification reports a recoverable failure, the reflection layer records the detected error and a recovery action in the trajectory.

Current recovery mappings:

- `no_change`: retry the same action once.
- `popup_blocked`: click a close/cancel/ok control when visible, otherwise press Back.
- `target_not_found`: swipe up to search for the target.
- `wrong_page`: press Back.
