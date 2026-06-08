# Zeabur 从零重新配置清单

这份清单用于把当前本地旧后端迁移到 Zeabur。你不要把整个 `E:\weixinapp\weapp` 根目录上传，因为根目录里包含旧 Linux 服务器文件、FRP、证书、systemd 脚本和数据库导出文件。

真正要上传和部署的是：

```text
E:\weixinapp\weapp\zeabur
```

---

## 1. 当前迁移状态

你已经完成：

- 旧 MySQL 数据库已导出为 `weapp.sql`
- `weapp.sql` 已通过 MySQL Workbench 导入 Zeabur MySQL
- Zeabur MySQL 里已经有数据库 `qitai`
- 截图显示 `qitai` 里已有 12 张数据表

接下来要做的是：

- 用 `zeabur` 子目录重新创建/部署后端服务
- 配置后端服务环境变量
- 后端连接 Zeabur MySQL 的 `qitai` 数据库
- 用 Zeabur 临时域名测试
- 最后再绑定 `api.seventispace.xyz`

---

## 2. 不要上传的旧服务器文件

这些文件/目录不要部署到 Zeabur：

```text
E:\weixinapp\weapp\frp_0.58.1_linux_amd64
E:\weixinapp\weapp\cert.pem
E:\weixinapp\weapp\key.pem
E:\weixinapp\weapp\fastapi.service
E:\weixinapp\weapp\frp.service
E:\weixinapp\weapp\restart.sh
E:\weixinapp\weapp\weapp.sql
E:\weixinapp\weapp\_archived
```

原因：

- FRP 在 Zeabur 不需要
- 证书由 Zeabur 自动处理
- systemd 服务文件在 Zeabur 不使用
- `weapp.sql` 是数据库备份，不应该上传到代码仓库
- `_archived` 是历史备份和旧代码，不是运行必需

---

## 3. 应该上传的部署目录

只上传这个目录：

```text
E:\weixinapp\weapp\zeabur
```

目录内容应该是：

```text
zeabur/
  ├─ main.py
  ├─ requirements.txt
  ├─ zeabur.json
  ├─ Procfile
  ├─ .gitignore
  ├─ .env.example
  ├─ README.md
  ├─ SERVER_BACKEND_FULL_SPEC.md
  ├─ ZEABUR_SETUP_CHECKLIST.md
  ├─ templates/
  ├─ ai_prompts/
  └─ uploads/
```

核心运行文件：

- `main.py`：FastAPI 后端
- `requirements.txt`：Python 依赖
- `zeabur.json`：Zeabur 构建和启动命令
- `templates/`：后台管理页面
- `ai_prompts/`：AI 提示词和积分配置
- `uploads/`：上传文件目录占位

---

## 4. Zeabur 项目从零配置步骤

### 第一步：保留或重新创建 MySQL 服务

你已经有 Zeabur MySQL，并且数据库叫：

```text
qitai
```

先不要删 MySQL 服务。

进入 MySQL 服务，确认：

```sql
USE qitai;
SHOW TABLES;
SELECT COUNT(*) FROM user;
```

如果 `user` 表有数据，说明数据库迁移成功。

---

### 第二步：重新创建后端服务

在 Zeabur 项目里：

1. Add Service
2. 选择 GitHub 或上传部署
3. 根目录选择 `zeabur`
4. 如果 Zeabur 让你选择部署方式，优先选择 `Dockerfile`
5. 确认它识别到 `zeabur/Dockerfile`
6. 不要让它只靠 FastAPI 自动识别启动

当前已经提供 `Dockerfile`：

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080}"]
```

当前启动命令是：

```bash
uvicorn main:app --host 0.0.0.0 --port $PORT
```

如果 Zeabur 后台有 Run Command，就手动填：

```bash
uvicorn main:app --host 0.0.0.0 --port $PORT
```

如果 Zeabur 后台有 Health Check Path，填：

```text
/health
```

---

## 5. 后端服务必须配置的环境变量

进入 Zeabur 的后端服务，不是 MySQL 服务。

打开：

```text
环境变量 / Variables
```

配置下面这些。

---

### 5.1 数据库变量

你的数据库名已经是：

```text
qitai
```

所以必须填：

```env
MYSQL_DATABASE=qitai
```

完整示例：

```env
MYSQL_HOST=Zeabur MySQL 内网 Host 或公网 Host
MYSQL_PORT=3306 或 Zeabur 公网端口
MYSQL_USER=root
MYSQL_PASSWORD=你的 Zeabur MySQL 密码
MYSQL_DATABASE=qitai
```

优先级：

```text
后端服务在 Zeabur 内部连接 MySQL：优先用 Internal Host
你本地 Workbench 连接 MySQL：使用 Public Host
```

如果你不确定，先用 Workbench 成功连接时的这组：

```env
MYSQL_HOST=47.102.131.21
MYSQL_PORT=31032
MYSQL_USER=root
MYSQL_PASSWORD=你的 Zeabur MySQL 密码
MYSQL_DATABASE=qitai
```

跑通后再考虑换成 Zeabur 内网 Host。

---

### 5.2 基础变量

先用 Zeabur 临时域名：

```env
PUBLIC_BASE_URL=https://你的后端服务.zeabur.app
ENV=production
```

等绑定正式域名后，再改成：

```env
PUBLIC_BASE_URL=https://api.seventispace.xyz
```

---

### 5.3 管理后台变量

```env
ADMIN_USERNAME=damowang
ADMIN_PASSWORD=damowang
ADMIN_TOKEN=admin_secret_token_change_me
```

上线后建议改成更强密码。

---

### 5.4 日记加密变量

这个必须和旧服务器一致，否则历史加密日记无法解密：

```env
DIARY_ENCRYPT_KEY=7tKSpCeN3wLm9QxRvFp2gHj8nZyTbD6eW4fA1iUoIkM=
```

---

### 5.5 AI 变量

```env
AI_API_BASE=https://api.siliconflow.cn/v1
AI_API_KEY=你的硅基流动 API Key
AI_MODEL_CHAT=deepseek-ai/DeepSeek-V4-Flash
AI_MODEL_VISION=deepseek-ai/DeepSeek-V4-Flash
```

---

### 5.6 SMTP 邮件变量

```env
SMTP_HOST=smtp.163.com
SMTP_PORT=465
SMTP_USER=seventispace@163.com
SMTP_PASSWORD=你的 163 邮箱授权码
SMTP_FROM_NAME=七钛空间
```

---

### 5.7 飞书变量

```env
FEISHU_APP_ID=cli_a9458a51ae799bd6
FEISHU_APP_SECRET=你的飞书应用 Secret
FEISHU_APP_TOKEN=VsTqbQoxSa9haRscbv6c3dKqn9f
FEISHU_TABLE_ID=tblSouFBKBa3oEcW
FEISHU_WEBHOOK=你的飞书机器人 Webhook
```

---

## 6. 最小启动变量

如果你只是想先让后端启动，至少需要：

```env
MYSQL_HOST=...
MYSQL_PORT=...
MYSQL_USER=...
MYSQL_PASSWORD=...
MYSQL_DATABASE=qitai
PUBLIC_BASE_URL=https://你的后端服务.zeabur.app
DIARY_ENCRYPT_KEY=7tKSpCeN3wLm9QxRvFp2gHj8nZyTbD6eW4fA1iUoIkM=
```

其它 AI、SMTP、飞书变量缺失时，相关功能可能不可用，但理论上不应该影响基础启动。

---

## 7. 重新部署后测试顺序

### 7.1 测试首页

访问：

```text
https://你的后端服务.zeabur.app/
```

期望返回类似：

```json
{
  "msg": "✅ 柒客小程序API v2.6.0-zeabur",
  "version": "v2.6.0-zeabur",
  "build": "2026-05-24"
}
```

---

### 7.2 测试后台登录

访问：

```text
https://你的后端服务.zeabur.app/admin/login
```

默认登录：

```text
账号：damowang
密码：damowang
```

---

### 7.3 测试数据库是否连接成功

登录后台后看：

- 用户列表
- 支付记录
- 消息
- 举报
- 反馈
- 日记

如果能看到旧数据，说明后端已经连上 `qitai`。

---

### 7.4 测试小程序接口

优先测试：

```text
POST /login
GET /user_info
GET /payment_status
POST /diary_v2/list
POST /get_points
```

---

## 8. 如果后端仍然崩溃

去 Zeabur 后端服务的 Logs，复制完整报错。

优先看这些关键词：

```text
pymysql.err.OperationalError
Access denied
Unknown database
Table 'qitai.user' doesn't exist
No module named
/home/firebot/weapp
cryptography.fernet.InvalidToken
```

常见原因：

| 报错 | 原因 | 处理 |
|---|---|---|
| `Access denied` | 数据库账号或密码错误 | 检查 `MYSQL_USER`、`MYSQL_PASSWORD` |
| `Unknown database` | 数据库名填错 | 改成 `MYSQL_DATABASE=qitai` |
| `Table ... doesn't exist` | SQL 没导入目标库 | 检查 `qitai` 表 |
| `Connection refused` | Host/Port 错 | 换 Public Host 或 Internal Host |
| `/home/firebot/weapp` | 还有旧绝对路径 | 修代码为相对路径 |
| `No module named` | 依赖缺失 | 补 `requirements.txt` |

---

## 9. 正式域名切换

等 Zeabur 临时域名全部测试通过，再操作正式域名。

### 9.1 Zeabur 绑定域名

在后端服务里添加：

```text
api.seventispace.xyz
```

Zeabur 会给 DNS 配置提示，一般是 CNAME。

### 9.2 域名 DNS 修改

在你的域名服务商后台，把：

```text
api.seventispace.xyz
```

指向 Zeabur 提供的域名。

### 9.3 修改环境变量

正式域名生效后，把：

```env
PUBLIC_BASE_URL=https://你的后端服务.zeabur.app
```

改成：

```env
PUBLIC_BASE_URL=https://api.seventispace.xyz
```

然后重新部署。

---

## 10. 微信小程序配置

如果继续使用：

```text
https://api.seventispace.xyz
```

小程序代码可能不用改。

但需要确认微信公众平台里有合法域名：

```text
https://api.seventispace.xyz
```

位置：

```text
微信公众平台 -> 开发管理 -> 开发设置 -> 服务器域名 -> request 合法域名
```

如果临时使用 Zeabur 默认域名，则也要把 Zeabur 域名加入合法域名。

---

## 11. 最推荐的迁移顺序

不要一开始就切正式域名。

推荐顺序：

```text
1. 数据库 qitai 导入完成
2. zeabur 子目录部署后端
3. 配置 MYSQL_DATABASE=qitai
4. 用 Zeabur 临时域名测试首页
5. 用 Zeabur 临时域名测试 /admin/login
6. 后台确认旧用户数据存在
7. 小程序临时改 API 地址测试
8. 测试通过后绑定 api.seventispace.xyz
9. PUBLIC_BASE_URL 改正式域名
10. 关闭旧 FRP
```

---

## 12. 后续 AI 迭代方式

后续不要在 Zeabur 容器里直接改代码。

推荐：

```text
本地修改 E:\weixinapp\weapp\zeabur
提交到 GitHub
Zeabur 自动部署
看 Zeabur Logs
把报错发给 AI 修复
```

每次报错给 AI：

```text
1. Zeabur Logs 完整 traceback
2. 访问的接口
3. 请求参数
4. 返回内容
5. 最近改了什么
```
