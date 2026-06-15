# Action Protocol

Model and rule outputs must use structured actions.

Supported actions:

- `click`
- `input`
- `swipe`
- `back`
- `home`
- `wait`
- `done`
- `fail`

Model planners must return these actions as JSON objects or an object with an `actions` list. Free-form natural-language actions are invalid.

Example:

```json
{
  "action": "click",
  "target_id": "e1",
  "x": null,
  "y": null,
  "text": null,
  "reason": "Focus the search input before typing.",
  "risk_level": "low"
}
```

Manual execution:

```bash
python scripts/execute_action.py --action actions/click_example.json
python scripts/execute_action.py --action "{\"action\":\"input\",\"target_id\":\"e1\",\"text\":\"hello\"}" --state states/current_ui_state.json
python scripts/execute_action.py --action "{\"action\":\"swipe\",\"direction\":\"up\"}"
python scripts/execute_action.py --action "{\"action\":\"back\"}"
python scripts/execute_action.py --action "{\"action\":\"wait\",\"duration_ms\":1000}"
python scripts/execute_action.py --action actions/done.json
```

Safety-block example:

```bash
python scripts/execute_action.py --action actions/pay_confirm_example.json --state states/high_risk_payment_state.json
```
