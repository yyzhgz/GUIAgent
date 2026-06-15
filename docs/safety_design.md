# Safety Design

The safety layer blocks high-risk actions before execution.

Initial risk signals:

- Payment, purchase, transfer, or checkout text.
- Password, login, authorization, and permission flows.
- Deletion or irreversible confirmation.
- Sensitive user data screens.

When a high-risk action is detected, the executor should record a blocked action and return a verification result instead of sending input to the device.

## Implemented Policy

Phase 10 adds a pre-execution safety check in `ActionExecutor`.

- If the target/action contains high-risk keywords such as `支付`, `删除`, `登录`, or `密码`, the executor returns `status: "safety_blocked"` and does not call ADB.
- If the page contains high-risk text and the target is a confirmation-style control, the action is also blocked.
- Benchmark metrics count these results through `safety_block_rate`.
