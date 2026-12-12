# 项目维护约定

阅读 README.md、docs/INTEGRATION.md 和 docs/OPERATIONS.md 后再改动。

- 仅每日签到与必要状态查询，禁止调用成长任务等其他业务。
- 不搜集或提交真实账号身份、凭据、私有配置、授权链接、通知目标、原始接口响应。
- 账号一律使用 account-数字 的别名，保留逐账号隔离；不自动探测凭据路径。
- ALREADY 不等于本次领取；领取时间未知时保留 null，不编造积分。
- 不改变已有记录或伪造回溯统计。每日只创建一个 daily 提交；失败 push 可重试。
- 修改后运行 `python3 -m unittest discover -s tests -v`。测试不得调用真实接口或读取本机凭据。
- deploy/ 是模板，私有配置由部署者授权后在部署机器维护，不提交到 Git。
