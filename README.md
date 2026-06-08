# 七钛空间后端 Zeabur 部署包

这个文件夹是从原 Linux 服务器后端整理出来的 Zeabur 部署版本。

## 文件说明

- `main.py`：FastAPI 后端入口，已改成适配 Zeabur 的相对路径和环境变量。
- `templates/`：后台管理页面模板。
- `ai_prompts/`：AI 提示词和积分配置。
- `uploads/`：上传图片目录；Zeabur 普通容器重启/重建时本地文件可能丢失，重要图片建议后续迁移到对象存储。
- `requirements.txt`：Python 依赖。
- `zeabur.json` / `Procfile`：Zeabur 启动配置。
- `.env.example`：需要在 Zeabur Variables 中配置的环境变量模板。

## Zeabur 部署步骤

1. 把整个 `zeabur` 文件夹上传到 GitHub 仓库，或在 Zeabur 里选择从本地/GitHub 部署。
2. 在 Zeabur 新建一个 Python 服务，根目录选择这个 `zeabur` 文件夹。
3. 如果没有云数据库，在 Zeabur 项目里再创建一个 MySQL 服务。
4. 把 MySQL 服务给出的 Host、Port、User、Password、Database 填到后端服务的 Variables：
   - `MYSQL_HOST`
   - `MYSQL_PORT`
   - `MYSQL_USER`
   - `MYSQL_PASSWORD`
   - `MYSQL_DATABASE`
5. 按 `.env.example` 补齐其它变量，尤其是：
   - `PUBLIC_BASE_URL`：你的后端公网域名，比如 `https://api.seventispace.xyz`
   - `DIARY_ENCRYPT_KEY`：必须和旧服务器一致
   - `AI_API_KEY`
   - `SMTP_PASSWORD`
   - `FEISHU_APP_SECRET`
   - `FEISHU_WEBHOOK`
6. 部署后访问：
   - `/`：健康检查
   - `/admin/login`：后台登录页

## 重要迁移提醒

### 1. 数据库必须迁移

原服务连接的是本机 MySQL：`127.0.0.1 / weappuser / weapp`。Zeabur 容器里没有旧数据库，所以必须把旧 Linux 服务器的 MySQL 数据导出，再导入 Zeabur MySQL。

旧服务器导出示例：

```bash
mysqldump -u weappuser -p weapp > weapp.sql
```

Zeabur MySQL 导入方式可以用本地 MySQL 客户端或 Zeabur 控制台提供的连接信息导入。

### 2. 小程序接口域名要换

如果你继续用 `api.seventispace.xyz`，需要把这个域名 CNAME/解析到 Zeabur 提供的域名，并在 Zeabur 绑定自定义域名。

如果使用 Zeabur 默认域名，则小程序前端 API 地址也要改成 Zeabur 的 HTTPS 地址，并在微信小程序后台配置 request 合法域名。

### 3. FRP 不需要迁移

Zeabur 自带公网访问，不需要 `frp_0.58.1_linux_amd64`、`frp.service`、`cert.pem`、`key.pem`。

### 4. 上传图片持久化

当前仍然写入本地 `uploads/`。Zeabur 容器重建后本地上传文件可能丢失。短期可用，长期建议改成七牛云、腾讯云 COS、阿里 OSS 或 S3/R2。
