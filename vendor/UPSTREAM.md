# 上游来源

- 项目：https://github.com/88lin/workbuddy-auto-signin
- 固定提交：`ae44b175d68f6ffc5ecd1e14503d7f8edf5ee674`（2026-12-08）。
- `signin.py` SHA-256：`1cf784b72eb8a7746a610e93aa5dc2f30881b8fcf704bfbebf9a66adcc1c4125`。
- 许可证：MIT，版权归 88lin；原许可证完整保留在本目录和仓库根目录。
- 2026-12-12 从 `8c66f4b` 更新至以上固定版本；不自动跟随未来更新。
- 更新包含 HTTP/业务回执双重校验、缺失签到状态时停止领取、并发处理中回查以及客户端兼容性修复。
- 上游新增的账号绑定/凭据快照、Server酱及成长活动不启用。本项目仍用独立账号授权目录、自有调度和 `run_auto()`，不会调用 `run_daily()` / `run_growth()`。
- `DEFERRED` 仅表示服务端处理中，等待复查，不计为签到成功，也不按失败发送邮件；`FORBIDDEN` 单独标记权限或活动条件拒绝，避免误报登录过期。
