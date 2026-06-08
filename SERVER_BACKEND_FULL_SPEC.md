# 七钛空间小程序后端重建与 Zeabur 部署说明

> 目的：本文档用于让 Zeabur / AI / 开发者根据现有后端行为，重新生成一个更稳定、适合云部署的后端服务。当前原始服务来自一台 Linux 本地服务器，原来通过 FRP 暴露公网。现在目标是迁移到 Zeabur 云部署。

---

## 1. 项目背景

这是“七钛空间 / 柒客小程序”的后端服务，主要服务对象是微信小程序和一个简单的后台管理系统。

原后端技术栈：

- Python
- FastAPI
- Uvicorn
- MySQL
- PyMySQL
- Jinja2 模板后台
- SMTP 邮件验证码
- 飞书机器人通知
- 飞书多维表格同步
- 第三方 AI 模型接口，用于日记分析、人生系统分析和引导

原服务器情况：

- 原部署目录：`/home/firebot/weapp`
- 原启动端口：`9007`
- 原进程管理：systemd + uvicorn
- 原公网方式：FRP 内网穿透
- 原公网 API 域名：`https://api.seventispace.xyz`
- 原数据库：Linux 本机 MySQL，库名大概率为 `weapp`

现在期望：

- 在 Zeabur 上部署后端
- 使用 Zeabur 的 MySQL 或外部云 MySQL
- 不再使用 FRP
- 尽量继续使用 `https://api.seventispace.xyz` 作为后端域名
- 后端要能被微信小程序稳定访问
- 后台管理页面继续可用

---

## 2. 当前代码的核心问题

原代码是从 Linux 服务器直接拷贝下来的，不是标准云部署项目，因此存在以下问题：

### 2.1 数据库不在项目文件夹里

项目文件夹里只有 Python 代码、模板、配置、脚本等。真正的数据在 Linux 服务器本机 MySQL 中。

所以直接上传文件夹到 Zeabur，不会包含：

- 用户数据
- 会员数据
- 积分记录
- 日记数据
- 举报反馈
- 消息通知
- 支付订单
- 人生系统分析记录

必须单独从旧服务器导出 MySQL：

```bash
mysqldump -u weappuser -p weapp > weapp.sql
```

然后导入 Zeabur MySQL。

### 2.2 原代码启动时强依赖数据库

原代码在模块导入阶段直接执行：

```python
ensure_tables_exist()
ensure_columns_exist()
```

这意味着 Zeabur 启动容器时，如果数据库连接失败、环境变量没配、MySQL 没启动、表结构异常，整个 FastAPI 服务会直接崩溃。

重建版本应该改为：

- 应用启动不要因为数据库暂时不可用而崩溃
- 建表逻辑放到 startup event / lifespan 中
- 捕获数据库初始化异常并输出日志
- `/health` 接口可以显示数据库状态

### 2.3 原代码硬编码了 Linux 路径

原代码中存在：

```python
/home/firebot/weapp/templates
/home/firebot/weapp/ai_prompts
/home/firebot/weapp/uploads
```

云部署版本必须改为相对路径：

```python
BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
AI_PROMPTS_DIR = BASE_DIR / "ai_prompts"
UPLOAD_DIR = BASE_DIR / "uploads"
```

### 2.4 原代码硬编码了敏感配置

原代码中存在大量硬编码配置，包括：

- MySQL host / user / password / database
- 飞书 app_id / app_secret
- 飞书 webhook
- SMTP 邮箱授权码
- AI API Key
- 管理员账号密码
- 日记加密 key

云部署版本必须全部改成环境变量。

### 2.5 上传图片使用本地文件系统

当前上传图片写入：

```text
uploads/
```

并返回：

```text
https://api.seventispace.xyz/uploads/xxx.jpg
```

Zeabur 容器文件系统不是长期可靠存储，容器重建后本地文件可能丢失。

短期方案：继续用本地 uploads，绑定持久化卷如果 Zeabur 支持。

长期方案：改用对象存储，例如：

- 腾讯云 COS
- 阿里云 OSS
- 七牛云
- Cloudflare R2
- AWS S3

---

## 3. 推荐重建后的技术架构

建议重新生成一个标准 FastAPI 云部署项目，结构如下：

```text
qitai-backend/
  ├─ app/
  │  ├─ __init__.py
  │  ├─ main.py
  │  ├─ config.py
  │  ├─ database.py
  │  ├─ models_or_schema.sql
  │  ├─ routers/
  │  │  ├─ auth.py
  │  │  ├─ user.py
  │  │  ├─ payment.py
  │  │  ├─ points.py
  │  │  ├─ diary.py
  │  │  ├─ life_system.py
  │  │  ├─ notification.py
  │  │  ├─ admin.py
  │  │  └─ upload.py
  │  ├─ services/
  │  │  ├─ ai_service.py
  │  │  ├─ feishu_service.py
  │  │  ├─ email_service.py
  │  │  ├─ points_service.py
  │  │  └─ storage_service.py
  │  └─ templates/
  │     ├─ dashboard.html
  │     ├─ login.html
  │     └─ ...
  ├─ ai_prompts/
  │  ├─ diary_analysis.txt
  │  ├─ diary_question.txt
  │  ├─ diary_title.txt
  │  ├─ life_system.txt
  │  ├─ life_system_config.json
  │  ├─ points_config.json
  │  └─ question_bank.json
  ├─ uploads/
  ├─ requirements.txt
  ├─ zeabur.json
  ├─ Procfile
  ├─ .env.example
  └─ README.md
```

如果为了快速重建，也可以保持单文件 `main.py`，但建议至少做到：

- 配置独立
- 数据库连接独立
- 启动不因 DB 不可用直接崩溃
- 所有密钥从环境变量读取

---

## 4. Zeabur 部署基本要求

### 4.1 Python 依赖

必须包含 `requirements.txt`：

```txt
fastapi
uvicorn[standard]
pymysql
requests
jinja2
cryptography
python-multipart
pydantic
```

可选：

```txt
python-dotenv
```

### 4.2 启动命令

Zeabur 推荐启动命令：

```bash
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

如果使用单文件：

```bash
uvicorn main:app --host 0.0.0.0 --port $PORT
```

### 4.3 zeabur.json

示例：

```json
{
  "build": {
    "commands": ["pip install -r requirements.txt"]
  },
  "run": {
    "command": "uvicorn main:app --host 0.0.0.0 --port $PORT"
  }
}
```

如果重建为 `app/main.py`：

```json
{
  "build": {
    "commands": ["pip install -r requirements.txt"]
  },
  "run": {
    "command": "uvicorn app.main:app --host 0.0.0.0 --port $PORT"
  }
}
```

---

## 5. 必须配置的环境变量

### 5.1 服务基础配置

```env
PORT=9007
PUBLIC_BASE_URL=https://api.seventispace.xyz
ENV=production
```

说明：

- Zeabur 一般会自动注入 `PORT`
- `PUBLIC_BASE_URL` 用于生成图片 URL、回调 URL 等

### 5.2 MySQL 配置

```env
MYSQL_HOST=你的Zeabur数据库Host
MYSQL_PORT=3306
MYSQL_USER=你的数据库用户名
MYSQL_PASSWORD=你的数据库密码
MYSQL_DATABASE=weapp
```

兼容命名也可以支持：

```env
DB_HOST=
DB_PORT=
DB_USER=
DB_PASSWORD=
DB_NAME=
```

### 5.3 管理后台配置

```env
ADMIN_USERNAME=damowang
ADMIN_PASSWORD=damowang
ADMIN_TOKEN=admin_secret_token_change_me
```

建议上线后修改默认密码。

### 5.4 日记加密配置

```env
DIARY_ENCRYPT_KEY=旧服务中的 Fernet Key
```

非常重要：如果历史日记已经加密，这个 key 必须和旧服务器一致，否则历史日记无法解密。

### 5.5 AI 接口配置

```env
AI_API_BASE=https://api.siliconflow.cn/v1
AI_API_KEY=你的AI接口Key
AI_MODEL_CHAT=deepseek-ai/DeepSeek-V4-Flash
AI_MODEL_VISION=deepseek-ai/DeepSeek-V4-Flash
```

AI 用途：

- 日记摘要
- 日记标题
- 情绪/成长/社交/学习/工作/生活分类
- 人生系统进度分析
- 人生系统建议生成
- AI 提问引导

### 5.6 SMTP 邮件配置

```env
SMTP_HOST=smtp.163.com
SMTP_PORT=465
SMTP_USER=seventispace@163.com
SMTP_PASSWORD=邮箱授权码
SMTP_FROM_NAME=七钛空间
```

用途：

- 忘记密码
- 邮箱验证码

### 5.7 飞书配置

```env
FEISHU_APP_ID=飞书应用ID
FEISHU_APP_SECRET=飞书应用Secret
FEISHU_APP_TOKEN=飞书多维表格AppToken
FEISHU_TABLE_ID=飞书多维表格TableID
FEISHU_WEBHOOK=飞书机器人Webhook
```

用途：

- 注册数据同步到飞书多维表格
- 港湾求助通知
- 举报投诉通知
- 志愿者申请通知
- 共创反馈通知
- 支付确认提醒

---

## 6. 数据库设计说明

### 6.1 已知核心表

当前代码会自动创建以下表：

| 表名 | 作用 |
|---|---|
| `user` | 用户主表，原代码依赖此表，但当前自动建表逻辑中未完整创建，需要从旧库迁移或补充建表 SQL |
| `diaries` | 旧版日记签到表 |
| `diaries_v2` | 新版人生系统加密日记表 |
| `diary_ai_analysis` | 日记 AI 分析结果 |
| `life_system_progress` | 人生系统进度 |
| `guidance_records` | 人生系统机缘/建议记录 |
| `payment_orders` | 会员支付订单 |
| `payment_confirmations` | 手动支付确认记录 |
| `donations` | 捐赠记录 |
| `point_records` | 积分流水 |
| `exchange_orders` | 积分兑换订单 |
| `reports` | 举报投诉 |
| `message` | 用户私信/回复消息 |
| `notification` | 系统通知/后台通知 |
| `login_log` | 登录日志 |
| `volunteer_applications` | 志愿者申请 |
| `co_create_feedback` | 共创反馈 |
| `email_verify_codes` | 邮箱验证码 |
| `system_activity_applications` | 七钛人生系统活动申请 |

### 6.2 user 表非常关键

很多接口都依赖 `user` 表，例如：

- 注册
- 登录
- 用户信息
- 会员状态
- 积分
- 党团认证
- 后台用户列表
- 人生系统进度

但是当前代码片段中的 `ensure_tables_exist()` 没有完整创建 `user` 表，所以重建时必须：

1. 从旧数据库迁移 `user` 表；或
2. 根据代码查询字段补充完整 `user` 表建表 SQL。

已知 `user` 表字段大致包括：

```text
id
qike_id
nickname
email
phone
password
study_status
city
enroll_year
school
major
company
position
avatar
flower_name
animal
know_like
know_skill
status
points
member_expire_time
is_party_member
party_certified_at
party_certificate_image
create_time
update_time
last_active_time
```

后台详情页似乎还读取了更多字段，重建时应以旧数据库结构为准。

### 6.3 数据库初始化建议

重建版本建议提供：

- `schema.sql`：完整建表 SQL
- `migrate.py`：可选迁移脚本
- `/health`：检查 MySQL 连接
- `/admin/db_status`：后台查看表是否存在

启动时不要无条件阻塞：

```python
@app.on_event("startup")
async def startup():
    try:
        init_db()
    except Exception as e:
        logger.exception("数据库初始化失败，但服务继续启动")
```

---

## 7. 主要业务模块说明

## 7.1 基础健康检查

### `GET /`

返回服务版本信息。

期望返回：

```json
{
  "msg": "柒客小程序API",
  "version": "v2.6.0",
  "build": "2026-05-24"
}
```

建议新增：

### `GET /health`

返回：

```json
{
  "status": "ok",
  "database": "ok 或 error",
  "version": "..."
}
```

---

## 7.2 用户注册登录模块

### 相关接口

```text
POST /register
POST /login
POST /refresh_login
POST /send_reset_code
POST /reset_password
POST /change_password
POST /update_user_info
GET  /user_info
```

### 功能说明

- 用户注册生成 `qike_id`
- `qike_id` 格式大致为：`R26 + 月份 + 4位序号`
- 登录支持手机号或邮箱
- 密码当前使用 MD5 哈希，建议未来升级为 bcrypt
- 登录会更新 `last_active_time`
- 登录日志写入 `login_log`
- 支持邮箱验证码重置密码
- 支持修改用户基础资料

### 重建注意

- 需要兼容旧用户密码，因为旧密码可能是 MD5 或明文兼容逻辑
- 不要强制所有用户重新注册
- 迁移旧库时必须保留 `qike_id`

---

## 7.3 会员与支付模块

### 相关接口

```text
GET  /payment_status
POST /create_payment_order
POST /confirm_payment
POST /confirm_payment_manual
POST /create_payment
POST /check_member
```

### 功能说明

- 创建会员支付订单
- 根据 payment_type 区分月卡/年卡等
- 支付确认后更新用户 `member_expire_time`
- 支持手动支付确认
- 可能通过飞书通知管理员

### 数据表

```text
payment_orders
payment_confirmations
user.member_expire_time
```

### 重建注意

当前看起来不是完整支付网关接入，更像手动确认模式。重建时不要误接微信支付，除非明确要求。

---

## 7.4 积分系统

### 相关接口

```text
POST /change_points
POST /get_point_records
POST /get_points
POST /points_transfer
GET  /get_exchange_products
POST /exchange_product
POST /get_exchange_orders
```

### 功能说明

- 用户拥有积分 `user.points`
- 积分变动记录写入 `point_records`
- 积分规则来自 `ai_prompts/points_config.json`
- 支持兑换商品

### 商品示例

```text
柒客周边贴纸
钛青春徽章
七钛基金纪念品
VIP月卡
柒客定制T恤
```

### 重建注意

- 积分扣减要保证不能小于 0
- 积分流水必须记录余额
- 兑换订单写入 `exchange_orders`

---

## 7.5 党团认证模块

### 相关接口

```text
POST /party_member_certify
POST /get_party_status
POST /party_member_certification
```

### 功能说明

- 用户上传认证图片
- 更新 `user.is_party_member`
- 记录 `party_certified_at`
- 保存 `party_certificate_image`

---

## 7.6 港湾求助 / 消息模块

### 相关接口

```text
POST /send_harbor_message
POST /send_reply_message
POST /get_messages
POST /mark_read
```

### 功能说明

- 用户提交求助消息
- 消息写入 `message`
- 同时通过飞书机器人通知管理员
- 管理员可回复用户
- 用户可拉取消息和标记已读

### 求助分类

```text
emotion: 情绪疏导
info: 信息困境
confusion: 困惑与思考
sideline: 副业探索
planning: 规划与方向
```

---

## 7.7 举报、志愿者、共创反馈模块

### 相关接口

```text
POST /submit_report
POST /create_report
POST /submit_volunteer_application
POST /submit_volunteer
POST /submit_co_create_feedback
```

### 功能说明

- 举报投诉写入 `reports`
- 志愿者申请写入 `volunteer_applications`
- 共创反馈写入 `co_create_feedback`
- 均会通过飞书机器人通知管理员

### 分类

举报分类：

```text
staff
member
activity
other
content
ad
```

志愿者分类：

```text
emotion
career
info
side
plan
listen
startup
industry
```

共创反馈分类：

```text
suggestion
feature
cooperate
join
```

---

## 7.8 图片上传模块

### 相关接口

```text
POST /upload_image
```

### 请求方式

`multipart/form-data`

字段：

```text
image: 文件
qike_id: 用户ID
```

### 返回

```json
{
  "code": 0,
  "url": "https://api.seventispace.xyz/uploads/xxx.jpg"
}
```

### 重建注意

- 短期可以用本地 `uploads/`
- 必须挂载静态目录 `/uploads`
- 长期建议接对象存储
- 文件名建议使用 `qike_id + uuid`

---

## 7.9 后台管理系统

后台使用 Jinja2 模板，不是前后端分离。

### 相关页面

```text
GET  /admin
GET  /admin/login
POST /admin/login
GET  /admin/logout
GET  /admin/users
GET  /admin/payments
GET  /admin/messages
GET  /admin/reports
GET  /admin/volunteers
GET  /admin/feedback
GET  /admin/user/{qike_id}
GET  /admin/system_activity
GET  /admin/ai_prompts
GET  /admin/points_config
GET  /admin/notifications
GET  /admin/search_users
GET  /admin/diaries_v2
GET  /admin/diary_detail/{diary_id}
POST /admin/diary_decrypt
GET  /admin/life_system
```

### 模板文件

```text
templates/_sidebar.html
templates/dashboard.html
templates/login.html
templates/users.html
templates/user_detail.html
templates/payments.html
templates/messages.html
templates/reports.html
templates/volunteers.html
templates/feedback.html
templates/ai_prompts.html
templates/points_config.html
templates/notifications.html
templates/list_page.html
```

### 登录方式

当前后台用 cookie：

```text
admin_logged_in=true
```

生产建议：

- 使用 session 或 JWT
- cookie 设置 secure、httponly、samesite
- 后台密码从环境变量读取

---

## 7.10 AI Prompt 管理

### 相关接口

```text
GET  /admin/ai_prompts
GET  /admin/ai_prompts/get
POST /admin/ai_prompts/save
GET  /admin/points_config
GET  /admin/points_config/get
POST /admin/points_config/save
```

### 文件

```text
ai_prompts/diary_analysis.txt
ai_prompts/diary_question.txt
ai_prompts/diary_title.txt
ai_prompts/life_system.txt
ai_prompts/life_system_config.json
ai_prompts/points_config.json
ai_prompts/question_bank.json
```

### 重建注意

Zeabur 容器文件系统可能不是持久化的。如果后台修改 prompt 后希望长期保存，应：

- 使用数据库保存 prompt；或
- 使用对象存储；或
- 使用 Zeabur 持久化存储能力；或
- 改为 Git 管理，不在线修改。

---

## 7.11 人生系统 / 日记 V2 模块

这是当前后端较复杂的核心模块。

### 相关接口

```text
POST /diary_v2/submit
POST /diary_v2/list
POST /diary_v2/detail
POST /diary_v2/delete
POST /diary_v2/reanalyze
POST /diary_v2/get_question
POST /diary_v2/import
GET  /life_system/status
POST /life_system/diaries_by_category
GET  /life_system/config
GET  /life_system/dimension_desc
GET  /life_system/advice
POST /life_system/guidance/complete
GET  /life_system/profile
GET  /diary/ai_questions
GET  /diary_v2/question_categories
```

### 功能说明

- 用户提交日记
- 日记正文使用 Fernet 加密保存
- AI 对日记做分析
- 分析内容包括：
  - 分类
  - 子分类
  - 关键词
  - 情绪倾向
  - 情绪分数
  - 摘要
  - 深度洞察
  - 人生系统标签
  - 进度贡献
- 人生系统进度根据日记数量和 AI 分析累积
- 提供人生系统阶段、维度、建议、画像
- 支持 AI 提问引导
- 支持历史导入

### 数据表

```text
diaries_v2
diary_ai_analysis
life_system_progress
guidance_records
```

### 人生系统阶段

默认阶段：

```text
awakening: 觉醒期
exploring: 探索期
growing: 成长期
illuminating: 洞察期
transcending: 超越期
```

### 重建注意

- `DIARY_ENCRYPT_KEY` 必须保持一致
- AI 失败不能影响日记保存
- AI 分析建议异步执行
- AI 结果应有失败状态
- 不要在 HTTP 请求里长时间阻塞等待 AI

---

## 7.12 通知系统

### 相关接口

```text
POST /get_notification_unread_count
POST /get_unread_count
POST /get_notifications
POST /mark_notification_read
POST /mark_all_notifications_read
POST /delete_notification
POST /admin/send_notification
POST /admin/handle_item
GET  /admin/notifications
```

### 功能说明

- 管理员可以发送通知给用户
- 用户可以拉取通知
- 支持未读数
- 支持标记已读
- 支持删除通知
- 支持处理后台事项

### 数据表

```text
notification
```

---

## 8. 兼容旧前端的别名接口

当前代码为了兼容小程序旧调用，保留了很多别名接口：

```text
POST /diary_sign_in
POST /get_user_info
POST /check_member
POST /create_payment
POST /points_transfer
POST /party_member_certification
POST /submitReport
POST /submit_volunteer
POST /get_points
POST /create_report
POST /system_activity_status
POST /apply_system_activity
```

重建时必须保留这些接口，否则旧版小程序可能报错。

原则：

- 新接口可以更规范
- 旧接口必须兼容
- 返回格式尽量保持 `code/msg/data` 风格

---

## 9. 返回格式规范

当前接口大多返回：

成功：

```json
{
  "code": 0,
  "msg": "成功",
  "data": {}
}
```

失败：

```json
{
  "code": -1,
  "msg": "错误原因"
}
```

重建时建议继续兼容这个格式，避免小程序前端大改。

---

## 10. Zeabur 崩溃的重点排查方向

如果 Zeabur 服务构建成功但运行崩溃，优先检查：

### 10.1 数据库环境变量是否缺失

检查 Zeabur 后端服务 Variables：

```text
MYSQL_HOST
MYSQL_PORT
MYSQL_USER
MYSQL_PASSWORD
MYSQL_DATABASE
```

### 10.2 数据库是否允许后端访问

Zeabur 内部服务最好使用 Zeabur 提供的内网连接变量，而不是公网地址。

### 10.3 启动时建表是否失败

原代码会在 import 时执行建表。如果 user 表不存在或某些 ALTER TABLE 失败，可能崩溃。

### 10.4 `user` 表是否缺失

这是最关键的问题之一。很多逻辑依赖 `user` 表，但当前自动建表代码未完整创建 `user` 表。

### 10.5 依赖是否缺失

必须安装：

```text
python-multipart
cryptography
jinja2
pymysql
requests
```

### 10.6 路径问题

不能再使用：

```text
/home/firebot/weapp
```

必须使用相对路径。

---

## 11. 推荐让 AI / Zeabur 重建时的提示词

可以把下面这段直接给 Zeabur AI 或代码生成 AI：

```text
请基于本文档重建一个适合 Zeabur 部署的 FastAPI 后端。

要求：
1. 使用 Python FastAPI + Uvicorn + PyMySQL + Jinja2。
2. 启动命令必须兼容 Zeabur：uvicorn main:app --host 0.0.0.0 --port $PORT。
3. 所有配置必须从环境变量读取，不能硬编码密钥。
4. 数据库连接使用 MYSQL_HOST、MYSQL_PORT、MYSQL_USER、MYSQL_PASSWORD、MYSQL_DATABASE。
5. 服务启动时即使数据库暂时不可用，也不能直接崩溃，应记录日志，并通过 /health 返回数据库状态。
6. 保留原小程序接口路径和返回格式，尤其是 register/login/user_info/payment/points/diary_v2/life_system/notification/admin 等接口。
7. 保留旧别名接口：/diary_sign_in、/get_user_info、/check_member、/create_payment、/points_transfer、/party_member_certification、/submitReport、/submit_volunteer、/get_points、/create_report、/system_activity_status、/apply_system_activity。
8. 保留 Jinja2 后台页面：/admin、/admin/login、/admin/users、/admin/payments、/admin/messages、/admin/reports、/admin/volunteers、/admin/feedback、/admin/notifications、/admin/diaries_v2、/admin/life_system。
9. 支持 uploads 静态目录，/upload_image 上传后返回 PUBLIC_BASE_URL + /uploads/filename。
10. 日记加密使用 Fernet，key 从 DIARY_ENCRYPT_KEY 读取，必须兼容历史数据。
11. AI 接口从 AI_API_BASE、AI_API_KEY、AI_MODEL_CHAT、AI_MODEL_VISION 读取。
12. 飞书通知从 FEISHU_* 环境变量读取。
13. SMTP 邮件从 SMTP_* 环境变量读取。
14. 提供 requirements.txt、zeabur.json、.env.example、README.md。
15. 提供完整 schema.sql，尤其要补齐 user 表。
16. 不要依赖 /home/firebot/weapp 等 Linux 绝对路径。
17. 所有接口异常要捕获，返回 {code:-1,msg:"..."}，并在日志输出 traceback。
```

---

## 12. 数据迁移步骤

### 12.1 旧服务器导出

登录旧服务器后执行：

```bash
mysqldump -u weappuser -p --default-character-set=utf8mb4 weapp > weapp.sql
```

如果权限不足，使用 root：

```bash
mysqldump -u root -p --default-character-set=utf8mb4 weapp > weapp.sql
```

### 12.2 本地下载

```powershell
scp root@旧服务器IP:/root/weapp.sql E:\weixinapp\weapp\weapp.sql
```

或：

```powershell
scp firebot@旧服务器IP:/home/firebot/weapp.sql E:\weixinapp\weapp\weapp.sql
```

### 12.3 导入 Zeabur MySQL

```powershell
mysql -h ZEABUR_MYSQL_HOST -P ZEABUR_MYSQL_PORT -u ZEABUR_MYSQL_USER -p ZEABUR_MYSQL_DATABASE < E:\weixinapp\weapp\weapp.sql
```

导入完成后检查表：

```sql
SHOW TABLES;
SELECT COUNT(*) FROM user;
```

---

## 13. 域名与小程序配置

### 13.1 推荐继续使用原域名

```text
https://api.seventispace.xyz
```

操作：

1. 在 Zeabur 后端服务绑定 `api.seventispace.xyz`
2. 根据 Zeabur 提示设置 DNS CNAME
3. 等 SSL 证书生效
4. 设置环境变量：

```env
PUBLIC_BASE_URL=https://api.seventispace.xyz
```

### 13.2 微信小程序后台

必须在微信公众平台配置 request 合法域名：

```text
https://api.seventispace.xyz
```

如果改用 Zeabur 默认域名，则也要加入合法域名。

---

## 14. 推荐上线验证清单

按顺序验证：

1. `GET /health` 返回服务正常
2. `GET /` 返回版本信息
3. `GET /admin/login` 能打开后台登录页
4. 后台能登录
5. 后台首页能显示用户数
6. `POST /login` 小程序登录正常
7. `GET /user_info` 用户信息正常
8. `GET /payment_status` 会员状态正常
9. `POST /upload_image` 图片上传正常
10. `POST /diary_v2/submit` 日记提交正常
11. AI 分析失败时不影响日记保存
12. 飞书通知正常
13. 邮箱验证码正常
14. 微信小程序真机请求不报合法域名错误

---

## 15. 未来如何用 AI 调试迭代

建议使用 GitHub + Zeabur 自动部署工作流：

```text
本地让 AI 修改代码
-> 本地简单测试
-> git commit
-> git push
-> Zeabur 自动重新部署
-> 查看 Zeabur Logs
-> 把报错日志发给 AI 修复
```

不要直接在 Zeabur 容器里改代码，因为容器重建后修改会丢失。

### 15.1 每次报错给 AI 的信息

请提供：

```text
1. Zeabur Logs 里的完整 traceback
2. 访问的接口路径
3. 请求参数
4. 返回结果
5. 最近改动了什么
```

### 15.2 建议新增调试能力

重建后建议增加这些接口或机制：

```text
GET /health
GET /debug/config       只显示配置是否存在，不显示密钥原文
GET /debug/db          检查数据库连接和关键表
GET /debug/routes      输出已注册路由
```

注意：debug 接口必须加 ADMIN_TOKEN 或只在非生产环境启用。

### 15.3 日志建议

使用 Python logging，不要只用 print。

日志至少包含：

- 请求路径
- 数据库错误
- AI 调用错误
- 飞书通知错误
- SMTP 错误
- 上传文件错误

---

## 16. 安全建议

当前旧代码中曾经硬编码过密钥。如果代码上传过公共 GitHub，建议立即轮换：

- AI API Key
- 飞书 App Secret
- 飞书 Webhook
- SMTP 授权码
- 数据库密码
- ADMIN_PASSWORD
- ADMIN_TOKEN

并确保：

- `.env` 不上传 GitHub
- GitHub 仓库设为 Private
- Zeabur Variables 中保存真实密钥
- README / 文档中不要写真实密钥

---

## 17. 最小可用版本要求

如果先不完整重构，只要求快速上线，最小可用版本必须包含：

1. `GET /`
2. `GET /health`
3. `POST /register`
4. `POST /login`
5. `GET /user_info`
6. `GET /payment_status`
7. `POST /upload_image`
8. `POST /diary_v2/submit`
9. `POST /diary_v2/list`
10. `GET /life_system/status`
11. `GET /admin/login`
12. `GET /admin`
13. MySQL 连接和 user 表兼容
14. Zeabur `$PORT` 启动
15. 所有密钥环境变量化

其它功能可以逐步补齐。

---

## 18. 结论

这个后端不是单纯“上传代码即可运行”的项目，因为它强依赖旧 MySQL 数据库、旧表结构、旧密钥和旧域名。Zeabur 上重建成功的关键是：

1. 先把数据库迁移到 Zeabur MySQL
2. 补齐 `user` 表和所有业务表结构
3. 所有配置环境变量化
4. 启动时不要因为数据库异常直接崩溃
5. 保留旧小程序接口路径和返回格式
6. 绑定 `api.seventispace.xyz` 或同步修改小程序合法域名

只要按本文档重建，服务会比原来的 FRP 方案稳定很多，也更适合后续用 AI 持续迭代。
