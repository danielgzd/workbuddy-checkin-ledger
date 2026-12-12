# 对接说明（维护者 / AI）

## 目的与边界

本仓库用于理解、维护签到对接和读取每日统计。仓库没有真实账号、密码、Token、UID、通知目标或 SSH 私钥；没有凭据就不能开始自动签到。不得从客户端目录自动搜索其他账号，不得把原始接口响应加入日志或 Git。

## 官方接口

固定服务源为 `https://copilot.tencent.com`，拒绝账号配置指定其他服务源。上游固定版本的调用链为：

1. `POST /v2/billing/meter/checkin-activity-status`：查询活动与当天签到状态。
2. 仅活动开启且当天未签到时，`POST /v2/billing/meter/daily-checkin`。
3. 领取后再查状态以补充连续天数及累计积分。

这是既有开源实现使用的客户端接口，不保证平台提供稳定公开 API。调用签名和错误处理以固定 `vendor/signin.py` 为准。

请求头由 `build_headers()` 构造：`Authorization: Bearer <本地令牌>`、`X-User-Id`、`Accept`、`Content-Type`、`User-Agent: WorkBuddy`；存在企业配置时另有 `X-Enterprise-Id`、`X-Tenant-Id`，可选 `X-Domain`。仅文档说明字段名，不提供字段真实值。

本地 session 的必要结构是 `auth.accessToken` 和 `account.uid`，可选 `auth.endpoint`、`auth.domain`、`account.enterpriseId`。加密格式由上游解析并依赖官方客户端运行时；不要自行破解或复制其他设备授权。

## 多账号隔离

新增授权前，维护者或 AI 必须先提示用户提供公开展示的账号别名，这是必填项，未提供时不得开始授权。私有配置显式指定 `alias`、`display_name` 和绝对路径 `auth_file`。`alias` 是 `account-` 加 3 至 6 位数字的稳定内部编号，用于隔离、账本和通知去重；`display_name` 是用户指定的必填且唯一展示别名。展示别名使用 1 至 32 个中文、字母、数字、空格或 _-· 字符，不接受邮箱等身份信息。真实账号身份映射只留在服务器。

每个账号启动独立 Python 子进程，设置 `WORKBUDDY_AUTH_FILE`；不存在则返回 `NO_AUTH`，不会回退到默认客户端账号。Linux 登录建议使用独立系统用户，使官方客户端各自管理其授权文件。不得复用一个用户的授权目录登录多个账号。

调度前只在内存中比较各账号本地 UID；误用同一账号授权给不同别名时，后一个账号返回 `DUPLICATE_ACCOUNT` 并跳过，避免重复统计。比较值不记录到日志、账本或公共报表。

调用范围只有 `run_auto()`：状态查询和有条件领取。禁止替换为 `run_daily()` / `run_growth()`，不启用成长任务、抽奖、兑换、发消息或其他扩展业务。

## 公共统计

`reports/YYYY-MM/YYYY-MM-DD.json`：顶层 `date`、`timezone`、`accounts`、`observed_new_credit`、`unknown_claim_count`。账号行字段：

| 字段 | 含义 |
| --- | --- |
| account_id | 稳定内部编号 |
| account | 用户指定的展示别名 |
| status | 中文签到确认状态；result 保留机器状态码 |
| last_checked_at | 最新一次检查的北京时间 |
| last_result / last_status | 最新检查状态码及中文描述，可能与当日最早成功证据不同 |
| checked_at | 成功事件或最新失败检查的北京时间 |
| result | 白名单状态 |
| claimed_at | 本程序观测到领取的时间，其他情况 null；不是平台签发的精确时间 |
| reward_type | 积分 |
| new_credit | 本程序本次实际领取；ALREADY 为 0，失败为 null |
| today_credit | 接口返回的当日积分，缺失为 null |
| streak_days | 连签天数，缺失为 null |
| total_credits | 接口累计积分，缺失为 null |

仅投影以上字段；数值字段仅接受非负有限数值。原始 `report`、`error`、`claim_body`、`status_body` 和 session 一律丢弃。历史失败后当日成功，报表保留成功；本地 `last_check` 记录最新检查，便于诊断后续授权失效。

所有公共时间统一转换为北京时间 `YYYY/MM/DD HH:mm:ss`。私有账本保留带时区的原始时间，以便正确判断跨日；修改展示不会改变原始签到时间或奖励数值。

`DEFERRED` 表示上游正在处理领取且复查仍未完成，等待下一轮确认，不计为成功，也不发送失败邮件；`FORBIDDEN` 表示权限或活动条件受限，不能据此认定登录过期。

日报保留签到确认记录，并增加最新检查表；统计目录首页显示最新日期的账号状态表。每天自动提交仍只有一次，用户明确要求时可另作维护性刷新，不改写真实领取时间或积分。

## 失败邮件

每个账号完成检查后，使用本次真实结果（即使当日先前已签到成功）判断邮件告警。仅失败时发送；同一持续故障不重复发，投递失败下次检查重试，恢复后重置故障状态。私有通知配置的 `email_file` 指向 SMTP 配置；TLS 加密，授权码单独存放于权限 600 的文件。邮件正文仅含展示别名、北京时间和中文失败原因，不包含原始异常或响应。

## 提交与权限

签到在服务器执行。GitHub Actions 只离线测试，GitHub 中不配置签到 Secrets。N1 用本仓库专属的可写 deploy key 提交三个确切路径：当日 JSON、Markdown 和日报索引；发现其他暂存文件则拒绝提交。

每个日期的固定提交标题为 `daily: YYYY-MM-DD`，已提交但 push 失败时先重试 push，然后检查提交记录，避免当天重复创建提交。成功后日报为当时快照，不将后续变化偷偷改写进已有记录。
