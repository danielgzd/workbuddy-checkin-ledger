# 部署与运维

## 不含开箱即用的真实配置

需要部署者自行选择服务器、完成每个账号的官方授权、配置通知渠道，并向 GitHub 添加本仓库专属 deploy key。示例路径都是占位符，不能直接签到。

## 建议目录

- `/opt/workbuddy-checkin-ledger`：本仓库，Git 远端使用 SSH。
- `/etc/workbuddy-checkin/accounts.json`：私有账号配置，权限 600。
- `/etc/workbuddy-checkin/notify.json`：私有通知路径及代理设置，权限 600，可不启用。
- `/var/lib/workbuddy-checkin`：私有账本、锁、通知收据、deploy key，权限 700/600。
- 每个账号单独系统用户和官方客户端数据目录。

从 `accounts.example.json` 手动填写真实绝对路径，不把该私有配置复制到仓库。可加入多个账号，别名保持唯一且稳定；不依赖固定账号数量。账号很多时一次串行检查会耗时较长，应根据实际运行时长调整检查间隔；全局锁防止重叠运行，不承诺无限吞吐。

## 登录和续期

官方 CodeBuddy CLI 的交互登录（中国站）可在 tmux 中执行；用相应系统用户启动，账号持有人在其设备访问 CLI 提供的官方授权页并授权。授权 URL、临时代码和 QR 截图不放进 Git。

Linux CLI 常见凭据位置是用户目录下 `.local/share/CodeBuddyExtension/Data/Public/auth/Tencent-Cloud.coding-copilot.info`。客户端版本可能改变路径与格式，需现场核验。脚本不负责刷新 Token，也不保存密码；`AUTH_REJECTED` 必须通过官方客户端重新登录。不能承诺永久免维护。

新增账号步骤：先提示用户提供必填且唯一的公开展示别名 → 创建独立客户端用户和数据目录 → 官方授权 → 将凭据路径加入私有配置 → 手动运行并查看脱敏结果 → 再交给定时任务。缺少凭据时可以先保留启用账号的 `NO_AUTH` 状态，让日报如实记录未完成。

## 启动与发布

先以不含 `--publish` 的命令验证账号，避免测试阶段生成日报提交：

```sh
python3 ledger.py --config /etc/workbuddy-checkin/accounts.json --state-dir /var/lib/workbuddy-checkin
```

使用 `deploy/` 模板安装 systemd unit。根据真实客户端路径添加本地 drop-in 的 `ReadWritePaths`（脚本会收紧授权文件权限）。如不启用通知，从 ExecStart 去掉 `--notify-config`。若通知需要代理，在私有 notify 配置中添加 `telegram_proxy` 或 `bark_proxy`。

通过官方 GitHub host key/已有可信 known_hosts 校验 SSH，不关闭 host key 检查。deploy key 应只允许写本仓库；不要把个人 GitHub Token 留在 N1。Git 作者使用不含个人邮箱的 bot 标识。

`systemctl show workbuddy-daily.service -p Result -p ExecMainStatus`、`journalctl -u workbuddy-daily.service` 可看运行结果。退出码 0 为当日账号完成且到期发布无错误，1 为账号未完成或发布待重试，2 为配置/账本错误。不要只看定时器 active 就宣称业务成功。

## 邮件配置

仅签到失败时邮件通知。服务器私有 `notify.json` 中 `email_file` 指向 `smtp.example.json` 所示格式的私有 SMTP 配置；授权码存放在 `password_file` 指定的文件，权限 600。真实收件人地址、发件人和授权码均不提交 Git。

可在 Mac 终端运行 `scripts/configure_email.py --server <SSH服务器> --recipient <收件邮箱>`，交互式隐藏输入 SMTP 授权码，经 SSH 标准输入发送至服务器，不写入 shell 参数、历史或仓库。配置器只做 SMTP 登录/NOOP 检查，不发送测试邮件；认证通过后启用失败告警。

也可用 `python3 mailer.py --check /etc/workbuddy-checkin/smtp.json` 验证认证。SMTP 认证成功仅证明能够登录，实际投递和收件箱显示需未来真实失败告警验证。

## 旧 Mac / N1 通知兼容

如保留旧 Mac 作为 account-001 的补签到端，通知配置可在本机指定 `delivery_file` 与 `lock_file`，与旧 N1 通知脚本共用已有去重账本及锁。account-001 使用日期键，新增账号使用 `日期|别名`；Telegram 和 Bark 分别去重。旧文件内容不提交仓库。

## 回滚

上线前将现有 service/timer 复制到私有备份目录。需要回滚时先停止并等待当前 service 完成，恢复旧 unit 文件，`systemctl daemon-reload`，再启动 timer。保留原单账号脚本、授权文件及通知账本；删除新源码不会撤销平台授权，停用账号需同时撤销或删除本地授权。

## 已知限制

- 每日报告仅覆盖本程序执行后的实际观测，不伪造历史领取记录。
- 如果其他设备先领取，N1 只能记录 ALREADY 和接口当日积分，不能还原实际领取时间。
- 每日提交以后当日新增账号/后续变化不再重复提交，次日开始包含。需要当天最终快照的维护者可将发布条件改为仅最后一次检查，当前默认是全部账号完成即发布。
- 网络中断、权限撤销、平台规则或接口变更都可能导致失败；平台授权与 GitHub 发布授权是两回事。
