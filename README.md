# Temp Mail API（仅收件）

这是一个临时邮箱服务：
- 支持创建临时邮箱地址
- 支持 SMTP 收件
- 支持 API 拉取邮件列表和详情
- 不支持发件

## 技术栈

- FastAPI（HTTP API）
- aiosmtpd（SMTP 收件）
- SQLite（数据存储）

## 启动

```bash
cd /root/temp-mail-api
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

默认端口：
- API: `8001`
- SMTP: `2525`

启动后前端入口：
- `http://127.0.0.1:8001/`

## 环境变量

- `TEMP_MAIL_DOMAIN`：邮箱域名，默认 `temp.local`
- `TEMP_MAIL_SMTP_HOST`：SMTP 监听地址，默认 `0.0.0.0`
- `TEMP_MAIL_SMTP_PORT`：SMTP 端口，默认 `2525`
- `TEMP_MAIL_API_HOST`：API 监听地址，默认 `0.0.0.0`
- `TEMP_MAIL_API_PORT`：API 端口，默认 `8001`
- `TEMP_MAIL_DB_PATH`：SQLite 文件路径，默认 `./data/temp_mail.db`
- `TEMP_MAIL_RETENTION_DAYS`：邮箱和邮件保留天数，默认 `7`
- `TEMP_MAIL_CLEANUP_INTERVAL_SECONDS`：后台清理任务执行间隔（秒），默认 `3600`

## 自动清理

- 服务启动时会先执行一次过期清理
- 之后按 `TEMP_MAIL_CLEANUP_INTERVAL_SECONDS` 周期执行清理
- 清理规则：删除创建时间超过 `TEMP_MAIL_RETENTION_DAYS` 的邮箱，并删除超过该时间的邮件

## API

### 1) 创建临时邮箱

```bash
curl -X POST http://127.0.0.1:8001/api/mailboxes \
  -H 'Content-Type: application/json' \
  -d '{}'
```

示例响应：

```json
{
  "id": "7cd6...",
  "address": "x8m0kz9p2a@temp.local",
  "token": "...",
  "created_at": "2026-02-28T04:00:00+00:00"
}
```

### 2) 拉取邮件列表

```bash
curl "http://127.0.0.1:8001/api/mailboxes/<mailbox_id>/messages" \
  -H "X-Mailbox-Token: <token>"
```

### 3) 拉取邮件详情

```bash
curl "http://127.0.0.1:8001/api/mailboxes/<mailbox_id>/messages/<message_id>" \
  -H "X-Mailbox-Token: <token>"
```

## 前端使用

1. 打开 `http://127.0.0.1:8001/`
2. 点击“创建临时邮箱”
3. 用你自己的 SMTP 客户端发送到该地址（域名默认 `temp.local`）
4. 前端会自动刷新邮件列表，点击列表项查看详情

## 本地发送测试邮件（验证收件）

```bash
python3 - <<'PY'
import smtplib
from email.message import EmailMessage

msg = EmailMessage()
msg["Subject"] = "Test"
msg["From"] = "sender@example.com"
msg["To"] = "<your_local_part>@temp.local"
msg.set_content("hello from smtp")

with smtplib.SMTP("127.0.0.1", 2525) as s:
    s.send_message(msg)
PY
```

## 运行测试

```bash
cd /root/temp-mail-api
source .venv/bin/activate
pytest -q
```
