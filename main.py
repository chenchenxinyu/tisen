from fastapi import FastAPI, Request, Form, UploadFile, File
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import pymysql
import requests
import time
import random
import os
import uuid
import threading
import json
import csv
import re
import io
from datetime import datetime, timedelta
from starlette.responses import RedirectResponse
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

def env_str(name: str, default: str = "") -> str:
    return os.getenv(name, default)

def env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default

VERSION = "v2.6.0-zeabur"
BUILD_TIME = "2026-05-24"

# API别名路由使用的表单类
class AliasDiaryForm(BaseModel):
    qike_id: str = ""
    content: str = ""

class AliasCheckMemberForm(BaseModel):
    qike_id: str = ""

class AliasCreatePaymentForm(BaseModel):
    qike_id: str = ""
    payment_type: str = ""
    amount: str = ""

class AliasPointsTransferForm(BaseModel):
    qike_id: str = ""
    points: int = 0

class AliasPartyCertForm(BaseModel):
    qike_id: str = ""
    party_certificate_image: str = ""
    image_url: str = ""

class AliasReportForm(BaseModel):
    qike_id: str = ""
    report_type: str = ""
    description: str = ""
    evidence_url: str = ""

class AliasVolunteerForm(BaseModel):
    qike_id: str = ""
    category: str = ""
    content: str = ""

class AliasUserInfoForm(BaseModel):
    qike_id: str = ""

app = FastAPI(title="柒客小程序API")

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

class ExceptionMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        try:
            response = await call_next(request)
            return response
        except Exception as e:
            print(f"[全局异常] {request.method} {request.url.path}: {e}")
            return JSONResponse(
                status_code=500,
                content={"code": -1, "msg": "服务器内部错误，请稍后重试"}
            )

app.add_middleware(ExceptionMiddleware)

# 配置模板
from jinja2 import Environment, FileSystemLoader
template_env = Environment(loader=FileSystemLoader(str(BASE_DIR / "templates")))

import hashlib

from cryptography.fernet import Fernet
import base64, json

DIARY_ENCRYPT_KEY = env_str("DIARY_ENCRYPT_KEY", "7tKSpCeN3wLm9QxRvFp2gHj8nZyTbD6eW4fA1iUoIkM=").encode("utf-8")
_diary_cipher = Fernet(DIARY_ENCRYPT_KEY)

def diary_encrypt(plaintext: str) -> str:
    return _diary_cipher.encrypt(plaintext.encode('utf-8')).decode('utf-8')

def diary_decrypt(ciphertext: str) -> str:
    try:
        return _diary_cipher.decrypt(ciphertext.encode('utf-8')).decode('utf-8')
    except Exception:
        return '[解密失败]'

AI_CONFIG = {
    "api_base": env_str("AI_API_BASE", "https://api.siliconflow.cn/v1"),
    "api_key": env_str("AI_API_KEY", "sk-wnvsagpnedfrdwsguwpiqjoratqnqffdnvyksubimnspfcza"),
    "model_chat": env_str("AI_MODEL_CHAT", "deepseek-ai/DeepSeek-V4-Flash"),
    "model_vision": env_str("AI_MODEL_VISION", "deepseek-ai/DeepSeek-V4-Flash")
}

LIFE_SYSTEM_CONFIG = {
    "stages": [
        {"key": "awakening", "name": "觉醒期", "icon": "🌱", "threshold": 0, "desc": "开始记录，认识自己"},
        {"key": "exploring", "name": "探索期", "icon": "🔍", "threshold": 3, "desc": "持续记录，发现模式"},
        {"key": "growing", "name": "成长期", "icon": "🌿", "threshold": 10, "desc": "深度反思，形成认知"},
        {"key": "illuminating", "name": "洞察期", "icon": "💡", "threshold": 25, "desc": "AI提炼，获得洞见"},
        {"key": "transcending", "name": "超越期", "icon": "🦋", "threshold": 50, "desc": "人生系统指南成型"}
    ],
    "max_progress": 100
}

AI_PROMPTS_DIR = BASE_DIR / "ai_prompts"

def _load_ai_prompt(filename: str) -> str:
    filepath = AI_PROMPTS_DIR / filename
    if filepath.exists():
        return filepath.read_text(encoding='utf-8')
    return ""

def _load_ai_json(filename: str) -> dict:
    filepath = AI_PROMPTS_DIR / filename
    if filepath.exists():
        return json.loads(filepath.read_text(encoding='utf-8'))
    return {}

def _get_life_system_config() -> dict:
    return _load_ai_json("life_system_config.json") or LIFE_SYSTEM_CONFIG

def _get_question_bank() -> dict:
    return _load_ai_json("question_bank.json")

def _get_points_config() -> dict:
    return _load_ai_json("points_config.json")

def _award_points(conn, cursor, qike_id: str, rule_key: str, override_points: float = None, description: str = "") -> dict:
    config = _get_points_config()
    rules = config.get("rules", {})
    limits = config.get("limits", {})
    rule = rules.get(rule_key, {})

    if not rule:
        return {"success": False, "msg": f"积分规则 {rule_key} 不存在"}

    if not rule.get("enabled", True):
        return {"success": False, "msg": f"积分规则 {rule_key} 已禁用"}

    points = override_points if override_points is not None else rule.get("points", 0)

    max_limit = limits.get("max_per_transaction", 1000)
    min_limit = limits.get("min_per_transaction", -500)
    if points > max_limit or points < min_limit:
        return {"success": False, "msg": f"积分变动超出范围: {min_limit} ~ {max_limit}"}

    cursor.execute("SELECT points FROM user WHERE qike_id=%s", (qike_id,))
    pts_row = cursor.fetchone()
    if not pts_row:
        return {"success": False, "msg": "用户不存在"}

    current_points = float(pts_row[0]) if pts_row[0] else 0.0
    new_points = current_points + points

    if new_points < 0:
        return {"success": False, "msg": "积分不足"}

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("UPDATE user SET points=%s WHERE qike_id=%s", (round(new_points, 2), qike_id))

    desc = description or rule.get("name", rule_key)
    try:
        cursor.execute("""
            INSERT INTO point_records (qike_id, change_type, points, balance, description, created_at)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (qike_id, rule_key, round(points, 2), round(new_points, 2), desc, now_str))
    except Exception as e:
        print(f"[积分] 记录写入失败: {e}")

    return {"success": True, "points": round(points, 2), "balance": round(new_points, 2), "rule": rule_key}

SMTP_CONFIG = {
    "host": env_str("SMTP_HOST", "smtp.163.com"),
    "port": env_int("SMTP_PORT", 465),
    "user": env_str("SMTP_USER", "seventispace@163.com"),
    "password": env_str("SMTP_PASSWORD", "XETvTsnXAP5f6v3G"),
    "from_name": env_str("SMTP_FROM_NAME", "七钛空间")
}

CODE_EXPIRE_MINUTES = 10
CODE_RESEND_SECONDS = 60

def hash_password(pwd: str) -> str:
    return hashlib.md5(pwd.encode()).hexdigest()

def send_email(to_addr: str, subject: str, body: str):
    import smtplib
    from email.mime.text import MIMEText
    from email.mime.multipart import MIMEMultipart
    from email.utils import formataddr
    from email.header import Header
    msg = MIMEMultipart()
    msg["From"] = formataddr((str(Header(SMTP_CONFIG['from_name'], 'utf-8')), SMTP_CONFIG['user']))
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "html", "utf-8"))
    try:
        server = smtplib.SMTP_SSL(SMTP_CONFIG["host"], SMTP_CONFIG["port"])
        server.login(SMTP_CONFIG["user"], SMTP_CONFIG["password"])
        server.sendmail(SMTP_CONFIG["user"], [to_addr], msg.as_string())
        server.quit()
        return True
    except Exception as e:
        print(f"[邮件] 发送失败: {e}")
        return False

# 管理员账号密码
ADMIN_USERNAME = env_str("ADMIN_USERNAME", "damowang")
ADMIN_PASSWORD = env_str("ADMIN_PASSWORD", "damowang")

@app.get("/")
def home():
    return {
        "msg": f"✅ 柒客小程序API {VERSION} ({BUILD_TIME})",
        "version": VERSION,
        "build": BUILD_TIME
    }

APP_ID = env_str("FEISHU_APP_ID", "cli_a9458a51ae799bd6")
APP_SECRET = env_str("FEISHU_APP_SECRET", "CjmVH7YNQKSUdqBxap2JmehW5utt3x1d")
APP_TOKEN = env_str("FEISHU_APP_TOKEN", "VsTqbQoxSa9haRscbv6c3dKqn9f")
TABLE_ID = env_str("FEISHU_TABLE_ID", "tblSouFBKBa3oEcW")

LOGIN_EXPIRE_DAYS = 10

DB_CONFIG = {
    "host": env_str("MYSQL_HOST", env_str("DB_HOST", "127.0.0.1")),
    "user": env_str("MYSQL_USER", env_str("DB_USER", "weappuser")),
    "password": env_str("MYSQL_PASSWORD", env_str("DB_PASSWORD", "1234qwer")),
    "database": env_str("MYSQL_DATABASE", env_str("DB_NAME", "weapp")),
    "port": env_int("MYSQL_PORT", env_int("DB_PORT", 3306)),
    "charset": "utf8mb4"
}

FEISHU_WEBHOOK = env_str("FEISHU_WEBHOOK", "https://open.feishu.cn/open-apis/bot/v2/hook/f948f741-cfaa-49bb-bc0f-0707e8c35a05")

PUBLIC_BASE_URL = env_str("PUBLIC_BASE_URL", "https://api.seventispace.xyz").rstrip("/")
UPLOAD_DIR = env_str("UPLOAD_DIR", str(BASE_DIR / "uploads"))
os.makedirs(UPLOAD_DIR, exist_ok=True)
try:
    app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")
except RuntimeError:
    pass

ADMIN_TOKEN = env_str("ADMIN_TOKEN", "admin_secret_token_change_me")

def get_db():
    return pymysql.connect(**DB_CONFIG)

import atexit

_db_pool = []
_db_pool_lock = __import__('threading').Lock()
DB_POOL_MAX = 10

def _pool_get_db():
    with _db_pool_lock:
        while _db_pool:
            conn = _db_pool.pop()
            try:
                conn.ping(reconnect=True)
                return conn
            except Exception:
                try:
                    conn.close()
                except Exception:
                    pass
    return pymysql.connect(**DB_CONFIG)

def _pool_return_db(conn):
    if conn is None:
        return
    with _db_pool_lock:
        if len(_db_pool) < DB_POOL_MAX:
            try:
                conn.ping(reconnect=False)
                _db_pool.append(conn)
                return
            except Exception:
                pass
    try:
        conn.close()
    except Exception:
        pass

def _close_all_pool():
    with _db_pool_lock:
        while _db_pool:
            conn = _db_pool.pop()
            try:
                conn.close()
            except Exception:
                pass

atexit.register(_close_all_pool)

from contextlib import contextmanager

@contextmanager
def get_db_connection():
    conn = _pool_get_db()
    try:
        yield conn
    finally:
        _pool_return_db(conn)


@contextmanager
def get_conn_cursor():
    conn = _pool_get_db()
    cursor = conn.cursor()
    try:
        yield conn, cursor
    finally:
        _pool_return_db(conn)

def ensure_tables_exist():
    """确保必要的数据库表存在"""
    conn = get_db()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS diaries (
                id INT AUTO_INCREMENT PRIMARY KEY,
                diary_id VARCHAR(50) UNIQUE NOT NULL,
                qike_id VARCHAR(50) NOT NULL,
                content TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_qike_id (qike_id),
                INDEX idx_created_at (created_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS payment_confirmations (
                id INT AUTO_INCREMENT PRIMARY KEY,
                confirm_id VARCHAR(50) UNIQUE NOT NULL,
                qike_id VARCHAR(50) NOT NULL,
                payment_type VARCHAR(30) NOT NULL,
                amount VARCHAR(20) NOT NULL,
                remark VARCHAR(50),
                view_duration INT DEFAULT 0 COMMENT '查看收款码时长(毫秒)',
                status VARCHAR(20) DEFAULT 'pending' COMMENT 'pending/confirmed/rejected',
                admin_note VARCHAR(200),
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_qike_id (qike_id),
                INDEX idx_status (status),
                INDEX idx_created_at (created_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS payment_orders (
                id INT AUTO_INCREMENT PRIMARY KEY,
                order_id VARCHAR(50) UNIQUE NOT NULL,
                qike_id VARCHAR(50) NOT NULL,
                payment_type VARCHAR(30) NOT NULL,
                amount VARCHAR(20) NOT NULL,
                status VARCHAR(20) DEFAULT 'pending',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_qike_id (qike_id),
                INDEX idx_status (status)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS donations (
                id INT AUTO_INCREMENT PRIMARY KEY,
                order_id VARCHAR(50) UNIQUE NOT NULL,
                qike_id VARCHAR(50) NOT NULL,
                amount VARCHAR(20) NOT NULL,
                status VARCHAR(20) DEFAULT 'pending',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_qike_id (qike_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS point_records (
                id INT AUTO_INCREMENT PRIMARY KEY,
                qike_id VARCHAR(50) NOT NULL,
                change_type VARCHAR(50) NOT NULL,
                points INT NOT NULL,
                balance INT NOT NULL,
                description VARCHAR(200),
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_qike_id (qike_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS exchange_orders (
                id INT AUTO_INCREMENT PRIMARY KEY,
                order_id VARCHAR(50) UNIQUE NOT NULL,
                qike_id VARCHAR(50) NOT NULL,
                product_id INT NOT NULL,
                product_name VARCHAR(100) NOT NULL,
                points_cost INT NOT NULL,
                status VARCHAR(20) DEFAULT 'pending',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_qike_id (qike_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                id INT AUTO_INCREMENT PRIMARY KEY,
                report_id VARCHAR(50) UNIQUE NOT NULL,
                qike_id VARCHAR(50) NOT NULL,
                report_type VARCHAR(50) NOT NULL,
                description TEXT,
                evidence_url VARCHAR(500),
                status VARCHAR(20) DEFAULT 'pending',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_qike_id (qike_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS message (
                id INT AUTO_INCREMENT PRIMARY KEY,
                from_qikeid VARCHAR(50) NOT NULL,
                to_qikeid VARCHAR(50) NOT NULL,
                content TEXT,
                send_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                is_read TINYINT DEFAULT 0,
                INDEX idx_from_qikeid (from_qikeid),
                INDEX idx_to_qikeid (to_qikeid)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS login_log (
                id INT AUTO_INCREMENT PRIMARY KEY,
                qike_id VARCHAR(50) NOT NULL,
                nickname VARCHAR(100) NOT NULL,
                login_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                ip VARCHAR(50),
                INDEX idx_qike_id (qike_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS volunteer_applications (
                id INT AUTO_INCREMENT PRIMARY KEY,
                application_id VARCHAR(50) UNIQUE NOT NULL,
                qike_id VARCHAR(50) NOT NULL,
                category VARCHAR(50) NOT NULL,
                content TEXT,
                status VARCHAR(20) DEFAULT 'pending',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_qike_id (qike_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS co_create_feedback (
                id INT AUTO_INCREMENT PRIMARY KEY,
                feedback_id VARCHAR(50) UNIQUE NOT NULL,
                qike_id VARCHAR(50) NOT NULL,
                category VARCHAR(50) NOT NULL,
                content TEXT,
                status VARCHAR(20) DEFAULT 'pending',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_qike_id (qike_id),
                INDEX idx_status (status)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS email_verify_codes (
                id INT AUTO_INCREMENT PRIMARY KEY,
                email VARCHAR(100) NOT NULL,
                code VARCHAR(6) NOT NULL,
                purpose VARCHAR(20) NOT NULL DEFAULT 'reset_password',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                expired_at DATETIME NOT NULL,
                is_used TINYINT DEFAULT 0,
                INDEX idx_email_purpose (email, purpose),
                INDEX idx_expired_at (expired_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS system_activity_applications (
                id INT AUTO_INCREMENT PRIMARY KEY,
                qike_id VARCHAR(50) UNIQUE NOT NULL,
                nickname VARCHAR(100),
                status VARCHAR(20) DEFAULT 'pending' COMMENT 'pending/approved/rejected',
                applied_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                reviewed_at DATETIME,
                reviewer_note VARCHAR(200),
                INDEX idx_qike_id (qike_id),
                INDEX idx_status (status),
                INDEX idx_applied_at (applied_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS diaries_v2 (
                id INT AUTO_INCREMENT PRIMARY KEY,
                diary_id VARCHAR(50) UNIQUE NOT NULL,
                qike_id VARCHAR(50) NOT NULL,
                content_encrypted TEXT NOT NULL COMMENT 'AES加密的日记正文',
                mood VARCHAR(30) COMMENT '心情标签',
                tags VARCHAR(200) COMMENT '自定义标签,逗号分隔',
                word_count INT DEFAULT 0 COMMENT '字数',
                has_image TINYINT DEFAULT 0 COMMENT '是否含图片',
                image_url VARCHAR(500) COMMENT '图片地址',
                ai_analyzed TINYINT DEFAULT 0 COMMENT '0未分析 1分析中 2已完成 3失败',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                is_deleted TINYINT DEFAULT 0 COMMENT '软删除标记',
                INDEX idx_qike_id (qike_id),
                INDEX idx_created_at (created_at),
                INDEX idx_ai_analyzed (ai_analyzed),
                INDEX idx_is_deleted (is_deleted)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='人生系统日记表(加密)';
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS diary_ai_analysis (
                id INT AUTO_INCREMENT PRIMARY KEY,
                analysis_id VARCHAR(50) UNIQUE NOT NULL,
                diary_id VARCHAR(50) NOT NULL,
                qike_id VARCHAR(50) NOT NULL,
                category VARCHAR(50) COMMENT 'AI分类: 情绪/成长/社交/学习/工作/生活/其他',
                sub_categories VARCHAR(200) COMMENT '子分类,逗号分隔',
                keywords VARCHAR(300) COMMENT '提取的关键词',
                sentiment VARCHAR(20) COMMENT '情感倾向: positive/neutral/negative/mixed',
                sentiment_score DECIMAL(3,2) COMMENT '情感分数 -1~1',
                summary TEXT COMMENT 'AI提炼摘要(100字内)',
                insight TEXT COMMENT '深度洞见(人生系统相关)',
                life_system_tags VARCHAR(200) COMMENT '人生系统维度标签',
                progress_contribution DECIMAL(5,2) DEFAULT 0 COMMENT '对进度条的贡献值',
                model_used VARCHAR(50) COMMENT '使用的AI模型',
                analysis_time FLOAT COMMENT '分析耗时(秒)',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_diary_id (diary_id),
                INDEX idx_qike_id (qike_id),
                INDEX idx_category (category),
                FOREIGN KEY (diary_id) REFERENCES diaries_v2(diary_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='日记AI分析结果';
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS life_system_progress (
                id INT AUTO_INCREMENT PRIMARY KEY,
                qike_id VARCHAR(50) UNIQUE NOT NULL,
                total_diaries INT DEFAULT 0 COMMENT '总日记数',
                analyzed_diaries INT DEFAULT 0 COMMENT '已分析日记数',
                current_stage VARCHAR(30) DEFAULT 'awakening' COMMENT '当前阶段key',
                progress_value DECIMAL(5,2) DEFAULT 0 COMMENT '进度值 0-100',
                unlocked_dimensions TEXT COMMENT '已解锁维度JSON数组',
                life_guide_draft TEXT COMMENT '人生系统指南草稿(逐步积累)',
                last_diary_at DATETIME COMMENT '最后写日记时间',
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_qike_id (qike_id),
                INDEX idx_current_stage (current_stage)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='人生系统进度';
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS guidance_records (
                id INT AUTO_INCREMENT PRIMARY KEY,
                guidance_id VARCHAR(50) NOT NULL,
                qike_id VARCHAR(50) NOT NULL,
                title VARCHAR(100) NOT NULL,
                description TEXT,
                dimension VARCHAR(50) DEFAULT '',
                priority VARCHAR(20) DEFAULT 'low',
                reward_points INT DEFAULT 1,
                status VARCHAR(20) DEFAULT 'active' COMMENT 'active|completed|expired',
                completed_at DATETIME DEFAULT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_qike_id (qike_id),
                INDEX idx_status (status)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='人生系统机缘记录';
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS notification (
                id INT AUTO_INCREMENT PRIMARY KEY,
                notify_id VARCHAR(50) UNIQUE NOT NULL,
                qike_id VARCHAR(50) NOT NULL COMMENT '接收者柒客ID',
                from_type ENUM('admin','system','auto') DEFAULT 'admin' COMMENT '发送来源',
                msg_type VARCHAR(30) NOT NULL COMMENT '消息类型',
                title VARCHAR(100) NOT NULL COMMENT '标题',
                text_content TEXT COMMENT '正文内容',
                is_read TINYINT DEFAULT 0 COMMENT '是否已读 0未读 1已读',
                related_id VARCHAR(50) DEFAULT '' COMMENT '关联业务ID',
                reply_to_id INT DEFAULT NULL COMMENT '回复的原通知ID',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                read_at DATETIME DEFAULT NULL,
                INDEX idx_qike_id (qike_id),
                INDEX idx_msg_type (msg_type),
                INDEX idx_is_read (is_read),
                INDEX idx_created_at (created_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='用户通知推送表';
        """)

        conn.commit()
    except Exception as e:
        print(f"[启动] 建表异常(可能已存在): {e}")
        conn.rollback()
    finally:
        conn.close()

def ensure_columns_exist():
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SHOW COLUMNS FROM diaries_v2 LIKE 'title'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE diaries_v2 ADD COLUMN title VARCHAR(100) DEFAULT '' COMMENT 'AI生成的标题' AFTER mood")
            conn.commit()
            print("[启动] 已添加 title 字段到 diaries_v2")
        cursor.execute("SHOW COLUMNS FROM diaries_v2 LIKE 'ai_title'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE diaries_v2 ADD COLUMN ai_title VARCHAR(100) DEFAULT '' COMMENT 'AI生成的江湖风格标题' AFTER title")
            conn.commit()
            print("[启动] 已添加 ai_title 字段到 diaries_v2")
        cursor.execute("SHOW COLUMNS FROM life_system_progress LIKE 'distilled_profile'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE life_system_progress ADD COLUMN distilled_profile TEXT COMMENT '用户画像蒸馏历史' AFTER life_guide_draft")
            conn.commit()
            print("[启动] 已添加 distilled_profile 字段到 life_system_progress")
        conn.close()
    except Exception as e:
        print(f"[启动] 检查字段异常: {e}")

def init_database_safe():
    try:
        ensure_tables_exist()
        ensure_columns_exist()
        print("[启动] 数据库初始化完成")
    except Exception as e:
        print(f"[启动] 数据库初始化失败，服务继续启动: {e}")

@app.on_event("startup")
async def startup_init_database():
    threading.Thread(target=init_database_safe, daemon=True).start()

@app.get("/health")
def health_check():
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        cursor.fetchone()
        conn.close()
        db_status = "ok"
    except Exception as e:
        db_status = f"error: {e}"
    return {
        "status": "ok",
        "database": db_status,
        "version": VERSION,
        "build": BUILD_TIME
    }

def get_tenant_token():
    url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
    resp = requests.post(url, json={"app_id": APP_ID, "app_secret": APP_SECRET})
    return resp.json().get("tenant_access_token", "")

def generate_qike_id(conn):
    now = datetime.now()
    month = now.strftime("%m")
    prefix = f"R26{month}"
    cursor = conn.cursor()
    cursor.execute("SELECT qike_id FROM user WHERE qike_id LIKE %s ORDER BY qike_id DESC LIMIT 1", (prefix + "%",))
    last = cursor.fetchone()
    if last:
        num = int(last[0][-4:]) + 1
    else:
        num = 1
    return f"{prefix}{num:04d}"

CATEGORY_DISPLAY = {
    "emotion": "🌊 情绪疏导",
    "info": "💡 信息困境",
    "confusion": "🔍 困惑与思考",
    "sideline": "🌱 副业探索",
    "planning": "🧭 规划与方向"
}

VOLUNTEER_CATEGORY_DISPLAY = {
    "emotion": "🌊 情绪疏导",
    "career": "💼 职业发展",
    "info": "💡 信息困境",
    "side": "🌱 副业探索",
    "plan": "🧭 规划与方向",
    "listen": "👂 倾听陪伴",
    "startup": "🚀 创业支持",
    "industry": "🏭 行业交流"
}

COCREATE_CATEGORY_DISPLAY = {
    "suggestion": "💡 功能建议",
    "feature": "🎯 新功能期望",
    "cooperate": "🤝 合作意向",
    "join": "🙋 加入我们"
}

REPORT_CATEGORY_DISPLAY = {
    "staff": "👤 人员问题",
    "member": "💳 会员问题",
    "activity": "🎉 活动问题",
    "other": "📋 其他问题",
    "content": "📝 内容违规",
    "ad": "📢 广告骚扰"
}

EXCHANGE_PRODUCTS = [
    {"id": 1, "name": "柒客周边贴纸", "points_required": 50, "stock": 100, "image": "sticker.jpg"},
    {"id": 2, "name": "钛青春徽章", "points_required": 100, "stock": 50, "image": "badge.jpg"},
    {"id": 3, "name": "七钛基金纪念品", "points_required": 200, "stock": 30, "image": "gift.jpg"},
    {"id": 4, "name": "VIP月卡", "points_required": 300, "stock": 20, "image": "vip.jpg"},
    {"id": 5, "name": "柒客定制T恤", "points_required": 500, "stock": 10, "image": "tshirt.jpg"},
]

def send_feishu_notification(qike_id, category, content):
    if not FEISHU_WEBHOOK:
        return False
    category_tag = CATEGORY_DISPLAY.get(category, "📋 其他")
    msg = {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {"tag": "plain_text", "content": f"📮 服务器通知：港湾求助 - {category_tag}"},
                "template": "blue"
            },
            "elements": [
                {"tag": "div", "text": {"tag": "lark_md", "content": f"**用户ID**: {qike_id}\n**分类**: {category_tag}\n\n{content}"}},
                {"tag": "hr"},
                {"tag": "note", "elements": [{"tag": "plain_text", "content": "请在飞书内回复，系统自动同步到小程序"}]}
            ]
        }
    }
    try:
        resp = requests.post(FEISHU_WEBHOOK, json=msg, timeout=10)
        print(f"[飞书] 港湾通知: {resp.status_code} {resp.text}")
        return resp.status_code == 200
    except Exception as e:
        print(f"[飞书] 通知异常: {e}")
        return False

def send_feishu_notification_generic(title, qike_id, content):
    if not FEISHU_WEBHOOK:
        return False
    msg = {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {"tag": "plain_text", "content": f"服务器通知：{title}"},
                "template": "blue"
            },
            "elements": [
                {"tag": "div", "text": {"tag": "lark_md", "content": f"**用户ID**: {qike_id}\n\n{content}"}},
                {"tag": "hr"},
                {"tag": "note", "elements": [{"tag": "plain_text", "content": "请在飞书内回复，系统自动同步到小程序"}]}
            ]
        }
    }
    try:
        resp = requests.post(FEISHU_WEBHOOK, json=msg, timeout=10)
        print(f"[飞书] {title}: {resp.status_code} {resp.text}")
        return resp.status_code == 200
    except Exception as e:
        print(f"[飞书] 通知异常: {e}")
        return False

# ====================== 注册 ======================
class RegisterForm(BaseModel):
    study_status: str
    nickname: str
    city: str
    enroll_year: str
    cannot_accept: str
    animal: str
    competition_view: str
    know_like: str
    know_skill: str
    inner_feel: str
    different_mood: str
    political: str
    proud_quality: str
    email: str
    password: str = ""

@app.post("/register")
def register(form: RegisterForm):
    with get_db_connection() as conn:
        cursor = conn.cursor()

        required_fields = [
            form.email, form.study_status, form.city, form.enroll_year,
            form.animal, form.cannot_accept, form.know_like, form.know_skill,
            form.inner_feel, form.competition_view, form.different_mood
        ]
        all_ok = all(x.strip() != "" for x in required_fields)

        status = "approved" if all_ok else "pending"
        qike_id = generate_qike_id(conn) if all_ok else ""
        create_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        last_active_time = create_time

        try:
            cursor.execute("""
            INSERT INTO user (
                nickname, email, password, study_status, city, enroll_year,
                animal, cannot_accept, know_like, know_skill,
                inner_feel, competition_view, different_mood,
                political, proud_quality, qike_id, status, create_time, last_active_time
            ) VALUES (%s,%s,%s,%s,%s,%s, %s,%s,%s,%s, %s,%s,%s, %s,%s,%s,%s,%s,%s)
            """, (
                form.nickname, form.email, form.password or None,
                form.study_status, form.city or None, form.enroll_year or None,
                form.animal or None, form.cannot_accept or None, form.know_like or None, form.know_skill or None,
                form.inner_feel or None, form.competition_view or None, form.different_mood or None,
                form.political or None, form.proud_quality or None, qike_id, status, create_time, last_active_time
            ))
            conn.commit()
        except Exception as e:
            import traceback
            print(f"[注册] SQL错误: {e}")
            print(traceback.format_exc())
            err_str = str(e)
            if "Duplicate entry" in err_str:
                if "phone" in err_str:
                    return {"code": -1, "msg": "该手机号已注册，请使用其他手机号"}
                elif "email" in err_str:
                    return {"code": -1, "msg": "该邮箱已注册，请使用其他邮箱"}
                else:
                    return {"code": -1, "msg": "信息已存在，请检查后重试"}
            return {"code": -1, "msg": f"数据库错误: {str(e)}"}

    try:
        token = get_tenant_token()
        headers = {"Authorization": f"Bearer {token}"}
        fields = {
            "昵称": form.nickname or "",
            "邮箱": form.email or "",
            "学习状态": form.study_status or "",
            "常出没城市": form.city or "",
            "大学入学年份": form.enroll_year or "",
            "动物缩影": form.animal or "",
            "受伤动物最不能接受行为": form.cannot_accept or "",
            "是否了解喜爱": form.know_like or "",
            "是否了解擅长": form.know_skill or "",
            "跟风内卷体会": form.inner_feel or "",
            "竞争与共赢看法": form.competition_view or "",
            "遇到不同心态": form.different_mood or "",
            "政治面貌": form.political or "",
            "最骄傲品质": form.proud_quality or "",
            "花名": "钛青春",
            "头像": "",
            "电话": "",
            "柒客 ID": qike_id or "",
            "审核状态": "已通过" if all_ok else "待审核",
            "性别": "",
            "微信唯一ID": "",
            "创建时间": create_time or "",
            "更新时间": create_time or "",
            "手机号": ""
        }
        url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{APP_TOKEN}/tables/{TABLE_ID}/records"
        resp = requests.post(url, headers=headers, json={"fields": fields})
        print(f"[飞书] 注册同步: {resp.status_code} {resp.text}")
    except Exception as e:
        print(f"[飞书] 注册同步异常: {e}")

    return {"code": 0, "msg": "注册成功", "qike_id": qike_id, "status": status}

# ====================== 登录 ======================
class LoginForm(BaseModel):
    account: str
    password: str

@app.post("/login")
def login(form: LoginForm):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        now = datetime.now()
        expire_time = now - timedelta(days=LOGIN_EXPIRE_DAYS)
        expire_str = expire_time.strftime("%Y-%m-%d %H:%M:%S")

        pwd_hash = hash_password(form.password)

        cursor.execute(
            "SELECT qike_id, status, last_active_time, nickname FROM user WHERE (phone=%s OR email=%s) AND (password=%s OR password=%s)",
            (form.account, form.account, pwd_hash, form.password)
        )
        user = cursor.fetchone()

        if not user:
            cursor.execute(
                "SELECT qike_id, status, last_active_time, nickname, password FROM user WHERE (phone=%s OR email=%s)",
                (form.account, form.account)
            )
            row = cursor.fetchone()
            if row and (row[4] is None or row[4] == ""):
                user = row[:4]

        if not user:
            return {"code": -1, "msg": "账号或密码错误"}

        qike_id, status, last_active, nickname = user[:4]
        now_str = now.strftime("%Y-%m-%d %H:%M:%S")

        is_expired = last_active is None or (isinstance(last_active, str) and last_active < expire_str)

        cursor.execute("UPDATE user SET last_active_time = %s WHERE qike_id = %s", (now_str, qike_id))

        try:
            cursor.execute("INSERT INTO login_log (qike_id, nickname, login_time, ip) VALUES (%s, %s, %s, %s)", (qike_id, nickname, now_str, ""))
            conn.commit()
        except Exception:
            conn.commit()

        _award_points(conn, cursor, qike_id, "daily_login", description="每日登录奖励")

        return {
            "code": 0,
            "msg": "登录成功" + ("（已超过10天未登录，状态已恢复）" if is_expired else ""),
        "qike_id": qike_id,
        "is_expired": is_expired
    }

# ====================== 刷新登录 ======================
class RefreshLoginForm(BaseModel):
    qike_id: str = ""

@app.post("/refresh_login")
def refresh_login(form: RefreshLoginForm):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("UPDATE user SET last_active_time = %s WHERE qike_id = %s", (now_str, form.qike_id))
        conn.commit()
        return {"code": 0, "msg": "登录状态已刷新"}

# ====================== 忘记密码 - 发送验证码 ======================
class SendCodeForm(BaseModel):
    email: str

@app.post("/send_reset_code")
def send_reset_code(form: SendCodeForm):
    if not form.email or "@" not in form.email:
        return {"code": -1, "msg": "邮箱格式不正确"}

    with get_db_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("SELECT qike_id, nickname FROM user WHERE email = %s", (form.email,))
        user = cursor.fetchone()
        if not user:
            return {"code": -1, "msg": "该邮箱未注册"}

        now = datetime.now()
        cursor.execute(
            "SELECT created_at FROM email_verify_codes WHERE email = %s AND purpose = 'reset_password' ORDER BY created_at DESC LIMIT 1",
            (form.email,)
        )
        last_code = cursor.fetchone()
        if last_code and last_code[0]:
            elapsed = (now - last_code[0]).total_seconds()
            if elapsed < CODE_RESEND_SECONDS:
                wait = int(CODE_RESEND_SECONDS - elapsed)
                return {"code": -1, "msg": f"请{wait}秒后再试", "wait_seconds": wait}

        code = f"{random.randint(100000, 999999)}"
        expired_at = (now + timedelta(minutes=CODE_EXPIRE_MINUTES)).strftime("%Y-%m-%d %H:%M:%S")
        now_str = now.strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute(
            "INSERT INTO email_verify_codes (email, code, purpose, created_at, expired_at) VALUES (%s, %s, 'reset_password', %s, %s)",
            (form.email, code, now_str, expired_at)
        )
        conn.commit()

    nickname = user[1] or "用户"
    html_body = f"""
    <div style="max-width:480px;margin:0 auto;font-family:sans-serif;padding:20px;">
        <div style="background:linear-gradient(135deg,#667eea 0%,#764ba2 100%);border-radius:12px 12px 0 0;padding:24px;text-align:center;">
            <h2 style="color:white;margin:0;">七钛空间</h2>
        </div>
        <div style="background:#fff;border:1px solid #eee;border-top:none;border-radius:0 0 12px 12px;padding:24px;">
            <p style="color:#333;font-size:15px;">你好，<strong>{nickname}</strong></p>
            <p style="color:#555;font-size:14px;">你正在重置密码，验证码为：</p>
            <div style="background:#f5f5f5;border-radius:8px;padding:16px;text-align:center;margin:16px 0;">
                <span style="font-size:32px;font-weight:700;color:#667eea;letter-spacing:6px;">{code}</span>
            </div>
            <p style="color:#999;font-size:12px;">验证码 {CODE_EXPIRE_MINUTES} 分钟内有效，请勿泄露给他人。</p>
            <p style="color:#999;font-size:12px;">如非本人操作，请忽略此邮件。</p>
        </div>
    </div>
    """

    success = send_email(form.email, "七钛空间 - 密码重置验证码", html_body)
    if not success:
        return {"code": -1, "msg": "邮件发送失败，请稍后重试"}

    return {"code": 0, "msg": "验证码已发送", "expire_minutes": CODE_EXPIRE_MINUTES}

# ====================== 忘记密码 - 验证码重置密码 ======================
class ResetPasswordForm(BaseModel):
    email: str
    code: str
    new_password: str

@app.post("/reset_password")
def reset_password(form: ResetPasswordForm):
    if not form.email or not form.code or not form.new_password:
        return {"code": -1, "msg": "参数不完整"}

    if len(form.new_password) < 6:
        return {"code": -1, "msg": "密码长度不能少于6位"}

    with get_db_connection() as conn:
        cursor = conn.cursor()

        now = datetime.now()
        now_str = now.strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute(
            "SELECT id, expired_at, is_used FROM email_verify_codes WHERE email = %s AND code = %s AND purpose = 'reset_password' ORDER BY created_at DESC LIMIT 1",
            (form.email, form.code)
        )
        record = cursor.fetchone()

        if not record:
            return {"code": -1, "msg": "验证码错误"}

        code_id, expired_at, is_used = record

        if is_used:
            return {"code": -1, "msg": "验证码已使用"}

        if now > expired_at:
            return {"code": -1, "msg": "验证码已过期，请重新获取"}

        cursor.execute("UPDATE email_verify_codes SET is_used = 1 WHERE id = %s", (code_id,))

        new_pwd_hash = hash_password(form.new_password)
        cursor.execute("UPDATE user SET password = %s, update_time = %s WHERE email = %s", (new_pwd_hash, now_str, form.email))
        conn.commit()

        return {"code": 0, "msg": "密码重置成功"}

# ====================== 修改密码（已登录用户） ======================
class ChangePasswordForm(BaseModel):
    qike_id: str
    old_password: str
    new_password: str

@app.post("/change_password")
def change_password(form: ChangePasswordForm):
    if not form.qike_id or not form.old_password or not form.new_password:
        return {"code": -1, "msg": "参数不完整"}

    if len(form.new_password) < 6:
        return {"code": -1, "msg": "新密码长度不能少于6位"}

    with get_db_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("SELECT password FROM user WHERE qike_id = %s", (form.qike_id,))
        user = cursor.fetchone()
        if not user:
            return {"code": -1, "msg": "用户不存在"}

        stored_pwd = user[0]
        old_hash = hash_password(form.old_password)

        if stored_pwd != old_hash and stored_pwd != form.old_password:
            return {"code": -1, "msg": "原密码错误"}

        new_pwd_hash = hash_password(form.new_password)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("UPDATE user SET password = %s, update_time = %s WHERE qike_id = %s", (new_pwd_hash, now_str, form.qike_id))
        conn.commit()

        return {"code": 0, "msg": "密码修改成功"}

# ====================== 更新用户信息 ======================
class UpdateUserForm(BaseModel):
    qike_id: str
    nickname: str = ""
    city: str = ""
    phone: str = ""
    flower_name: str = ""
    animal: str = ""
    avatar: str = ""
    know_like: str = ""
    know_skill: str = ""

@app.post("/update_user_info")
def update_user_info(form: UpdateUserForm):
    with get_db_connection() as conn:
        cursor = conn.cursor()

        updates = []
        params = []
        if form.nickname:
            updates.append("nickname = %s")
            params.append(form.nickname)
        if form.city:
            updates.append("city = %s")
            params.append(form.city)
        if form.phone:
            updates.append("phone = %s")
            params.append(form.phone)
        if form.flower_name:
            updates.append("flower_name = %s")
            params.append(form.flower_name)
        if form.animal:
            updates.append("animal = %s")
            params.append(form.animal)
        if form.avatar:
            updates.append("avatar = %s")
            params.append(form.avatar)
        if form.know_like:
            updates.append("know_like = %s")
            params.append(form.know_like)
        if form.know_skill:
            updates.append("know_skill = %s")
            params.append(form.know_skill)

        if updates:
            params.append(form.qike_id)
            sql = f"UPDATE user SET {', '.join(updates)} WHERE qike_id = %s"
            cursor.execute(sql, params)
            conn.commit()

        return {"code": 0, "msg": "更新成功"}

# ====================== 获取用户信息 ======================
@app.get("/user_info")
def user_info(qike_id: str = ""):
    if not qike_id:
        return {"code": -1, "msg": "缺少qike_id参数"}

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT nickname, qike_id, create_time, avatar, flower_name, animal, know_like, know_skill FROM user WHERE qike_id = %s", (qike_id,))
        row = cursor.fetchone()

        if not row:
            return {"code": -1, "msg": "用户不存在"}

        return {
            "code": 0,
            "data": {
                "nickname": row[0],
                "qike_id": row[1],
                "create_time": str(row[2]) if row[2] else "",
                "avatar": row[3],
                "flower_name": row[4],
                "animal": row[5],
                "know_like": row[6] or "",
                "know_skill": row[7] or ""
            }
        }

# ====================== 缴费状态 ======================
@app.get("/payment_status")
def payment_status(qike_id: str = ""):
    if not qike_id:
        return {"code": -1, "msg": "缺少qike_id参数"}

    with get_db_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("SELECT member_expire_time, last_active_time FROM user WHERE qike_id = %s", (qike_id,))
        user_row = cursor.fetchone()

        now = datetime.now()
        current_month = now.strftime("%Y年%m月")

        cursor.execute("""
            SELECT payment_type, amount, status, created_at, order_id
            FROM payment_orders
            WHERE qike_id = %s
            ORDER BY created_at DESC
            LIMIT 20
        """, (qike_id,))
        payment_rows = cursor.fetchall()

        try:
            cursor.execute("""
                SELECT content, created_at
                FROM diaries
                WHERE qike_id = %s AND created_at >= %s
                ORDER BY created_at DESC
                LIMIT 1
            """, (qike_id, now.strftime("%Y-%m-01")))
            diary_row = cursor.fetchone()
        except pymysql.MySQLError as e:
            print(f"查询日记失败: {str(e)}")
            diary_row = None

    if not user_row:
        return {"code": -1, "msg": "用户不存在"}

    expire_time = user_row[0]
    is_active = False
    expire_date = "2026年4月30日"

    if expire_time:
        expire_date = expire_time.strftime("%Y年%m月%d日") if isinstance(expire_time, datetime) else str(expire_time)
        if isinstance(expire_time, datetime) and expire_time > now:
            is_active = True

    current_month_paid = False
    year_paid = False
    current_month_diary = diary_row is not None

    records = []
    for row in payment_rows:
        payment_type, amount, status, created_at, order_id = row
        if status != 'paid':
            continue
        month_str = created_at.strftime("%Y年%m月") if isinstance(created_at, datetime) else str(created_at)[:7]
        type_text = "月费" if payment_type == "monthly" else ("年费" if payment_type == "yearly" else "捐赠")
        records.append({
            "month": month_str,
            "type_text": f"缴纳方式：{type_text}",
            "status": status,
            "status_text": "已缴",
            "order_id": order_id
        })
        if month_str == current_month and payment_type == "monthly":
            current_month_paid = True
        if payment_type == "yearly":
            year_paid = True

    can_use_diary = not current_month_diary and not current_month_paid

    return {
        "code": 0,
        "data": {
            "expire_date": expire_date,
            "is_active": is_active,
            "current_month_paid": current_month_paid,
            "year_paid": year_paid,
            "current_month_diary": current_month_diary,
            "can_use_diary": can_use_diary,
            "records": records
        }
    }

# ====================== 缴费订单 ======================
class PaymentOrderForm(BaseModel):
    qike_id: str = ""
    payment_type: str = ""
    amount: str = ""

@app.post("/create_payment_order")
def create_payment_order(form: PaymentOrderForm):
    if not form.qike_id or not form.payment_type:
        return {"code": -1, "msg": "参数不完整"}

    with get_conn_cursor() as (conn, cursor):

        order_id = f"PAY{int(time.time())}{random.randint(1000, 9999)}"
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute("""
            INSERT INTO payment_orders (order_id, qike_id, payment_type, amount, status, created_at)
            VALUES (%s, %s, %s, %s, 'pending', %s)
        """, (order_id, form.qike_id, form.payment_type, form.amount, now_str))
        conn.commit()

        return {"code": 0, "data": {"order_id": order_id}}

class ConfirmPaymentForm(BaseModel):
    order_id: str = ""

@app.post("/confirm_payment")
def confirm_payment(form: ConfirmPaymentForm):
    if not form.order_id:
        return {"code": -1, "msg": "缺少order_id"}

    with get_conn_cursor() as (conn, cursor):

        cursor.execute("SELECT payment_type FROM payment_orders WHERE order_id = %s", (form.order_id,))
        row = cursor.fetchone()

        if not row:
            return {"code": -1, "msg": "订单不存在"}

        payment_type = row[0]

        cursor.execute("UPDATE payment_orders SET status = 'paid' WHERE order_id = %s", (form.order_id,))

        if payment_type == "monthly":
            expire_time = datetime.now() + timedelta(days=30)
            cursor.execute("UPDATE user SET member_expire_time = %s WHERE qike_id = (SELECT qike_id FROM payment_orders WHERE order_id = %s)", (expire_time, form.order_id))
        elif payment_type == "yearly":
            expire_time = datetime.now() + timedelta(days=365)
            cursor.execute("UPDATE user SET member_expire_time = %s WHERE qike_id = (SELECT qike_id FROM payment_orders WHERE order_id = %s)", (expire_time, form.order_id))

        conn.commit()

        return {"code": 0, "msg": "支付确认成功"}

class ManualPaymentForm(BaseModel):
    qike_id: str = ""
    payment_type: str = ""
    amount: str = ""
    remark: str = ""
    view_duration: int = 0

@app.post("/confirm_payment_manual")
def confirm_payment_manual(form: ManualPaymentForm):
    if not form.qike_id or not form.payment_type:
        return {"code": -1, "msg": "参数不完整"}

    with get_conn_cursor() as (conn, cursor):

        confirm_id = f"PC{datetime.now().strftime('%Y%m%d%H%M%S')}{random.randint(1000, 9999)}"

        cursor.execute("""
            INSERT INTO payment_confirmations (confirm_id, qike_id, payment_type, amount, remark, view_duration, status)
            VALUES (%s, %s, %s, %s, %s, %s, 'pending')
        """, (confirm_id, form.qike_id, form.payment_type, form.amount, form.remark, form.view_duration))

        # 同步更新会员到期时间（与自动支付逻辑一致）
        if form.payment_type == "monthly":
            expire_time = datetime.now() + timedelta(days=30)
            cursor.execute("UPDATE user SET member_expire_time = %s WHERE qike_id = %s", (expire_time, form.qike_id))
        elif form.payment_type == "yearly":
            expire_time = datetime.now() + timedelta(days=365)
            cursor.execute("UPDATE user SET member_expire_time = %s WHERE qike_id = %s", (expire_time, form.qike_id))

        conn.commit()

        # 飞书通知
        try:
            token = get_tenant_token()
            if token:
                webhook_url = "https://open.feishu.cn/open-apis/bot/v2/hook/f948f741-cfaa-49bb-bc0f-0707e8c35a05"
                title = f"服务器通知：💰 用户手动确认支付 - {form.remark}"
                content = f"柒客ID: {form.qike_id}\n类型: {form.remark}\n金额: ¥{form.amount}\n查看时长: {form.view_duration}ms\n请后台核实收款"
                requests.post(webhook_url, json={
                    "msg_type": "text",
                    "content": {"text": f"{title}\n\n{content}"}
                }, headers={"Authorization": f"Bearer {token}"})
        except Exception as e:
            print(f"飞书通知失败: {e}")

        return {"code": 0, "msg": "已记录，等待审核"}

# ====================== 日记 ======================
class DiaryForm(BaseModel):
    qike_id: str = ""
    content: str = ""

@app.post("/submit_diary")
def submit_diary(form: DiaryForm):
    try:
        if not form.qike_id or not form.content:
            return {"code": -1, "msg": "参数不完整"}

        now = datetime.now()
        current_month_start = now.strftime("%Y-%m-01")

        with get_conn_cursor() as (conn, cursor):

            # 检查本月是否已提交日记
            cursor.execute("SELECT id FROM diaries WHERE qike_id = %s AND created_at >= %s", (form.qike_id, current_month_start))
            if cursor.fetchone():
                return {"code": -1, "msg": "本月已提交过日记"}

            # 生成唯一日记ID
            diary_id = f"DIARY{int(time.time())}{random.randint(1000, 9999)}"
            now_str = now.strftime("%Y-%m-%d %H:%M:%S")

            # 插入日记
            cursor.execute("""
                INSERT INTO diaries (diary_id, qike_id, content, created_at)
                VALUES (%s, %s, %s, %s)
            """, (diary_id, form.qike_id, form.content, now_str))

            # 更新会员有效期
            expire_time = datetime.now() + timedelta(days=30)
            cursor.execute("UPDATE user SET member_expire_time = %s WHERE qike_id = %s", (expire_time, form.qike_id))

            conn.commit()

            return {"code": 0, "msg": "日记提交成功"}
    except Exception as e:
        print(f"日记提交失败: {str(e)}")
        return {"code": -1, "msg": f"提交失败: {str(e)}"}

# ====================== 捐赠 ======================
class DonationForm(BaseModel):
    qike_id: str = ""
    amount: str = ""

@app.post("/create_donation_order")
def create_donation_order(form: DonationForm):
    if not form.qike_id or not form.amount:
        return {"code": -1, "msg": "参数不完整"}

    with get_conn_cursor() as (conn, cursor):

        order_id = f"DON{int(time.time())}{random.randint(1000, 9999)}"
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute("""
            INSERT INTO donations (order_id, qike_id, amount, status, created_at)
            VALUES (%s, %s, %s, 'pending', %s)
        """, (order_id, form.qike_id, form.amount, now_str))
        conn.commit()

        return {"code": 0, "data": {"order_id": order_id}}

@app.post("/confirm_donation")
def confirm_donation(form: ConfirmPaymentForm):
    if not form.order_id:
        return {"code": -1, "msg": "缺少order_id"}

    with get_conn_cursor() as (conn, cursor):
        cursor.execute("UPDATE donations SET status = 'paid' WHERE order_id = %s", (form.order_id,))
        conn.commit()

        return {"code": 0, "msg": "捐赠确认成功"}

# ====================== 积分系统 ======================
class PointsForm(BaseModel):
    qike_id: str
    change_type: str
    points: float = 0.0
    description: str = ""

@app.post("/change_points")
def change_points(form: PointsForm):
    if not form.qike_id or not form.change_type:
        return {"code": -1, "msg": "参数不完整"}

    with get_conn_cursor() as (conn, cursor):

        result = _award_points(conn, cursor, form.qike_id, form.change_type,
                               override_points=form.points,
                               description=form.description or "")

        conn.commit()

        if not result.get("success"):
            return {"code": -1, "msg": result.get("msg", "积分变动失败")}

        return {"code": 0, "msg": "积分变动成功", "points": result.get("balance", 0)}

@app.post("/get_point_records")
def get_point_records(form: PointsForm):
    with get_conn_cursor() as (conn, cursor):

        try:
            if form.change_type and form.change_type.strip():
                cursor.execute("""
                    SELECT change_type, points, balance, description, created_at
                    FROM point_records
                    WHERE qike_id = %s AND change_type = %s
                    ORDER BY created_at DESC
                    LIMIT 50
                """, (form.qike_id, form.change_type))
            else:
                cursor.execute("""
                    SELECT change_type, points, balance, description, created_at
                    FROM point_records
                    WHERE qike_id = %s
                    ORDER BY created_at DESC
                    LIMIT 50
                """, (form.qike_id,))
            rows = cursor.fetchall()
        except Exception:
            rows = []


        records = []
        for row in rows:
            records.append({
                "change_type": row[0],
                "points": float(row[1]) if row[1] else 0.0,
                "balance": float(row[2]) if row[2] else 0.0,
                "description": row[3],
                "created_at": row[4].strftime("%Y-%m-%d %H:%M:%S") if isinstance(row[4], datetime) else str(row[4])
            })

        return {"code": 0, "records": records}

# ====================== 党员认证 ======================
class PartyMemberForm(BaseModel):
    qike_id: str
    image_url: str = ""

@app.post("/party_member_certify")
def party_member_certify(form: PartyMemberForm):
    with get_conn_cursor() as (conn, cursor):

        cursor.execute("SELECT is_party_member, party_certified_at FROM user WHERE qike_id = %s", (form.qike_id,))
        row = cursor.fetchone()

        if not row:
            return {"code": -1, "msg": "用户不存在"}

        is_party, certified_at = row
        if is_party == 1:
            return {"code": -1, "msg": "您已完成党员认证，无需重复认证"}

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute("""
            UPDATE user SET is_party_member = 1, party_certified_at = %s, party_certificate_image = %s
            WHERE qike_id = %s
        """, (now_str, form.image_url, form.qike_id))

        conn.commit()

        _award_points(conn, cursor, form.qike_id, "party_certification", description="党员认证奖励")

        return {"code": 0, "msg": "党员认证成功"}

@app.post("/get_party_status")
def get_party_status(form: PointsForm):
    with get_conn_cursor() as (conn, cursor):
        cursor.execute("SELECT is_party_member, party_certified_at FROM user WHERE qike_id = %s", (form.qike_id,))
        row = cursor.fetchone()

        if not row:
            return {"code": -1, "msg": "用户不存在"}

        return {
            "code": 0,
            "is_certified": row[0] == 1,
            "certified_at": row[1].strftime("%Y.%m.%d") if row[1] and isinstance(row[1], datetime) else ""
        }

# ====================== 积分商城 ======================
class ExchangeForm(BaseModel):
    qike_id: str
    product_id: int

@app.get("/get_exchange_products")
def get_exchange_products():
    return {"code": 0, "products": EXCHANGE_PRODUCTS}

@app.post("/exchange_product")
def exchange_product(form: ExchangeForm):
    with get_conn_cursor() as (conn, cursor):

        product = next((p for p in EXCHANGE_PRODUCTS if p["id"] == form.product_id), None)
        if not product:
            return {"code": -1, "msg": "商品不存在"}

        cursor.execute("SELECT points FROM user WHERE qike_id = %s", (form.qike_id,))
        row = cursor.fetchone()
        if not row:
            return {"code": -1, "msg": "用户不存在"}

        current_points = row[0] or 0
        if current_points < product["points_required"]:
            return {"code": -1, "msg": f"积分不足，还需{product['points_required'] - current_points}积分"}

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        pt_result = _award_points(conn, cursor, form.qike_id, "exchange",
                                  override_points=-product["points_required"],
                                  description=f"兑换：{product['name']}")
        new_points = pt_result.get("balance", current_points - product["points_required"])

        order_id = f"EX{int(time.time())}{random.randint(1000, 9999)}"
        try:
            cursor.execute("""
                INSERT INTO exchange_orders (order_id, qike_id, product_id, product_name, points_cost, status, created_at)
                VALUES (%s, %s, %s, %s, %s, 'pending', %s)
            """, (order_id, form.qike_id, form.product_id, product["name"], product["points_required"], now_str))
        except Exception as e:
            print(f"[兑换] 订单写入失败(表可能不存在): {e}")

        conn.commit()

        return {"code": 0, "msg": f"兑换成功，消耗{product['points_required']}积分", "order_id": order_id, "points": new_points}

@app.post("/get_exchange_orders")
def get_exchange_orders(form: PointsForm):
    with get_conn_cursor() as (conn, cursor):

        try:
            cursor.execute("""
                SELECT order_id, product_name, points_cost, status, created_at
                FROM exchange_orders
                WHERE qike_id = %s
                ORDER BY created_at DESC
                LIMIT 20
            """, (form.qike_id,))
            rows = cursor.fetchall()
        except Exception:
            rows = []


        orders = []
        for row in rows:
            orders.append({
                "order_id": row[0],
                "product_name": row[1],
                "points_cost": row[2],
                "status": row[3],
                "created_at": row[4].strftime("%Y.%m.%d") if isinstance(row[4], datetime) else str(row[4])
            })

        return {"code": 0, "orders": orders}

# ====================== 举报投诉 ======================
class ReportForm(BaseModel):
    qike_id: str
    category: str = ""
    content: str = ""
    report_type: str = ""
    description: str = ""
    evidence_url: str = ""

@app.post("/submit_report")
def submit_report(form: ReportForm):
    report_type = form.category or form.report_type or "other"
    description = form.content or form.description or ""

    if not form.qike_id or not description:
        return {"code": -1, "msg": "参数不完整"}

    with get_conn_cursor() as (conn, cursor):

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        report_id = f"RPT{int(time.time())}{random.randint(1000, 9999)}"

        try:
            cursor.execute("""
                INSERT INTO reports (report_id, qike_id, report_type, description, evidence_url, status, created_at)
                VALUES (%s, %s, %s, %s, %s, 'pending', %s)
            """, (report_id, form.qike_id, report_type, description, form.evidence_url, now_str))
        except Exception as e:
            print(f"[举报] 写入失败(表可能不存在): {e}")
            return {"code": -1, "msg": f"提交失败: {str(e)}"}

        conn.commit()

        category_tag = REPORT_CATEGORY_DISPLAY.get(report_type, "📋 其他")
        threading.Thread(target=lambda: send_feishu_notification_generic("🚨 举报投诉", form.qike_id, f"**分类**: {category_tag}\n\n{description}"), daemon=True).start()

        return {"code": 0, "msg": "举报已提交", "report_id": report_id}

# ====================== 消息系统（使用 message 表） ======================
class HarborMessageForm(BaseModel):
    qike_id: str
    category: str
    content: str
    send_method: str = "in_app"

@app.post("/send_harbor_message")
def send_harbor_message(form: HarborMessageForm):
    if not form.qike_id or not form.category or not form.content:
        return {"code": -1, "msg": "参数不完整"}

    with get_conn_cursor() as (conn, cursor):
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        category_tag = CATEGORY_DISPLAY.get(form.category, "其他")

        cursor.execute("""
            INSERT INTO message (from_qikeid, to_qikeid, content, send_time, is_read)
            VALUES (%s, 'system', %s, %s, 1)
        """, (form.qike_id, f"[{category_tag}] {form.content}", now_str))

        conn.commit()

        _award_points(conn, cursor, form.qike_id, "harbor_help", description="港湾求助奖励")

        threading.Thread(target=lambda: send_feishu_notification(form.qike_id, form.category, form.content), daemon=True).start()

        return {"code": 0, "msg": "发送成功，我们将在1-2个工作日内回复"}

class ReplyMessageForm(BaseModel):
    admin_token: str
    qike_id: str
    original_message_id: str = ""
    content: str

@app.post("/send_reply_message")
def send_reply_message(form: ReplyMessageForm):
    if form.admin_token != ADMIN_TOKEN:
        return {"code": -1, "msg": "无权操作"}
    if not form.qike_id or not form.content:
        return {"code": -1, "msg": "参数不完整"}

    with get_conn_cursor() as (conn, cursor):
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute("""
            INSERT INTO message (from_qikeid, to_qikeid, content, send_time, is_read)
            VALUES ('system', %s, %s, %s, 0)
        """, (form.qike_id, form.content, now_str))

        conn.commit()

        return {"code": 0, "msg": "回复已发送"}

class GetMessagesForm(BaseModel):
    qike_id: str

@app.post("/get_messages")
def get_messages(form: GetMessagesForm):
    if not form.qike_id:
        return {"code": -1, "msg": "缺少qike_id"}

    with get_conn_cursor() as (conn, cursor):

        cursor.execute("""
            SELECT id, from_qikeid, to_qikeid, content, send_time, is_read
            FROM message
            WHERE from_qikeid = %s OR to_qikeid = %s
            ORDER BY send_time DESC
            LIMIT 50
        """, (form.qike_id, form.qike_id))
        rows = cursor.fetchall()

        messages = []
        for row in rows:
            msg_id, from_id, to_id, content, send_time, is_read = row
            if from_id == "system":
                msg_type = "reply"
                type_icon = "💬"
            elif to_id == "system":
                msg_type = "harbor"
                type_icon = "📮"
            else:
                msg_type = "system"
                type_icon = "🔔"
            messages.append({
                "message_id": str(msg_id),
                "message_type": msg_type,
                "type_icon": type_icon,
                "category": "",
                "subject": "",
                "content": content or "",
                "is_read": bool(is_read),
                "created_at": send_time.strftime("%Y-%m-%d %H:%M:%S") if isinstance(send_time, datetime) else str(send_time)
            })

        return {"code": 0, "messages": messages}

def get_unread_count(form: GetMessagesForm):
    if not form.qike_id:
        return {"code": -1, "msg": "缺少qike_id"}

    with get_conn_cursor() as (conn, cursor):
        cursor.execute("SELECT COUNT(*) FROM message WHERE to_qikeid = %s AND is_read = 0", (form.qike_id,))
        row = cursor.fetchone()

        return {"code": 0, "unread_count": row[0] if row else 0}

class ReadMessageForm(BaseModel):
    qike_id: str
    message_id: str = ""

@app.post("/mark_read")
def mark_read(form: ReadMessageForm):
    if not form.qike_id:
        return {"code": -1, "msg": "缺少qike_id"}

    with get_conn_cursor() as (conn, cursor):

        if form.message_id:
            cursor.execute("UPDATE message SET is_read = 1 WHERE id = %s AND to_qikeid = %s", (form.message_id, form.qike_id))
        else:
            cursor.execute("UPDATE message SET is_read = 1 WHERE to_qikeid = %s AND is_read = 0", (form.qike_id,))

        conn.commit()

        return {"code": 0, "msg": "已标记为已读"}

# ====================== 志愿者申请 ======================
class VolunteerApplicationForm(BaseModel):
    qike_id: str
    category: str
    content: str

@app.post("/submit_volunteer_application")
def submit_volunteer_application(form: VolunteerApplicationForm):
    if not form.qike_id or not form.category or not form.content:
        return {"code": -1, "msg": "参数不完整"}

    with get_conn_cursor() as (conn, cursor):

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        application_id = f"VOL{int(time.time())}{random.randint(1000, 9999)}"

        try:
            cursor.execute("""
                INSERT INTO volunteer_applications (application_id, qike_id, category, content, status, created_at)
                VALUES (%s, %s, %s, %s, 'pending', %s)
            """, (application_id, form.qike_id, form.category, form.content, now_str))
            conn.commit()
        except Exception as e:
            print(f"[志愿者] SQL错误: {e}")
            return {"code": -1, "msg": f"提交失败: {str(e)}"}

        _award_points(conn, cursor, form.qike_id, "volunteer_apply", description="申请志愿者奖励")

        category_tag = VOLUNTEER_CATEGORY_DISPLAY.get(form.category, "📋 其他")
        threading.Thread(target=lambda: send_feishu_notification_generic("🙋 志愿者申请", form.qike_id, f"**申请方向**: {category_tag}\n\n{form.content}"), daemon=True).start()

        return {"code": 0, "msg": "申请已提交，我们将在3个工作日内联系你", "application_id": application_id}

# ====================== 共创反馈 ======================
class CoCreateFeedbackForm(BaseModel):
    qike_id: str
    category: str
    content: str

@app.post("/submit_co_create_feedback")
def submit_co_create_feedback(form: CoCreateFeedbackForm):
    if not form.qike_id or not form.category or not form.content:
        return {"code": -1, "msg": "参数不完整"}

    with get_conn_cursor() as (conn, cursor):

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        feedback_id = f"FB{int(time.time())}{random.randint(1000, 9999)}"

        try:
            cursor.execute("""
                INSERT INTO co_create_feedback (feedback_id, qike_id, category, content, status, created_at)
                VALUES (%s, %s, %s, %s, 'pending', %s)
            """, (feedback_id, form.qike_id, form.category, form.content, now_str))
            conn.commit()
        except Exception as e:
            print(f"[共创] SQL错误: {e}")
            return {"code": -1, "msg": f"提交失败: {str(e)}"}

        _award_points(conn, cursor, form.qike_id, "co_create_feedback", description="共创反馈奖励")

        category_tag = COCREATE_CATEGORY_DISPLAY.get(form.category, "📋 其他")
        threading.Thread(target=lambda: send_feishu_notification_generic("💡 共创反馈", form.qike_id, f"**反馈类型**: {category_tag}\n\n{form.content}"), daemon=True).start()

        return {"code": 0, "msg": "反馈已提交，我们将在3个工作日内回复你", "feedback_id": feedback_id}

# ====================== 图片上传 ======================
@app.post("/upload_image")
async def upload_image(request: Request):
    content_type = request.headers.get("content-type", "")

    if "multipart/form-data" in content_type:
        form = await request.form()
        image = form.get("image")
        qike_id = form.get("qike_id", "unknown")

        if not image:
            return {"code": -1, "msg": "未找到图片文件"}

        os.makedirs(UPLOAD_DIR, exist_ok=True)
        ext = os.path.splitext(image.filename)[1] if image.filename else ".jpg"
        filename = f"{qike_id}_{uuid.uuid4().hex[:8]}{ext}"
        filepath = os.path.join(UPLOAD_DIR, filename)

        with open(filepath, "wb") as f:
            content = await image.read()
            f.write(content)

        image_url = f"{PUBLIC_BASE_URL}/uploads/{filename}"
        return {"code": 0, "url": image_url}
    else:
        return {"code": -1, "msg": "请使用multipart/form-data上传"}


# ====================== 后台管理 ======================
@app.get("/admin")
def admin_dashboard(request: Request):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return RedirectResponse(url="/admin/login")
    
    with get_conn_cursor() as (conn, cursor):
    
        cursor.execute("SELECT COUNT(*) FROM user")
        total_users = cursor.fetchone()[0]
    
        thirty_days_ago = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("SELECT COUNT(*) FROM user WHERE last_active_time > %s", (thirty_days_ago,))
        active_users = cursor.fetchone()[0]
    
        cursor.execute("SELECT COUNT(*) FROM payment_orders WHERE status = 'pending'")
        pending_payments = cursor.fetchone()[0]
    
        cursor.execute("SELECT COUNT(*) FROM reports WHERE status = 'pending'")
        pending_reports = cursor.fetchone()[0]
    
        cursor.execute("SELECT qike_id, nickname, email, create_time, status FROM user ORDER BY create_time DESC LIMIT 10")
        recent_users = cursor.fetchall()
        recent_users_list = []
        for user in recent_users:
            recent_users_list.append({
                "qike_id": user[0],
                "nickname": user[1],
                "email": user[2],
                "create_time": user[3],
                "status": user[4]
            })
    
        cursor.execute("SELECT order_id, qike_id, payment_type, amount, status, created_at FROM payment_orders ORDER BY created_at DESC LIMIT 10")
        recent_payments = cursor.fetchall()
        recent_payments_list = []
        for payment in recent_payments:
            recent_payments_list.append({
                "order_id": payment[0],
                "qike_id": payment[1],
                "payment_type": payment[2],
                "amount": payment[3],
                "status": payment[4],
                "created_at": payment[5]
            })

        register_labels = []
        register_values = []
        for i in range(6, -1, -1):
            day = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
            register_labels.append((datetime.now() - timedelta(days=i)).strftime("%m/%d"))
            cursor.execute("SELECT COUNT(*) FROM user WHERE DATE(create_time) = %s", (day,))
            register_values.append(cursor.fetchone()[0])

        cursor.execute("SELECT status, COUNT(*) FROM user GROUP BY status")
        status_rows = cursor.fetchall()
        status_labels = []
        status_values = []
        status_map = {"approved": "已通过", "pending": "待审核", "banned": "已禁用"}
        for row in status_rows:
            status_labels.append(status_map.get(row[0], row[0]))
            status_values.append(row[1])
        if not status_labels:
            status_labels = ["无数据"]
            status_values = [0]

        cursor.execute("SELECT political, COUNT(*) FROM user WHERE political IS NOT NULL AND political != '' GROUP BY political")
        political_rows = cursor.fetchall()
        political_labels = []
        political_values = []
        political_map = {"党员": "党员", "团员": "团员", "群众": "群众"}
        for row in political_rows:
            political_labels.append(political_map.get(row[0], row[0]))
            political_values.append(row[1])
        if not political_labels:
            political_labels = ["无数据"]
            political_values = [0]
    
    
        import json
        stats = {
            "total_users": total_users,
            "active_users": active_users,
            "pending_payments": pending_payments,
            "pending_reports": pending_reports
        }
    
        template = template_env.get_template("dashboard.html")
        html_content = template.render(
            request=request,
            active_page="dashboard",
            stats=stats,
            recent_users=recent_users_list,
            recent_payments=recent_payments_list,
            register_data=json.dumps({"labels": register_labels, "values": register_values}),
            status_data=json.dumps({"labels": status_labels, "values": status_values}),
            political_data=json.dumps({"labels": political_labels, "values": political_values})
        )
        return Response(content=html_content, media_type="text/html")

@app.get("/admin/login")
def admin_login_page(request: Request):
    template = template_env.get_template("login.html")
    html_content = template.render(request=request)
    return Response(content=html_content, media_type="text/html")

@app.post("/admin/login")
def admin_login(request: Request, username: str = Form(...), password: str = Form(...)):
    ip = request.client.host
    if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
        print(f"[安全] 后台登录成功 IP={ip}")
        response = RedirectResponse(url="/admin", status_code=303)
        response.set_cookie(key="admin_logged_in", value="true", httponly=True, samesite="strict", max_age=86400)
        return response
    else:
        print(f"[安全] 后台登录失败 username={username} IP={ip}")
        template = template_env.get_template("login.html")
        html_content = template.render(
            request=request,
            error="用户名或密码错误"
        )
        return Response(content=html_content, media_type="text/html")

@app.get("/admin/logout")
def admin_logout(request: Request):
    response = RedirectResponse(url="/admin/login")
    response.delete_cookie(key="admin_logged_in")
    return response

@app.get("/admin/users")
def admin_users(request: Request, search: str = "", status: str = "", page: int = 1):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return RedirectResponse(url="/admin/login")
    
    with get_conn_cursor() as (conn, cursor):
    
        per_page = 15
        offset = (page - 1) * per_page
    
        query = "SELECT qike_id, nickname, email, phone, city, points, create_time, status FROM user"
        conditions = []
        params = []
    
        if search:
            conditions.append("(qike_id LIKE %s OR nickname LIKE %s OR email LIKE %s)")
            params.extend([f"%{search}%", f"%{search}%", f"%{search}%"])
    
        if status:
            conditions.append("status = %s")
            params.append(status)
    
        where_clause = ""
        if conditions:
            where_clause = " WHERE " + " AND ".join(conditions)
    
        count_query = "SELECT COUNT(*) FROM user" + where_clause
        cursor.execute(count_query, params)
        total = cursor.fetchone()[0]
        total_pages = (total + per_page - 1) // per_page
    
        query += where_clause + " ORDER BY create_time DESC LIMIT %s OFFSET %s"
        params.extend([per_page, offset])
        cursor.execute(query, params)
        users = cursor.fetchall()
    
        users_list = []
        for user in users:
            users_list.append({
                "qike_id": user[0],
                "nickname": user[1],
                "email": user[2],
                "phone": user[3],
                "city": user[4],
                "points": user[5],
                "create_time": user[6],
                "status": user[7]
            })
    
    
        template = template_env.get_template("users.html")
        html_content = template.render(
            request=request,
            active_page="users",
            users=users_list,
            search_query=search,
            status_filter=status,
            page=page,
            total_pages=total_pages,
            total_count=total
        )
        return Response(content=html_content, media_type="text/html")

@app.get("/admin/payments")
def admin_payments(request: Request):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return RedirectResponse(url="/admin/login")
    
    with get_conn_cursor() as (conn, cursor):
    
        cursor.execute("SELECT order_id, qike_id, payment_type, amount, status, created_at FROM payment_orders ORDER BY created_at DESC")
        payments = cursor.fetchall()
    
    
        items = []
        for p in payments:
            status_badge = f'<span class="badge-status badge-paid">已支付</span>' if p[4] == 'paid' else f'<span class="badge-status badge-pending">待支付</span>'
            items.append({
                "cols": [p[0], p[1], '月费' if p[2] == 'monthly' else '年费', f'¥{p[3]}', status_badge, p[5]]
            })
    
        template = template_env.get_template("list_page.html")
        html_content = template.render(
            request=request,
            page_title="支付管理",
            active_page="payments",
            columns=["订单号", "柒客ID", "类型", "金额", "状态", "创建时间"],
            items=items
        )
        return Response(content=html_content, media_type="text/html")

@app.get("/admin/messages")
def admin_messages(request: Request):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return RedirectResponse(url="/admin/login")
    with get_conn_cursor() as (conn, cursor):
        cursor.execute("SELECT id, from_qikeid, to_qikeid, content, send_time, is_read FROM message ORDER BY send_time DESC")
        rows = cursor.fetchall()
        messages = [{"id": r[0], "from_qikeid": r[1], "to_qikeid": r[2], "content": r[3] or "", "send_time": r[4] or "", "is_read": r[5]} for r in rows]
        template = template_env.get_template("messages.html")
        html_content = template.render(request=request, page_title="消息管理", active_page="messages", messages=messages)
        return Response(content=html_content, media_type="text/html")

@app.get("/admin/reports")
def admin_reports(request: Request):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return RedirectResponse(url="/admin/login")
    with get_conn_cursor() as (conn, cursor):
        cursor.execute("SELECT report_id, qike_id, report_type, description, status, created_at FROM reports ORDER BY created_at DESC")
        rows = cursor.fetchall()
        reports = [{"report_id": r[0], "qike_id": r[1], "report_type": r[2], "description": r[3] or "", "status": r[4] or "", "created_at": r[5] or ""} for r in rows]
        template = template_env.get_template("reports.html")
        html_content = template.render(request=request, page_title="举报管理", active_page="reports", reports=reports)
        return Response(content=html_content, media_type="text/html")

@app.get("/admin/volunteers")
def admin_volunteers(request: Request):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return RedirectResponse(url="/admin/login")
    with get_conn_cursor() as (conn, cursor):
        cursor.execute("SELECT application_id, qike_id, category, content, status, created_at FROM volunteer_applications ORDER BY created_at DESC")
        rows = cursor.fetchall()
        volunteers = [{"application_id": v[0], "qike_id": v[1], "category": v[2] or "", "content": v[3] or "", "status": v[4] or "", "created_at": v[5] or ""} for v in rows]
        template = template_env.get_template("volunteers.html")
        html_content = template.render(request=request, page_title="志愿者管理", active_page="volunteers", volunteers=volunteers)
        return Response(content=html_content, media_type="text/html")

@app.get("/admin/feedback")
def admin_feedback(request: Request):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return RedirectResponse(url="/admin/login")
    with get_conn_cursor() as (conn, cursor):
        try:
            cursor.execute("SELECT id, feedback_id, qike_id, category, content, status, created_at FROM co_create_feedback ORDER BY created_at DESC")
            rows = cursor.fetchall()
        except Exception:
            rows = []
        feedbacks = [{"id": f[0], "feedback_id": f[1], "qike_id": f[2], "category": f[3] or "", "content": f[4] or "", "status": f[5] or "", "created_at": f[6] or ""} for f in rows]
        template = template_env.get_template("feedback.html")
        html_content = template.render(request=request, page_title="共创反馈", active_page="feedback", feedbacks=feedbacks)
        return Response(content=html_content, media_type="text/html")

@app.get("/admin/user/{qike_id}")
def admin_user_detail(request: Request, qike_id: str):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return RedirectResponse(url="/admin/login")
    
    with get_conn_cursor() as (conn, cursor):
    
        cursor.execute("SELECT * FROM user WHERE qike_id = %s", (qike_id,))
        user = cursor.fetchone()
    
    
        if not user:
            return {"code": -1, "msg": "用户不存在"}
    
        user_dict = {
            "id": user[0],
            "nickname": user[1],
            "email": user[2],
            "study_status": user[3],
            "city": user[4],
            "enroll_year": user[5],
            "animal": user[6],
            "cannot_accept": user[7],
            "know_like": user[8],
            "know_skill": user[9],
            "inner_feel": user[10],
            "competition_view": user[11],
            "different_mood": user[12],
            "political": user[13],
            "proud_quality": user[14],
            "flower_name": user[15],
            "avatar": user[16],
            "phone": user[17],
            "password": user[18],
            "gender": user[19],
            "wx_openid": user[20],
            "qike_id": user[21],
            "status": user[22],
            "create_time": user[23],
            "update_time": user[24],
            "last_active_time": user[25],
            "member_expire_time": user[26],
            "points": user[27],
            "is_party_member": user[28],
            "party_certified_at": user[29],
            "party_certificate_image": user[30]
        }
    
        template = template_env.get_template("user_detail.html")
        html_content = template.render(request=request, active_page="users", user=user_dict)
        return Response(content=html_content, media_type="text/html")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=env_int("PORT", 9007))

# ====================== API别名路由（兼容前端调用）======================

@app.post("/diary_sign_in")
def diary_sign_in_alias(form: AliasDiaryForm):
    try:
        if not form.qike_id or not form.content:
            return {"code": -1, "msg": "参数不完整"}

        now = datetime.now()
        current_month_start = now.strftime("%Y-%m-01")

        with get_conn_cursor() as (conn, cursor):

            cursor.execute("SELECT id FROM diaries WHERE qike_id = %s AND created_at >= %s", (form.qike_id, current_month_start))
            if cursor.fetchone():
                return {"code": -1, "msg": "本月已提交过日记"}

            diary_id = f"DIARY{int(time.time())}{random.randint(1000, 9999)}"
            now_str = now.strftime("%Y-%m-%d %H:%M:%S")

            cursor.execute("""
                INSERT INTO diaries (diary_id, qike_id, content, created_at)
                VALUES (%s, %s, %s, %s)
            """, (diary_id, form.qike_id, form.content, now_str))

            expire_time = datetime.now() + timedelta(days=30)
            cursor.execute("UPDATE user SET member_expire_time = %s WHERE qike_id = %s", (expire_time, form.qike_id))

            conn.commit()

            return {"code": 0, "msg": "日记提交成功"}
    except Exception as e:
        print(f"日记提交失败: {str(e)}")
        return {"code": -1, "msg": f"提交失败: {str(e)}"}

@app.post("/get_user_info")
async def get_user_info_alias(request: Request):
    try:
        body = await request.json()
        qike_id = body.get("qike_id", "")
    except Exception:
        return {"code": -1, "msg": "参数错误"}

    if not qike_id:
        return {"code": -1, "msg": "缺少qike_id参数"}

    with get_conn_cursor() as (conn, cursor):
        cursor.execute("""
            SELECT nickname, qike_id, create_time, avatar, flower_name, animal, know_like, know_skill, points, email
            FROM user WHERE qike_id = %s
        """, (qike_id,))
        user = cursor.fetchone()

        if not user:
            return {"code": -1, "msg": "用户不存在"}

        return {
            "code": 0,
            "data": {
                "nickname": user[0],
                "qike_id": user[1],
                "create_time": user[2].strftime("%Y-%m-%d %H:%M:%S") if user[2] else "",
                "avatar": user[3],
                "flower_name": user[4],
                "animal": user[5],
                "know_like": user[6],
                "know_skill": user[7],
                "points": user[8] if user[8] else 0,
                "email": user[9] or ""
            }
        }

@app.post("/check_member")
def check_member_alias(form: AliasCheckMemberForm):
    try:
        with get_conn_cursor() as (conn, cursor):
            cursor.execute("SELECT member_expire_time, last_active_time FROM user WHERE qike_id = %s", (form.qike_id,))
            result = cursor.fetchone()

            if not result:
                return {"code": -1, "msg": "用户不存在"}

            expire_time = result[0]
            is_member = expire_time and expire_time > datetime.now() if expire_time else False

            return {
                "code": 0,
                "data": {
                    "is_member": is_member,
                    "expire_time": expire_time.strftime("%Y-%m-%d %H:%M:%S") if expire_time else ""
                }
            }
    except Exception as e:
        return {"code": -1, "msg": f"错误: {str(e)}"}

@app.post("/create_payment")
def create_payment_alias(form: AliasCreatePaymentForm):
    order_id = f"ORD{int(time.time())}{random.randint(1000, 9999)}"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_conn_cursor() as (conn, cursor):

        try:
            cursor.execute("""
                INSERT INTO payment_orders (order_id, qike_id, payment_type, amount, status, created_at)
                VALUES (%s, %s, %s, %s, 'pending', %s)
            """, (order_id, form.qike_id, form.payment_type, form.amount, now_str))

            conn.commit()

            qr_code_url = f"/static/qr_{form.amount}yuan.png"
            return {"code": 0, "data": {"order_id": order_id, "qr_code_url": qr_code_url}}
        except Exception as e:
            return {"code": -1, "msg": f"创建订单失败: {str(e)}"}

@app.post("/points_transfer")
def points_transfer_alias(form: AliasPointsTransferForm):
    with get_conn_cursor() as (conn, cursor):

        try:
            cursor.execute("SELECT points FROM user WHERE qike_id = %s", (form.qike_id,))
            result = cursor.fetchone()
            if not result:
                return {"code": -1, "msg": "用户不存在"}

            current_points = result[0] if result[0] else 0
            if current_points < form.points:
                return {"code": -1, "msg": "积分不足"}

            pt_result = _award_points(conn, cursor, form.qike_id, "transfer",
                                      override_points=-form.points,
                                      description="积分转账")
            new_points = pt_result.get("balance", current_points - form.points)

            conn.commit()

            return {"code": 0, "msg": "转账成功", "data": {"balance": new_points}}
        except Exception as e:
            return {"code": -1, "msg": f"转账失败: {str(e)}"}

@app.post("/party_member_certification")
def party_certification_alias(form: AliasPartyCertForm):
    with get_conn_cursor() as (conn, cursor):

        try:
            cursor.execute("SELECT is_party_member FROM user WHERE qike_id = %s", (form.qike_id,))
            result = cursor.fetchone()
            if not result:
                return {"code": -1, "msg": "用户不存在"}

            if result[0]:
                return {"code": -1, "msg": "已经是党员"}

            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            img = form.image_url or form.party_certificate_image
            cursor.execute("""
                UPDATE user SET is_party_member = 1, party_certified_at = %s, party_certificate_image = %s
                WHERE qike_id = %s
            """, (now_str, img, form.qike_id))

            conn.commit()

            return {"code": 0, "msg": "认证成功"}
        except Exception as e:
            return {"code": -1, "msg": f"认证失败: {str(e)}"}

@app.post("/submitReport")
def submit_report_alias(form: AliasReportForm):
    report_id = f"REP{int(time.time())}{random.randint(1000, 9999)}"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_conn_cursor() as (conn, cursor):

        try:
            cursor.execute("""
                INSERT INTO reports (report_id, qike_id, report_type, description, evidence_url, status, created_at)
                VALUES (%s, %s, %s, %s, %s, 'pending', %s)
            """, (report_id, form.qike_id, form.report_type, form.description, form.evidence_url, now_str))

            conn.commit()

            return {"code": 0, "msg": "举报成功", "data": {"report_id": report_id}}
        except Exception as e:
            return {"code": -1, "msg": f"举报失败: {str(e)}"}

@app.post("/submit_volunteer")
def submit_volunteer_alias(form: AliasVolunteerForm):
    application_id = f"VOL{int(time.time())}{random.randint(1000, 9999)}"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_conn_cursor() as (conn, cursor):

        try:
            cursor.execute("""
                INSERT INTO volunteer_applications (application_id, qike_id, category, content, status, created_at)
                VALUES (%s, %s, %s, %s, 'pending', %s)
            """, (application_id, form.qike_id, form.category, form.content, now_str))

            conn.commit()

            return {"code": 0, "msg": "申请成功", "data": {"application_id": application_id}}
        except Exception as e:
            return {"code": -1, "msg": f"申请失败: {str(e)}"}

@app.post("/get_points")
async def get_points_alias(request: Request):
    try:
        body = await request.json()
        qike_id = body.get("qike_id", "")
    except Exception:
        return {"code": -1, "msg": "参数错误"}

    if not qike_id:
        return {"code": -1, "msg": "缺少qike_id参数"}

    with get_conn_cursor() as (conn, cursor):
        cursor.execute("SELECT points FROM user WHERE qike_id = %s", (qike_id,))
        row = cursor.fetchone()

        if not row:
            return {"code": -1, "msg": "用户不存在"}

        return {"code": 0, "data": {"points": float(row[0]) if row[0] else 0.0}}

@app.post("/create_report")
async def create_report_alias(request: Request):
    try:
        body = await request.json()
        qike_id = body.get("qike_id", "")
        report_type = body.get("report_type", "")
        description = body.get("description", "")
        evidence_url = body.get("evidence_url", "")
    except Exception:
        return {"code": -1, "msg": "参数错误"}

    if not qike_id or not report_type:
        return {"code": -1, "msg": "参数不完整"}

    report_id = f"REP{int(time.time())}{random.randint(1000, 9999)}"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_conn_cursor() as (conn, cursor):

        try:
            cursor.execute("SELECT points FROM user WHERE qike_id = %s", (qike_id,))
            result = cursor.fetchone()
            if not result:
                return {"code": -1, "msg": "用户不存在"}

            cursor.execute("""
                INSERT INTO reports (report_id, qike_id, report_type, description, evidence_url, status, created_at)
                VALUES (%s, %s, %s, %s, %s, 'pending', %s)
            """, (report_id, qike_id, report_type, description, evidence_url, now_str))

            pt_result = _award_points(conn, cursor, qike_id, "report")
            new_points = pt_result.get("balance", 0)

            conn.commit()

            return {"code": 0, "msg": "举报成功", "data": {"report_id": report_id, "points": new_points}}
        except Exception as e:
            return {"code": -1, "msg": f"举报失败: {str(e)}"}

# ====================== 七钛人生系统活动 ======================

class SystemActivityForm(BaseModel):
    qike_id: str = ""

@app.post("/system_activity_status")
def system_activity_status(form: SystemActivityForm):
    if not form.qike_id:
        return {"code": -1, "msg": "缺少qike_id参数"}

    with get_conn_cursor() as (conn, cursor):

        cursor.execute("SELECT id FROM system_activity_applications WHERE qike_id = %s", (form.qike_id,))
        row = cursor.fetchone()

        if row:
            return {"code": 0, "applied": True}
        else:
            return {"code": 0, "applied": False}

@app.post("/apply_system_activity")
def apply_system_activity(form: SystemActivityForm):
    if not form.qike_id:
        return {"code": -1, "msg": "缺少qike_id参数"}

    with get_conn_cursor() as (conn, cursor):

        cursor.execute("SELECT nickname FROM user WHERE qike_id = %s", (form.qike_id,))
        user = cursor.fetchone()
        if not user:
            return {"code": -1, "msg": "用户不存在"}

        nickname = user[0] or ""

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        try:
            cursor.execute("""
                INSERT INTO system_activity_applications (qike_id, nickname, status, applied_at)
                VALUES (%s, %s, 'pending', %s)
            """, (form.qike_id, nickname, now_str))
            conn.commit()
            return {"code": 0, "message": "报名成功"}
        except Exception as e:
            if "Duplicate" in str(e) or "1062" in str(e):
                return {"code": 0, "message": "你已报名过该活动", "applied": True}
            conn.rollback()
            return {"code": -1, "msg": f"报名失败: {str(e)}"}

@app.get("/admin/system_activity")
def admin_system_activity(request: Request):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return RedirectResponse(url="/admin/login", status_code=302)

    with get_conn_cursor() as (conn, cursor):

        cursor.execute("""
            SELECT sa.id, sa.qike_id, sa.nickname, sa.status,
                   DATE_FORMAT(sa.applied_at, '%Y-%m-%d %H:%i') as applied_at,
                   DATE_FORMAT(sa.reviewed_at, '%Y-%m-%d %H:%i') as reviewed_at,
                   sa.reviewer_note
            FROM system_activity_applications sa
            ORDER BY sa.applied_at DESC
        """)
        rows = cursor.fetchall()

        total = len(rows)
        pending_count = sum(1 for r in rows if r[3] == 'pending')
        approved_count = sum(1 for r in rows if r[3] == 'approved')
        rejected_count = sum(1 for r in rows if r[3] == 'rejected')

        items = []
        for r in rows:
            items.append({
                "cols": [r[0], r[1], r[2] or "-", r[3], r[4] or "-", r[5] or "-", r[6] or "-"]
            })


        template = template_env.get_template("list_page.html")
        html_content = template.render(
            request=request,
            page_title="七钛人生系统活动",
            active_page="system_activity",
            stats=[{"label": "总报名", "value": total}, {"label": "待审核", "value": pending_count},
                   {"label": "已通过", "value": approved_count}, {"label": "已拒绝", "value": rejected_count}],
            columns=["ID", "柒客ID", "昵称", "状态", "报名时间", "审核时间", "备注"],
            items=items,
            back_url="/admin"
        )
        return Response(content=html_content, media_type="text/html")


@app.get("/admin/ai_prompts")
def admin_ai_prompts(request: Request):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return RedirectResponse(url="/admin/login")
    template = template_env.get_template("ai_prompts.html")
    return Response(content=template.render(request=request, active_page="ai_prompts"), media_type="text/html")


@app.get("/admin/ai_prompts/get")
def admin_ai_prompts_get(request: Request, file: str = ""):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return {"code": -1, "msg": "未登录"}
    allowed_files = ["diary_analysis.txt", "life_system.txt", "diary_question.txt", "question_bank.json", "life_system_config.json", "points_config.json"]
    if file not in allowed_files:
        return {"code": -1, "msg": "不允许的文件"}
    filepath = AI_PROMPTS_DIR / file
    if not filepath.exists():
        return {"code": -1, "msg": "文件不存在"}
    return {"code": 0, "data": filepath.read_text(encoding="utf-8")}


@app.post("/admin/ai_prompts/save")
def admin_ai_prompts_save(request: Request, body: dict = {}):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return {"code": -1, "msg": "未登录"}
    allowed_files = ["diary_analysis.txt", "life_system.txt", "diary_question.txt", "question_bank.json", "life_system_config.json", "points_config.json"]
    file = body.get("file", "")
    content = body.get("content", "")
    if file not in allowed_files:
        return {"code": -1, "msg": "不允许的文件"}
    filepath = AI_PROMPTS_DIR / file
    try:
        if file.endswith(".json"):
            json.loads(content)
        filepath.write_text(content, encoding="utf-8")
        return {"code": 0, "msg": "保存成功"}
    except json.JSONDecodeError:
        return {"code": -1, "msg": "JSON格式错误，请检查语法"}
    except Exception as e:
        return {"code": -1, "msg": str(e)}


@app.get("/admin/points_config")
def admin_points_config(request: Request):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return RedirectResponse(url="/admin/login")
    template = template_env.get_template("points_config.html")
    return Response(content=template.render(request=request, active_page="points_config"), media_type="text/html")


@app.get("/admin/points_config/get")
def admin_points_config_get(request: Request):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return {"code": -1, "msg": "未登录"}
    filepath = AI_PROMPTS_DIR / "points_config.json"
    if not filepath.exists():
        return {"code": -1, "msg": "配置文件不存在"}
    return {"code": 0, "data": filepath.read_text(encoding="utf-8")}


@app.post("/admin/points_config/save")
def admin_points_config_save(request: Request, body: dict = {}):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return {"code": -1, "msg": "未登录"}
    content = body.get("content", "")
    filepath = AI_PROMPTS_DIR / "points_config.json"
    try:
        parsed = json.loads(content)
        if "rules" not in parsed or "limits" not in parsed:
            return {"code": -1, "msg": "配置格式错误：缺少 rules 或 limits 字段"}
        filepath.write_text(content, encoding="utf-8")
        return {"code": 0, "msg": "保存成功，即时生效"}
    except json.JSONDecodeError:
        return {"code": -1, "msg": "JSON格式错误，请检查语法"}
    except Exception as e:
        return {"code": -1, "msg": str(e)}


# ====================== 人生系统日记 v2 (加密+AI) ======================

class DiaryV2Form(BaseModel):
    qike_id: str = ""
    content: str = ""
    mood: str = ""
    tags: str = ""
    image_url: str = ""

class DiaryListForm(BaseModel):
    qike_id: str = ""
    page: int = 1
    page_size: int = 20
    msg_type: str = ""

class DiaryDetailForm(BaseModel):
    qike_id: str = ""
    diary_id: str = ""

class DiaryDeleteForm(BaseModel):
    qike_id: str = ""
    diary_id: str = ""

class AIAnalysisForm(BaseModel):
    qike_id: str = ""
    diary_id: str = ""
    force_reanalyze: bool = False

def _call_ai(prompt: str, content: str, model: str = None) -> dict:
    if not model:
        model = AI_CONFIG["model_chat"]
    try:
        t0 = time.time()
        headers = {
            "Authorization": f"Bearer {AI_CONFIG['api_key']}",
            "Content-Type": "application/json; charset=utf-8"
        }
        if "openrouter" in AI_CONFIG['api_base']:
            headers["HTTP-Referer"] = "https://seventispace.xyz"
            headers["X-Title"] = "QiKe Mini Program"
        resp = requests.post(
            f"{AI_CONFIG['api_base']}/chat/completions",
            headers=headers,
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": content}
                ],
                "temperature": 0.3,
                "max_tokens": 1500
            },
            timeout=30
        )
        elapsed = time.time() - t0
        data = resp.json()
        text = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        return {"success": True, "text": text, "elapsed": elapsed, "raw": data}
    except Exception as e:
        return {"success": False, "error": str(e), "elapsed": 0}

def _analyze_diary_async(diary_id: str, qike_id: str):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT content_encrypted FROM diaries_v2 WHERE diary_id=%s AND is_deleted=0", (diary_id,))
            row = cursor.fetchone()
            if not row:
                cursor.execute("UPDATE diaries_v2 SET ai_analyzed=3 WHERE diary_id=%s", (diary_id,))
                conn.commit()
                return
            content = diary_decrypt(row[0])

            classify_prompt = _load_ai_prompt("diary_analysis.txt")
            if not classify_prompt:
                classify_prompt = "分析以下日记内容，返回JSON格式：category, sub_categories, keywords, sentiment, sentiment_score, summary, insight, life_system_tags, progress_contribution, distilled_profile, ai_title"

            result = _call_ai(classify_prompt, content)
            if not result["success"]:
                cursor.execute("UPDATE diaries_v2 SET ai_analyzed=3 WHERE diary_id=%s", (diary_id,))
                conn.commit()
                return

            import re
            text = result["text"].strip()
            if text.startswith("```"):
                text = re.sub(r'^```(?:json)?\s*', '', text)
                text = re.sub(r'\s*```$', '', text)

            ai_data = json.loads(text)

            analysis_id = f"ANA{int(time.time())}{random.randint(100,999)}"
            cursor.execute("""
                INSERT INTO diary_ai_analysis 
                (analysis_id, diary_id, qike_id, category, sub_categories, keywords,
                 sentiment, sentiment_score, summary, insight, life_system_tags,
                 progress_contribution, model_used, analysis_time)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, (
                analysis_id, diary_id, qike_id,
                ai_data.get("category", ""), ",".join(ai_data.get("sub_categories", [])),
                ",".join(ai_data.get("keywords", [])),
                ai_data.get("sentiment", "neutral"),
                float(ai_data.get("sentiment_score", 0)),
                ai_data.get("summary", ""),
                ai_data.get("insight", ""),
                ",".join(ai_data.get("life_system_tags", [])),
                float(ai_data.get("progress_contribution", 1.0)),
                AI_CONFIG["model_chat"], result["elapsed"]
            ))

            ai_title = ai_data.get("ai_title", "").strip().strip('"').strip("'")
            if len(ai_title) > 20:
                ai_title = ai_title[:20]

            cursor.execute("UPDATE diaries_v2 SET ai_analyzed=2, ai_title=%s WHERE diary_id=%s", (ai_title, diary_id))

            distilled = ai_data.get("distilled_profile", "")
            if distilled:
                cursor.execute("SELECT distilled_profile FROM life_system_progress WHERE qike_id=%s", (qike_id,))
                prof_row = cursor.fetchone()
                existing = prof_row[0] if prof_row and prof_row[0] else ""
                profiles = [p.strip() for p in existing.split("|") if p.strip()] if existing else []
                if distilled not in profiles:
                    profiles.append(distilled)
                    if len(profiles) > 50:
                        profiles = profiles[-50:]
                cursor.execute("UPDATE life_system_progress SET distilled_profile=%s WHERE qike_id=%s", ("|".join(profiles), qike_id))

            conn.commit()

            progress_val = float(ai_data.get("progress_contribution", 1.0))
            _update_life_progress(conn, cursor, qike_id, progress_val, ai_data.get("life_system_tags", []))

            _award_points(conn, cursor, qike_id, "diary_reward")

            try:
                cursor.execute("""
                    SELECT DISTINCT DATE(created_at) FROM diaries_v2
                    WHERE qike_id=%s AND is_deleted=0
                    ORDER BY DATE(created_at) DESC LIMIT 35
                """, (qike_id,))
                date_rows = cursor.fetchall()
                if date_rows:
                    diary_dates = sorted([r[0] for r in date_rows], reverse=True)
                    from datetime import timedelta as _td
                    streak = 1
                    for i in range(len(diary_dates) - 1):
                        if diary_dates[i] - diary_dates[i+1] == _td(days=1):
                            streak += 1
                        else:
                            break
                    streak_key = f"streak_bonus_{streak}"
                    pts_config = _get_points_config()
                    if pts_config.get("rules", {}).get(streak_key, {}).get("enabled", False):
                        _award_points(conn, cursor, qike_id, streak_key, description=f"连续{streak}天记录奖励")
            except Exception:
                pass

            conn.commit()

        except Exception as e:
            print(f"[AI分析异常] diary={diary_id}: {e}")
            try:
                cursor.execute("UPDATE diaries_v2 SET ai_analyzed=3 WHERE diary_id=%s", (diary_id,))
                conn.commit()
            except Exception:
                pass

def _update_life_progress(conn, cursor, qike_id: str, contribution: float, tags: list):
    cursor.execute("""SELECT total_diaries, analyzed_diaries, current_stage, 
                      progress_value, unlocked_dimensions, life_guide_draft 
                      FROM life_system_progress WHERE qike_id=%s""", (qike_id,))
    row = cursor.fetchone()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    stages = LIFE_SYSTEM_CONFIG["stages"]

    if not row:
        current_stage_key = "awakening"
        progress = min(float(contribution), float(LIFE_SYSTEM_CONFIG["max_progress"]))
        unlocked = json.dumps(tags[:1] if tags else []) if tags else "[]"
        guide_draft = ""
        total_diaries = 1
        analyzed = 1
        cursor.execute("""
            INSERT INTO life_system_progress 
            (qike_id, total_diaries, analyzed_diaries, current_stage, progress_value,
             unlocked_dimensions, life_guide_draft, last_diary_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
        """, (qike_id, total_diaries, analyzed, current_stage_key, progress, unlocked, guide_draft, now))
    else:
        total_diaries = int(row[0]) + 1
        analyzed = int(row[1]) + 1
        old_stage = str(row[2])
        old_progress = float(row[3])
        old_unlocked = json.loads(row[4]) if row[4] else []
        guide_draft = row[5] or ""
        new_progress = min(old_progress + contribution, float(LIFE_SYSTEM_CONFIG["max_progress"]))

        for tag in tags:
            if tag not in old_unlocked:
                old_unlocked.append(tag)

        new_stage = old_stage
        for stage in reversed(stages):
            if new_progress >= float(stage["threshold"]):
                new_stage = stage["key"]
                break

        cursor.execute("""
            UPDATE life_system_progress SET total_diaries=%s, analyzed_diaries=%s,
               current_stage=%s, progress_value=%s, unlocked_dimensions=%s,
               last_diary_at=%s WHERE qike_id=%s
        """, (total_diaries, analyzed, new_stage, new_progress,
              json.dumps(old_unlocked), now, qike_id))
    conn.commit()


@app.post("/diary_v2/submit")
def diary_v2_submit(form: DiaryV2Form):
    if not form.qike_id or not form.content:
        return {"code": -1, "msg": "参数不完整"}
    if len(form.content.strip()) < 10:
        return {"code": -1, "msg": "日记内容至少需要10个字"}

    with get_conn_cursor() as (conn, cursor):
        try:
            diary_id = f"DV{int(time.time())}{random.randint(1000,9999)}"
            encrypted_content = diary_encrypt(form.content)
            word_count = len(form.content.strip())

            cursor.execute("""
                INSERT INTO diaries_v2 (diary_id, qike_id, content_encrypted, mood, tags,
                    word_count, has_image, image_url, ai_analyzed)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,0)
            """, (diary_id, form.qike_id, encrypted_content, form.mood or "",
                  form.tags or "", word_count,
                  1 if form.image_url else 0, form.image_url or ""))
            conn.commit()

            threading.Thread(target=_analyze_diary_async, args=(diary_id, form.qike_id), daemon=True).start()

            return {"code": 0, "msg": "日记已保存，AI正在分析中", "data": {"diary_id": diary_id}}
        except Exception as e:
            return {"code": -1, "msg": f"保存失败: {str(e)}"}


@app.post("/diary_v2/list")
def diary_v2_list(form: DiaryListForm):
    if not form.qike_id:
        return {"code": -1, "msg": "缺少qike_id"}

    with get_conn_cursor() as (conn, cursor):
        offset = (form.page - 1) * form.page_size

        cursor.execute("""
            SELECT d.diary_id, d.mood, d.tags, d.word_count, d.has_image, d.image_url,
                   d.ai_analyzed, d.created_at, d.ai_title,
                   a.category, a.sentiment, a.summary
            FROM diaries_v2 d
            LEFT JOIN diary_ai_analysis a ON d.diary_id = a.diary_id
            WHERE d.qike_id=%s AND d.is_deleted=0
            ORDER BY d.created_at DESC LIMIT %s OFFSET %s
        """, (form.qike_id, form.page_size, offset))

        rows = cursor.fetchall()
        cursor.execute("SELECT COUNT(*) FROM diaries_v2 WHERE qike_id=%s AND is_deleted=0", (form.qike_id,))
        total = cursor.fetchone()[0]

        diaries = []
        for r in rows:
            diaries.append({
                "diary_id": r[0], "mood": r[1] or "", "tags": r[2] or "",
                "word_count": r[3], "has_image": bool(r[4]), "image_url": r[5] or "",
                "ai_status": {0: "pending", 1: "analyzing", 2: "done", 3: "failed"}.get(r[6], "unknown"),
                "created_at": r[7].strftime("%Y-%m-%d %H:%M") if isinstance(r[7], datetime) else str(r[7]),
                "ai_title": r[8] or "",
                "ai_category": r[9] or "", "ai_sentiment": r[10] or "", "ai_summary": r[11] or ""
            })

        return {
            "code": 0,
            "diaries": diaries,
            "total": total,
            "page": form.page,
            "page_size": form.page_size,
            "has_more": offset + len(rows) < total
        }


@app.post("/diary_v2/detail")
def diary_v2_detail(form: DiaryDetailForm):
    if not form.qike_id or not form.diary_id:
        return {"code": -1, "msg": "参数不完整"}

    with get_conn_cursor() as (conn, cursor):
        cursor.execute("""
            SELECT d.diary_id, d.content_encrypted, d.mood, d.tags, d.word_count,
                   d.has_image, d.image_url, d.ai_analyzed, d.created_at, d.ai_title,
                   a.analysis_id, a.category, a.sub_categories, a.keywords, a.sentiment,
                   a.sentiment_score, a.summary, a.insight, a.life_system_tags,
                   a.progress_contribution, a.model_used
            FROM diaries_v2 d
            LEFT JOIN diary_ai_analysis a ON d.diary_id = a.diary_id
            WHERE d.diary_id=%s AND d.qike_id=%s AND d.is_deleted=0
        """, (form.diary_id, form.qike_id))
        row = cursor.fetchone()

        if not row:
            return {"code": -1, "msg": "日记不存在"}

        ai = {}
        if row[10]:
            ai = {
                "analysis_id": row[10],
                "category": row[11] or "",
                "sub_categories": (row[12] or "").split(",") if row[12] else [],
                "keywords": (row[13] or "").split(",") if row[13] else [],
                "sentiment": row[14] or "",
                "sentiment_score": float(row[15]) if row[15] else 0,
                "summary": row[16] or "",
                "insight": row[17] or "",
                "life_system_tags": (row[18] or "").split(",") if row[18] else [],
                "progress_contribution": float(row[19]) if row[19] else 0,
                "model_used": row[20] or ""
            }

        return {
            "code": 0,
            "data": {
                "diary_id": row[0],
                "content": diary_decrypt(row[1]),
                "mood": row[2] or "",
                "tags": (row[3] or "").split(",") if row[3] else [],
                "word_count": row[4],
                "has_image": bool(row[5]),
                "image_url": row[6] or "",
                "ai_status": {0: "pending", 1: "analyzing", 2: "done", 3: "failed"}.get(row[7], "unknown"),
                "created_at": row[8].strftime("%Y-%m-%d %H:%M:%S") if isinstance(row[8], datetime) else str(row[8]),
                "ai_title": row[9] or "",
                "ai_analysis": ai
            }
        }


@app.post("/diary_v2/delete")
def diary_v2_delete(form: DiaryDeleteForm):
    if not form.qike_id or not form.diary_id:
        return {"code": -1, "msg": "参数不完整"}
    with get_conn_cursor() as (conn, cursor):
        cursor.execute("UPDATE diaries_v2 SET is_deleted=1 WHERE diary_id=%s AND qike_id=%s",
                      (form.diary_id, form.qike_id))
        affected = cursor.rowcount
        conn.commit()
        if affected > 0:
            return {"code": 0, "msg": "删除成功"}
        return {"code": -1, "msg": "日记不存在或无权操作"}


@app.post("/diary_v2/reanalyze")
def diary_v2_reanalyze(form: AIAnalysisForm):
    if not form.qike_id or not form.diary_id:
        return {"code": -1, "msg": "参数不完整"}
    with get_conn_cursor() as (conn, cursor):
        cursor.execute("SELECT diary_id FROM diaries_v2 WHERE diary_id=%s AND qike_id=%s AND is_deleted=0",
                      (form.diary_id, form.qike_id))
        if not cursor.fetchone():
            return {"code": -1, "msg": "日记不存在"}
        cursor.execute("DELETE FROM diary_ai_analysis WHERE diary_id=%s", (form.diary_id,))
        cursor.execute("UPDATE diaries_v2 SET ai_analyzed=0 WHERE diary_id=%s", (form.diary_id,))
        conn.commit()
        threading.Thread(target=_analyze_diary_async, args=(form.diary_id, form.qike_id), daemon=True).start()
        return {"code": 0, "msg": "已提交重新分析"}


class DiaryQuestionForm(BaseModel):
    qike_id: str = ""
    category: str = ""
    answered_questions: list = []

@app.post("/diary_v2/get_question")
def diary_v2_get_question(form: DiaryQuestionForm):
    if not form.qike_id:
        return {"code": -1, "msg": "缺少qike_id参数"}
    
    question_bank = _get_question_bank()
    categories = question_bank.get("categories", {})
    weights = question_bank.get("random_weight", {})
    
    if form.category and form.category in categories:
        selected_category = form.category
        questions = categories[selected_category].get("questions", [])
        if questions:
            return {
                "code": 0,
                "data": {
                    "category": selected_category,
                    "category_name": categories[selected_category].get("name", ""),
                    "category_icon": categories[selected_category].get("icon", ""),
                    "question": random.choice(questions),
                    "is_ai_generated": False
                }
            }
    
    available_categories = list(categories.keys())
    if not available_categories:
        return {"code": -1, "msg": "问题库为空"}
    
    category_weights = [weights.get(cat, 10) for cat in available_categories]
    selected_category = random.choices(available_categories, weights=category_weights, k=1)[0]
    questions = categories[selected_category].get("questions", [])
    
    if not questions:
        return {"code": -1, "msg": "该分类下没有问题"}
    
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT mood FROM diaries_v2 
                WHERE qike_id=%s AND is_deleted=0 
                ORDER BY created_at DESC LIMIT 3
            """, (form.qike_id,))
            recent_moods = [row[0] for row in cursor.fetchall() if row[0]]
            
            cursor.execute("""
                SELECT da.category FROM diary_ai_analysis da
                JOIN diaries_v2 d ON da.diary_id = d.diary_id
                WHERE d.qike_id=%s AND d.is_deleted=0
                ORDER BY da.created_at DESC LIMIT 5
            """, (form.qike_id,))
            recent_topics = [row[0] for row in cursor.fetchall() if row[0]]
            
            cursor.execute("""
                SELECT current_stage, unlocked_dimensions 
                FROM life_system_progress WHERE qike_id=%s
            """, (form.qike_id,))
            progress_row = cursor.fetchone()
            
            life_stage = progress_row[0] if progress_row else "awakening"
            unlocked = json.loads(progress_row[1]) if progress_row and progress_row[1] else []
    except Exception as e:
        print(f"[获取用户状态失败] {e}")
        recent_moods = []
        recent_topics = []
        life_stage = "awakening"
        unlocked = []
    
    ai_prompt_template = _load_ai_prompt("diary_question.txt")
    if ai_prompt_template:
        sample_questions = "\n".join([f"- {q}" for q in random.sample(questions, min(3, len(questions)))])
        answered_str = "无（这是第一个问题）"
        if form.answered_questions:
            answered_str = "\n".join([f"Q{i+1}: {q}" for i, q in enumerate(form.answered_questions)])
        ai_prompt = ai_prompt_template.replace(
            "{recent_mood}", "、".join(recent_moods[-3:]) if recent_moods else "未知"
        ).replace(
            "{recent_topics}", "、".join(recent_topics[-5:]) if recent_topics else "未知"
        ).replace(
            "{life_stage}", life_stage
        ).replace(
            "{unlocked_dimensions}", "、".join(unlocked) if unlocked else "无"
        ).replace(
            "{answered_questions}", answered_str
        ).replace(
            "{question_samples}", sample_questions
        )
        
        ai_result = _call_ai(ai_prompt, "请生成一个问题")
        if ai_result.get("success"):
            ai_text = ai_result.get("text", "").strip()
            import re as _re
            if ai_text.startswith("```"):
                ai_text = _re.sub(r'^```(?:json)?\s*', '', ai_text)
                ai_text = _re.sub(r'\s*```$', '', ai_text)
            try:
                ai_data = json.loads(ai_text)
                ai_question = ai_data.get("question", "")
                is_final = ai_data.get("is_final", False)
                final_message = ai_data.get("final_message", "")
            except Exception:
                ai_question = ai_text
                is_final = False
                final_message = ""
            
            if ai_question and len(ai_question) > 5:
                return {
                    "code": 0,
                    "data": {
                        "category": selected_category,
                        "category_name": categories[selected_category].get("name", ""),
                        "category_icon": categories[selected_category].get("icon", ""),
                        "question": ai_question,
                        "is_ai_generated": True,
                        "is_final": is_final,
                        "final_message": final_message
                    }
                }
    
    return {
        "code": 0,
        "data": {
            "category": selected_category,
            "category_name": categories[selected_category].get("name", ""),
            "category_icon": categories[selected_category].get("icon", ""),
            "question": random.choice(questions),
            "is_ai_generated": False,
            "is_final": False,
            "final_message": ""
        }
    }


class DiaryImportForm(BaseModel):
    qike_id: str = ""

def _detect_import_format(content: str) -> str:
    trimmed = content.strip()[:2000]
    if trimmed.startswith("{") or trimmed.startswith("["):
        try:
            data = json.loads(trimmed[:50000] if len(trimmed) > 50000 else trimmed)
            if isinstance(data, dict) and "entries" in data:
                return "dayone"
            if isinstance(data, list):
                if len(data) > 0 and isinstance(data[0], dict):
                    first_keys = set(data[0].keys())
                    first_item = data[0]
                    dayone_indicators = {"createdAt", "creationDate", "location", "weather"}
                    has_dayone_marker = bool(first_keys & dayone_indicators)
                    has_dayone_tags = isinstance(first_item.get("tags"), list) and len(first_item.get("tags", [])) > 0
                    if (has_dayone_marker and ("text" in first_keys or "content" in first_keys or "body" in first_keys)) or \
                       (has_dayone_tags and has_dayone_marker):
                        return "dayone"
                    return "generic_json"
        except (json.JSONDecodeError, ValueError):
            pass
    lines = trimmed.split("\n")
    flomo_pattern = re.compile(r'^#\s*.+,\s*\d{4}[-/]\d{1,2}[-/]\d{1,2}')
    for line in lines[:10]:
        line = line.strip()
        if not line:
            continue
        if flomo_pattern.match(line):
            return "flomo"
    if "," in (lines[0] if lines else ""):
        reader = csv.reader(io.StringIO("\n".join(lines[:5])))
        try:
            header = next(reader)
            row = next(reader)
            if any(k in h.lower() for k in ["date", "time", "日期", "时间"] for h in header):
                return "csv"
        except StopIteration:
            pass
    md_date_pattern = re.compile(r'^#{1,3}\s*\d{4}[-/.]\d{1,2}[-/.]\d{1,2}', re.MULTILINE)
    if md_date_pattern.search(trimmed):
        return "markdown"
    return "plaintext"

def _parse_dayone_json(raw: str) -> list:
    entries = []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return entries
    items = data.get("entries", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    for item in items:
        if not isinstance(item, dict):
            continue
        text = ""
        for key in ["text", "content", "body", "description"]:
            if key in item and item[key]:
                text = str(item[key]).strip()
                break
        if not text or len(text) < 3:
            continue
        created = None
        for key in ["createdAt", "created_at", "creationDate", "date"]:
            if key in item and item[key]:
                val = str(item[key])
                for fmt in ["%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ",
                            "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S",
                            "%Y-%m-%d", "%Y/%m/%d"]:
                    try:
                        created = datetime.strptime(val.split(".")[0].split("+")[0][:19], fmt[:len(val.split(".")[0].split("+")[0][:19])])
                    except (ValueError, IndexError):
                        continue
                    break
                if created:
                    break
        tags_raw = item.get("tags", [])
        if isinstance(tags_raw, list):
            tags_str = ",".join(str(t).replace("#", "").strip() for t in tags_raw if t)
        elif isinstance(tags_raw, str):
            tags_str = tags_raw.replace("#", "").strip()
        else:
            tags_str = ""
        mood = item.get("mood", "") or item.get("emotion", "") or ""
        entries.append({"content": text, "date": created, "tags": tags_str, "mood": mood})
    return entries

def _parse_flomo_format(raw: str) -> list:
    entries = []
    lines = raw.strip().split("\n")
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        match = re.match(r'^(#?[^\d,]+?)\s*,\s*(\d{4})[/-](\d{1,2})[/-](\d{1,2})(?:\s+(\d{1,2}):(\d{1,2}))?', line)
        if not match:
            i += 1
            continue
        header_part = match.group(1).strip()
        tag_match = re.findall(r'#([^\s#，,]+)', header_part)
        tags_str = ",".join(tag_match)
        try:
            year, month, day = int(match.group(2)), int(match.group(3)), int(match.group(4))
            hour = int(match.group(5)) if match.group(5) else 12
            minute = int(match.group(6)) if match.group(6) else 0
            dt = datetime(year, month, day, hour, minute)
        except (ValueError, IndexError):
            i += 1
            continue
        content_lines = []
        i += 1
        while i < len(lines):
            next_line = lines[i].strip()
            if not next_line:
                if content_lines:
                    break
                i += 1
                continue
            next_match = re.match(r'^(#?[^\d,]+?)\s*,\s*\d{4}[/-]\d{1,2}[/-]\d{1,2}', next_line)
            if next_match:
                break
            content_lines.append(next_line)
            i += 1
        content = "\n".join(content_lines).strip()
        if not content or len(content) < 3:
            continue
        entries.append({"content": content, "date": dt, "tags": tags_str, "mood": ""})
    return entries

def _parse_csv_format(raw: str) -> list:
    entries = []
    try:
        reader = csv.DictReader(io.StringIO(raw))
        rows = list(reader)
    except Exception:
        return entries
    if not rows:
        return entries
    field_map = {}
    headers_lower = {k.lower(): k for k in rows[0].keys()}
    for candidate in ["content", "text", "body", "内容", "正文", "日记", "diary", "note", "entry"]:
        if candidate in headers_lower:
            field_map["content"] = headers_lower[candidate]
            break
    for candidate in ["date", "time", "datetime", "created_at", "日期", "时间", "创建时间", "day"]:
        if candidate in headers_lower:
            field_map["date"] = headers_lower[candidate]
            break
    for candidate in ["tag", "tags", "标签", "category", "分类", "mood", "心情", "情绪"]:
        if candidate in headers_lower:
            field_map["tags"] = headers_lower[candidate]
            break
    if "content" not in field_map:
        for k in rows[0].keys():
            v = str(rows[0].get(k, ""))
            if v and len(v) > 10:
                field_map["content"] = k
                break
    if "content" not in field_map:
        return entries
    for row in rows:
        content = str(row.get(field_map["content"], "")).strip()
        if not content or len(content) < 3:
            continue
        date_val = None
        if "date" in field_map:
            raw_date = str(row.get(field_map["date"], "")).strip()
            if raw_date:
                for fmt in ["%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
                            "%Y/%m/%d", "%Y年%m月%d日", "%m/%d/%Y", "%d/%m/%Y"]:
                    try:
                        date_val = datetime.strptime(raw_date[:19], fmt[:min(len(raw_date.strip()[:19]), len(fmt))])
                    except ValueError:
                        continue
                    break
        tags_val = str(row.get(field_map.get("tags", ""), "")).strip() if "tags" in field_map else ""
        entries.append({"content": content, "date": date_val, "tags": tags_val, "mood": ""})
    return entries

def _parse_markdown_format(raw: str) -> list:
    entries = []
    pattern = re.compile(
        r'(?:^|\n)(#{1,4})\s*(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})'
        r'(?:\s+[\|:(]\s*(\d{1,2}):(\d{1,2})|\s+(\d{1,2}):(\d{1,2}))?'
        r'[ \t]*$',
        re.MULTILINE
    )
    matches = list(pattern.finditer(raw))
    for i, m in enumerate(matches):
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(raw)
        content = raw[start:end].strip()
        content = re.sub(r'^#{1,4}\s+\d{4}[-/.]\d{1,2}[-/.]\d{1,2}.*$', '', content, flags=re.MULTILINE).strip()
        content = re.sub(r'^\s*---+\s*$', '', content, flags=re.MULTILINE).strip()
        content = re.sub(r'^\s*[*_]{3,}\s*$', '', content, flags=re.MULTILINE).strip()
        if not content or len(content) < 3:
            continue
        try:
            year, month, day = int(m.group(2)), int(m.group(3)), int(m.group(4))
            hour = int(m.group(5)) if m.group(5) else (int(m.group(7)) if m.group(7) else 21)
            minute = int(m.group(6)) if m.group(6) else (int(m.group(8)) if m.group(8) else 0)
            dt = datetime(year, month, day, hour, minute)
        except (ValueError, IndexError):
            continue
        tag_matches = re.findall(r'#([^\s#]+)', content)
        tags_str = ",".join(tag_matches)
        entries.append({"content": content, "date": dt, "tags": tags_str, "mood": ""})
    if not entries:
        lines = raw.strip().split("\n\n")
        for block in lines:
            block = block.strip()
            if len(block) >= 10:
                entries.append({"content": block, "date": None, "tags": "", "mood": ""})
    return entries

def _parse_generic_json(raw: str) -> list:
    entries = []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return entries
    items = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
    for item in items:
        if not isinstance(item, dict):
            continue
        text = ""
        for key in ["content", "text", "body", "message", "title", "desc", "description", "note"]:
            if key in item and item[key]:
                text = str(item[key]).strip()
                break
        if not text or len(text) < 3:
            continue
        date_val = None
        for key in ["date", "time", "created_at", "createdAt", "timestamp", "datetime", "day"]:
            if key in item and item[key]:
                val = str(item[key])
                for fmt in ["%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d",
                            "%Y/%m/%d", "%Y%m%d", "%s"]:
                    try:
                        if fmt == "%s":
                            date_val = datetime.fromtimestamp(int(val))
                        else:
                            date_val = datetime.strptime(val[:19], fmt[:min(len(val[:19]), len(fmt))])
                    except (ValueError, OSError):
                        continue
                    break
                if date_val:
                    break
        tags_val = ""
        for key in ["tags", "tag", "category", "categories", "label", "labels"]:
            if key in item and item[key]:
                raw_tags = item[key]
                if isinstance(raw_tags, list):
                    tags_val = ",".join(str(t).replace("#", "").strip() for t in raw_tags if t)
                elif isinstance(raw_tags, str):
                    tags_val = raw_tags.replace("#", "").strip()
                break
        mood_val = str(item.get("mood", "") or item.get("emotion", "") or item.get("feeling", "") or "")
        entries.append({"content": text, "date": date_val, "tags": tags_val, "mood": mood_val})
    return entries

def _parse_plaintext(raw: str) -> list:
    entries = []
    blocks = re.split(r'\n\s*-+\s*\n|\n={3,}\n|\n\*{3,}\n', raw)
    sep_candidates = [r'\n(?=\d{4}[/-]\d{1,2}[/-]\d{1,2})', r'\n(?=\d{1,2}[月/]\d{1,2}[日号])']
    for pattern in sep_candidates:
        parts = re.split(pattern, raw)
        if len(parts) > 1:
            blocks = parts
            break
    for block in blocks:
        block = block.strip()
        if not block or len(block) < 5:
            continue
        date_val = None
        dm = re.match(r'^(\d{4})[/-](\d{1,2})[/-](\d{1,2})[\s:\-T]*(\d{1,2})?:?(\d{1,2})?', block)
        if dm:
            try:
                date_val = datetime(int(dm.group(1)), int(dm.group(2)), int(dm.group(3)),
                                   int(dm.group(4)) if dm.group(4) else 21,
                                   int(dm.group(5)) if dm.group(5) else 0)
                block = re.sub(r'^\d{4}[/-]\d{1,2}[/-]\d{1,2}[\s:\-\dT\d:]*\s*', '', block).strip()
            except (ValueError, IndexError):
                pass
        if len(block) < 3:
            continue
        entries.append({"content": block, "date": date_val, "tags": "", "mood": ""})
    if not entries and len(raw.strip()) >= 5:
        entries.append({"content": raw.strip(), "date": None, "tags": "", "mood": ""})
    return entries

@app.post("/diary_v2/import")
async def diary_v2_import(qike_id: str = Form(...), file: UploadFile = File(...)):
    if not qike_id:
        return {"code": -1, "msg": "缺少qike_id"}
    if not file.filename:
        return {"code": -1, "msg": "未选择文件"}
    allowed_ext = {".json", ".csv", ".txt", ".md", ".markdown", ".text"}
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in {".json", ".csv", ".txt", ".md", ".markdown", ".text"}:
        return {"code": -1, "msg": f"不支持的文件格式: {ext}，请上传 .json / .csv / .txt / .md 文件"}
    try:
        raw_bytes = await file.read()
        raw_text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            raw_text = raw_bytes.decode("gbk")
        except Exception:
            return {"code": -1, "msg": "文件编码无法识别，请使用 UTF-8 编码保存文件"}
    except Exception as e:
        return {"code": -1, "msg": f"读取文件失败: {str(e)}"}
    if len(raw_text) < 5:
        return {"code": -1, "msg": "文件内容为空或过短"}
    detected_fmt = _detect_import_format(raw_text)
    parsers = {
        "dayone": _parse_dayone_json,
        "flomo": _parse_flomo_format,
        "csv": _parse_csv_format,
        "markdown": _parse_markdown_format,
        "generic_json": _parse_generic_json,
        "plaintext": _parse_plaintext,
    }
    parser = parsers.get(detected_fmt, _parse_plaintext)
    parsed_entries = parser(raw_text)
    if not parsed_entries:
        return {"code": -1, "msg": "未能从文件中解析出日记条目，请检查文件格式是否正确"}
    with get_conn_cursor() as (conn, cursor):
        imported_ids = []
        skipped_count = 0
        now_base = int(time.time())
        parsed_entries.sort(key=lambda x: x["date"] or datetime.max, reverse=True)
        for idx, entry in enumerate(parsed_entries):
            content = entry["content"].strip()
            if len(content) < 3:
                skipped_count += 1
                continue
            diary_id = f"DVIMP{now_base}{idx}{random.randint(100,999)}"
            encrypted = diary_encrypt(content)
            word_count = len(content)
            entry_date = entry.get("date") or datetime.now()
            tags = entry.get("tags", "") or ""
            mood = entry.get("mood", "") or ""
            cursor.execute("""
                INSERT INTO diaries_v2 (diary_id, qike_id, content_encrypted, mood, tags,
                    word_count, has_image, image_url, ai_analyzed, created_at)
                VALUES (%s,%s,%s,%s,%s,%s,0,'',0,%s)
            """, (diary_id, qike_id, encrypted, mood, tags, word_count, entry_date))
            imported_ids.append(diary_id)
        conn.commit()
    total_parsed = len(parsed_entries)
    success_count = len(imported_ids)
    for did in imported_ids:
        threading.Thread(target=_analyze_diary_async, args=(did, qike_id), daemon=True).start()

    format_names = {
        "dayone": "Day One JSON",
        "flomo": "Flomo/闪念胶囊",
        "csv": "CSV表格",
        "markdown": "Markdown日记",
        "generic_json": "通用JSON",
        "plaintext": "纯文本",
    }
    return {
        "code": 0,
        "msg": f"导入成功！共解析 {total_parsed} 条，成功导入 {success_count} 条（跳过 {skipped_count} 条）",
        "data": {
            "detected_format": detected_fmt,
            "format_name": format_names.get(detected_fmt, "未知"),
            "total_parsed": total_parsed,
            "imported_count": success_count,
            "skipped_count": skipped_count,
            "imported_ids": imported_ids[:20],
            "ai_analysis_queued": True
        }
    }


@app.get("/life_system/status")
def life_system_status(qike_id: str = ""):
    if not qike_id:
        return {"code": -1, "msg": "缺少qike_id"}
    with get_conn_cursor() as (conn, cursor):
        cursor.execute("""SELECT total_diaries, analyzed_diaries, current_stage, progress_value,
                          unlocked_dimensions, last_diary_at, distilled_profile
                          FROM life_system_progress WHERE qike_id=%s""", (qike_id,))
        row = cursor.fetchone()

        cursor.execute("SELECT points FROM user WHERE qike_id=%s", (qike_id,))
        pts_row = cursor.fetchone()

        config = _get_life_system_config()
        stages = config.get("stages", [])
        subsystems = config.get("subsystems", [])
        max_progress = config.get("max_progress", 100)

        available_points = float(pts_row[0]) if pts_row and pts_row[0] else 0.0

        if not row:
            first_stage = stages[0] if stages else {}
            return {
                "code": 0,
                "data": {
                    "total_diaries": 0, "analyzed_diaries": 0,
                    "current_stage": first_stage.get("key", "not_entered"),
                    "current_stage_name": first_stage.get("name", "未入江湖"),
                    "current_stage_icon": first_stage.get("icon", "🌑"),
                    "current_stage_desc": first_stage.get("desc", ""),
                    "progress_value": 0, "max_progress": max_progress,
                    "unlocked_dimensions": [], "unlocked_subsystems": [],
                    "stage_percent": 0, "available_points": available_points,
                    "last_diary_at": "", "distilled_profile": "",
                    "stages": [{"key": s.get("key"), "name": s.get("name"), "icon": s.get("icon"),
                               "threshold": s.get("threshold"), "desc": s.get("desc")} for s in stages]
                }
            }

        total_diaries, analyzed_diaries, current_stage_key, progress_val, unlocked_dims_json, last_diary_at, distilled_profile = row
        unlocked = json.loads(unlocked_dims_json) if unlocked_dims_json else []
        progress_val = float(progress_val)

        stage_info = None
        next_stage_info = None
        for i, s in enumerate(stages):
            if s.get("key") == current_stage_key:
                stage_info = s
                if i + 1 < len(stages):
                    next_stage_info = stages[i + 1]
                break

        prev_threshold = 0
        for i, s in enumerate(stages):
            if s.get("key") == current_stage_key:
                if i > 0:
                    prev_threshold = float(stages[i-1].get("threshold", 0))
                break

        next_threshold = float(next_stage_info.get("threshold", max_progress)) if next_stage_info else float(max_progress)
        stage_range = next_threshold - prev_threshold
        stage_progress = ((progress_val - prev_threshold) / stage_range * 100) if stage_range > 0 else 100
        stage_progress = max(0, min(100, stage_progress))

        unlocked_subsystems = []
        for sub in subsystems:
            if progress_val >= float(sub.get("unlock_threshold", 0)):
                unlocked_subsystems.append({
                    "key": sub.get("key"),
                    "name": sub.get("name"),
                    "alias": sub.get("alias"),
                    "icon": sub.get("icon"),
                    "desc": sub.get("desc")
                })

        return {
            "code": 0,
            "data": {
                "total_diaries": int(total_diaries),
                "analyzed_diaries": int(analyzed_diaries),
                "current_stage": current_stage_key,
                "current_stage_name": stage_info.get("name", "未知") if stage_info else "未知",
                "current_stage_icon": stage_info.get("icon", "?") if stage_info else "?",
                "current_stage_desc": stage_info.get("desc", "") if stage_info else "",
                "progress_value": progress_val,
                "max_progress": float(max_progress),
                "unlocked_dimensions": unlocked,
                "unlocked_subsystems": unlocked_subsystems,
                "available_points": available_points,
                "distilled_profile": distilled_profile or "",
                "last_diary_at": last_diary_at.strftime("%Y-%m-%d %H:%M") if isinstance(last_diary_at, datetime) else str(last_diary_at) if last_diary_at else "",
                "stage_percent": round(stage_progress, 1),
                "next_stage_name": next_stage_info.get("name") if next_stage_info else None,
                "next_stage_threshold": next_threshold if next_stage_info else None,
                "stages": [{"key": s.get("key"), "name": s.get("name"), "icon": s.get("icon"),
                           "threshold": s.get("threshold"), "desc": s.get("desc")} for s in stages]
            }
        }


class LifeSystemCategoryForm(BaseModel):
    qike_id: str = ""

@app.post("/life_system/diaries_by_category")
def life_system_diaries_by_category(form: LifeSystemCategoryForm):
    if not form.qike_id:
        return {"code": -1, "msg": "缺少qike_id"}
    with get_conn_cursor() as (conn, cursor):

        cursor.execute("""
            SELECT a.category, COUNT(*) as cnt, AVG(a.sentiment_score) as avg_sentiment
            FROM diaries_v2 d JOIN diary_ai_analysis a ON d.diary_id = a.diary_id
            WHERE d.qike_id=%s AND d.is_deleted=0 AND d.ai_analyzed=2
            GROUP BY a.category ORDER BY cnt DESC
        """, (form.qike_id,))
        category_rows = cursor.fetchall()

        categories = []
        for cat_row in category_rows:
            cat_name = cat_row[0] or "未分类"

            cursor.execute("""
                SELECT d.diary_id, d.content_encrypted, d.created_at, d.word_count,
                       d.ai_analyzed, a.category, a.summary, a.sentiment_score,
                       a.keywords, a.insight, a.sub_categories
                FROM diaries_v2 d LEFT JOIN diary_ai_analysis a ON d.diary_id = a.diary_id
                WHERE d.qike_id=%s AND d.is_deleted=0 AND a.category=%s AND d.ai_analyzed=2
                ORDER BY d.created_at DESC LIMIT 10
            """, (form.qike_id, cat_name))

            diary_list = []
            for row in cursor.fetchall():
                ai_status = "done" if row[4] == 2 else ("analyzing" if row[4] == 1 else ("pending" if row[4] == 0 else "failed"))
                diary_list.append({
                    "diary_id": row[0],
                    "content": diary_decrypt(row[1])[:100] + "..." if len(diary_decrypt(row[1])) > 100 else diary_decrypt(row[1]),
                    "created_at": str(row[2]),
                    "word_count": int(row[3] or 0),
                    "ai_status": ai_status,
                    "ai_category": row[5],
                    "ai_summary": row[6],
                    "ai_sentiment_score": round(float(row[7]), 2) if row[7] else 0,
                    "keywords": (row[8] or "").split(",") if row[8] else [],
                    "insight": row[9],
                    "sub_categories": (row[10] or "").split(",") if row[10] else []
                })

            categories.append({
                "category": cat_name,
                "count": int(cat_row[1]),
                "avg_sentiment": round(float(cat_row[2]), 2) if cat_row[2] else 0,
                "diaries": diary_list
            })
        return {"code": 0, "categories": categories}


@app.get("/life_system/config")
def life_system_config():
    config = _get_life_system_config()
    stages = config.get("stages", [])
    dimensions = config.get("dimensions", [])
    max_progress = config.get("max_progress", 100)
    
    return {
        "code": 0,
        "data": {
            "stages": [{
                "key": s.get("key"),
                "name": s.get("name"),
                "icon": s.get("icon"),
                "threshold": s.get("threshold"),
                "desc": s.get("desc"),
                "detail_desc": s.get("detail_desc", ""),
                "encouragement": s.get("encouragement", ""),
                "milestone_hint": s.get("milestone_hint", "")
            } for s in stages],
            "dimensions": [{
                "key": d.get("key"),
                "name": d.get("name"),
                "icon": d.get("icon"),
                "desc": d.get("desc", "")
            } for d in dimensions],
            "max_progress": max_progress,
            "update_notes": config.get("update_notes", "")
        }
    }


@app.get("/life_system/dimension_desc")
def life_system_dimension_desc():
    config = _get_life_system_config()
    dimensions = config.get("dimensions", [])
    
    return {
        "code": 0,
        "data": {
            "dimensions": [{
                "key": d.get("key"),
                "name": d.get("name"),
                "icon": d.get("icon"),
                "desc": d.get("desc", "")
            } for d in dimensions]
        }
    }


@app.get("/life_system/advice")
def life_system_advice(qike_id: str = ""):
    if not qike_id:
        return {"code": -1, "msg": "缺少qike_id"}

    with get_conn_cursor() as (conn, cursor):

        cursor.execute("""SELECT total_diaries, analyzed_diaries, current_stage,
                          progress_value, unlocked_dimensions, distilled_profile
                          FROM life_system_progress WHERE qike_id=%s""", (qike_id,))
        row = cursor.fetchone()

        if not row:
            return {"code": -1, "msg": "暂无数据，请先写几篇日记"}

        total_diaries, analyzed_diaries, current_stage, progress_val, unlocked_dims, distilled = row

        cursor.execute("SELECT points FROM user WHERE qike_id=%s", (qike_id,))
        pts_row = cursor.fetchone()
        available_points = float(pts_row[0]) if pts_row and pts_row[0] else 0.0

        cursor.execute("""
            SELECT a.category, d.content_encrypted, a.sentiment_score
            FROM diary_ai_analysis a
            JOIN diaries_v2 d ON a.diary_id = d.diary_id
            WHERE a.qike_id=%s AND d.is_deleted=0
            ORDER BY a.created_at DESC LIMIT 5
        """, (qike_id,))
        recent_rows = cursor.fetchall()

        config = _get_life_system_config()
        stages = config.get("stages", [])
        subsystems = config.get("subsystems", [])
        stage_info = next((s for s in stages if s.get("key") == current_stage), stages[0] if stages else {})

        unlocked_subsystem_names = []
        for sub in subsystems:
            if float(progress_val) >= float(sub.get("unlock_threshold", 0)):
                unlocked_subsystem_names.append(sub.get("name", ""))

        recent_topics = [r[0] for r in recent_rows if r[0]]
        recent_sentiments = [float(r[2]) for r in recent_rows if r[2] is not None]

        prompt_template = _load_ai_prompt("life_system.txt")
        if not prompt_template:
            return {"code": 0, "data": {
                "stage_tip": stage_info.get("encouragement", "继续加油"),
                "insight": "",
                "available_points": available_points,
                "todolist": []
            }}

        dims_list = json.loads(unlocked_dims) if unlocked_dims else []
        user_input = prompt_template.replace("{current_stage}", stage_info.get("name", current_stage))
        user_input = user_input.replace("{stage_desc}", stage_info.get("desc", ""))
        user_input = user_input.replace("{progress_value}", str(progress_val))
        user_input = user_input.replace("{max_progress}", str(config.get("max_progress", 100)))
        user_input = user_input.replace("{total_diaries}", str(total_diaries))
        user_input = user_input.replace("{analyzed_diaries}", str(analyzed_diaries))
        user_input = user_input.replace("{unlocked_subsystems}", "、".join(unlocked_subsystem_names) if unlocked_subsystem_names else "暂无")
        user_input = user_input.replace("{distilled_profile}", distilled if distilled else "暂无画像数据")
        user_input = user_input.replace("{recent_topics}", "、".join(recent_topics[-3:]) if recent_topics else "暂无")
        user_input = user_input.replace("{recent_sentiments}", str(sum(recent_sentiments)/len(recent_sentiments)) if recent_sentiments else "暂无")
        user_input = user_input.replace("{unlocked_dimensions}", "、".join(dims_list) if dims_list else "暂无")

        result = _call_ai(user_input, "请根据以上信息生成建议和机缘")
        if not result.get("success"):
            return {"code": 0, "data": {
                "stage_tip": stage_info.get("encouragement", "继续加油"),
                "insight": "",
                "available_points": available_points,
                "todolist": []
            }}

        import re as _re
        text = result["text"].strip()
        if text.startswith("```"):
            text = _re.sub(r'^```(?:json)?\s*', '', text)
            text = _re.sub(r'\s*```$', '', text)

        try:
            advice_data = json.loads(text)
        except Exception:
            advice_data = {
                "stage_tip": stage_info.get("encouragement", ""),
                "insight": text[:80],
                "todolist": []
            }

        todolist = advice_data.get("todolist", [])
        guidance_reward_range = config.get("guidance_reward_range", [1, 3])

        try:
            cursor.execute("DELETE FROM guidance_records WHERE qike_id=%s AND status='active'", (qike_id,))
            for item in todolist:
                gid = item.get("id", f"G{int(time.time())}{random.randint(100,999)}")
                cursor.execute("""
                    INSERT INTO guidance_records (guidance_id, qike_id, title, description, dimension, priority, reward_points, status)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,'active')
                """, (gid, qike_id, item.get("title", ""), item.get("description", ""),
                      item.get("dimension", ""), item.get("priority", "low"), int(item.get("reward_points", 1))))
            conn.commit()
        except Exception as e:
            print(f"[guidance写入异常] {e}")

        advice_data["available_points"] = available_points
        return {"code": 0, "data": advice_data}


class GuidanceCompleteForm(BaseModel):
    qike_id: str = ""
    guidance_id: str = ""

@app.post("/life_system/guidance/complete")
def guidance_complete(form: GuidanceCompleteForm):
    if not form.qike_id or not form.guidance_id:
        return {"code": -1, "msg": "缺少qike_id或guidance_id"}

    with get_conn_cursor() as (conn, cursor):

        cursor.execute("""
            SELECT id, reward_points, status, title FROM guidance_records
            WHERE guidance_id=%s AND qike_id=%s
        """, (form.guidance_id, form.qike_id))
        row = cursor.fetchone()
        if not row:
            return {"code": -1, "msg": "机缘不存在"}
        if row[2] == "completed":
            return {"code": -1, "msg": "该机缘已完成"}

        reward_points = int(row[1]) if row[1] else 1
        guidance_title = row[3] or "完成机缘"

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute("""
            UPDATE guidance_records SET status='completed', completed_at=%s
            WHERE guidance_id=%s AND qike_id=%s
        """, (now_str, form.guidance_id, form.qike_id))

        result = _award_points(conn, cursor, form.qike_id, "guidance_reward",
                               override_points=reward_points,
                               description=f"机缘完成：{guidance_title}")

        conn.commit()

        total_pts = result.get("balance", 0)
        return {
            "code": 0,
            "msg": f"机缘完成，获得{reward_points}积分",
            "data": {
                "reward_points": reward_points,
                "total_points": total_pts,
                "message": f"「{guidance_title}」已完成，+{reward_points}积分"
            }
        }


@app.get("/life_system/profile")
def life_system_profile(qike_id: str = ""):
    if not qike_id:
        return {"code": -1, "msg": "缺少qike_id"}

    with get_conn_cursor() as (conn, cursor):
        cursor.execute("""SELECT distilled_profile, current_stage, progress_value
                          FROM life_system_progress WHERE qike_id=%s""", (qike_id,))
        row = cursor.fetchone()

        cursor.execute("""
            SELECT a.category, a.keywords FROM diary_ai_analysis a
            JOIN diaries_v2 d ON a.diary_id = d.diary_id
            WHERE a.qike_id=%s AND d.is_deleted=0
            ORDER BY a.created_at DESC LIMIT 20
        """, (qike_id,))
        analysis_rows = cursor.fetchall()

        config = _get_life_system_config()
        stages = config.get("stages", [])
        current_stage_key = row[1] if row else "not_entered"
        stage_info = next((s for s in stages if s.get("key") == current_stage_key), {})

        profile_raw = row[0] if row and row[0] else ""
        profiles = [p.strip() for p in profile_raw.split("|") if p.strip()] if profile_raw else []

        profile_summary = profiles[-1] if profiles else ""

        all_keywords = []
        for arow in analysis_rows:
            if arow[1]:
                all_keywords.extend([k.strip() for k in arow[1].split(",") if k.strip()])
        keyword_freq = {}
        for kw in all_keywords:
            keyword_freq[kw] = keyword_freq.get(kw, 0) + 1
        sorted_traits = sorted(keyword_freq.items(), key=lambda x: -x[1])[:10]
        traits = [{"keyword": k, "count": c} for k, c in sorted_traits]

        category_freq = {}
        for arow in analysis_rows:
            cat = arow[0] or "未分类"
            category_freq[cat] = category_freq.get(cat, 0) + 1

        growth_threads = [{"category": c, "count": n} for c, n in sorted(category_freq.items(), key=lambda x: -x[1])]

        return {
            "code": 0,
            "data": {
                "profile_summary": profile_summary,
                "profile_history": profiles[-10:],
                "current_stage": stage_info.get("name", "未入江湖"),
                "progress_value": float(row[2]) if row else 0,
                "traits": traits,
                "growth_threads": growth_threads
            }
        }


@app.get("/diary/ai_questions")
def diary_ai_questions(qike_id: str = ""):
    if not qike_id:
        return {"code": -1, "msg": "缺少qike_id"}

    question_bank = _get_question_bank()
    categories = question_bank.get("categories", {})

    available_categories = list(categories.keys())
    if not available_categories:
        return {"code": -1, "msg": "问题库为空"}

    sample_questions = []
    for cat_key in available_categories:
        qs = categories[cat_key].get("questions", [])
        if qs:
            sample_questions.extend(random.sample(qs, min(2, len(qs))))

    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT mood FROM diaries_v2 WHERE qike_id=%s AND is_deleted=0
                ORDER BY created_at DESC LIMIT 3
            """, (qike_id,))
            recent_moods = [row[0] for row in cursor.fetchall() if row[0]]

            cursor.execute("""
                SELECT da.category FROM diary_ai_analysis da
                JOIN diaries_v2 d ON da.diary_id = d.diary_id
                WHERE d.qike_id=%s AND d.is_deleted=0
                ORDER BY da.created_at DESC LIMIT 5
            """, (qike_id,))
            recent_topics = [row[0] for row in cursor.fetchall() if row[0]]

            cursor.execute("""
                SELECT current_stage, unlocked_dimensions, distilled_profile
                FROM life_system_progress WHERE qike_id=%s
            """, (qike_id,))
            progress_row = cursor.fetchone()
            life_stage = progress_row[0] if progress_row else "not_entered"
            unlocked = json.loads(progress_row[1]) if progress_row and progress_row[1] else []
            distilled = progress_row[2] if progress_row and progress_row[2] else ""

            config = _get_life_system_config()
            subsystems = config.get("subsystems", [])
            stages = config.get("stages", [])
            progress_val = 0
            if progress_row:
                cursor.execute("SELECT progress_value FROM life_system_progress WHERE qike_id=%s", (qike_id,))
                pv_row = cursor.fetchone()
                progress_val = float(pv_row[0]) if pv_row and pv_row[0] else 0

            unlocked_sub_names = []
            for sub in subsystems:
                if progress_val >= float(sub.get("unlock_threshold", 0)):
                    unlocked_sub_names.append(sub.get("name", ""))
    except Exception as e:
        print(f"[ai_questions获取用户状态失败] {e}")
        recent_moods = []
        recent_topics = []
        life_stage = "not_entered"
        unlocked = []
        distilled = ""
        unlocked_sub_names = []

    ai_prompt_template = _load_ai_prompt("diary_question.txt")
    if not ai_prompt_template:
        return {"code": -1, "msg": "AI提问模板加载失败"}

    sample_qs_str = "\n".join([f"- {q}" for q in random.sample(sample_questions, min(5, len(sample_questions)))])

    ai_prompt = ai_prompt_template.replace(
        "{recent_mood}", "、".join(recent_moods[-3:]) if recent_moods else "未知"
    ).replace(
        "{recent_topics}", "、".join(recent_topics[-5:]) if recent_topics else "未知"
    ).replace(
        "{life_stage}", life_stage
    ).replace(
        "{unlocked_subsystems}", "、".join(unlocked_sub_names) if unlocked_sub_names else "暂无"
    ).replace(
        "{distilled_profile}", distilled if distilled else "暂无画像数据"
    ).replace(
        "{answered_questions}", "无（首次提问）"
    ).replace(
        "{question_samples}", sample_qs_str
    )

    ai_result = _call_ai(ai_prompt, "请生成3个引导问题")
    if not ai_result.get("success"):
        fallback = []
        for cat_key in available_categories[:3]:
            qs = categories[cat_key].get("questions", [])
            if qs:
                fallback.append({
                    "id": f"q_fb_{random.randint(100,999)}",
                    "question": random.choice(qs),
                    "category": cat_key,
                    "source": "bank"
                })
        return {"code": 0, "data": {"questions": fallback, "has_more": True}}

    import re as _re
    text = ai_result.get("text", "").strip()
    if text.startswith("```"):
        text = _re.sub(r'^```(?:json)?\s*', '', text)
        text = _re.sub(r'\s*```$', '', text)

    try:
        ai_data = json.loads(text)
        questions = ai_data.get("questions", [])
    except Exception:
        questions = [{
            "id": "q_ai_001",
            "question": text[:60] if len(text) > 5 else "今天过得怎么样？",
            "category": "self",
            "source": "ai"
        }]

    return {"code": 0, "data": {"questions": questions, "has_more": True}}


@app.get("/diary_v2/question_categories")
def diary_v2_question_categories():
    question_bank = _get_question_bank()
    categories = question_bank.get("categories", {})
    
    return {
        "code": 0,
        "data": {
            "categories": [{
                "key": key,
                "name": cat.get("name", ""),
                "icon": cat.get("icon", ""),
                "question_count": len(cat.get("questions", []))
            } for key, cat in categories.items()]
        }
    }


# ====================== 通知推送系统 ======================

class NotificationUnreadForm(BaseModel):
    qike_id: str = ""

class NotificationListForm(BaseModel):
    qike_id: str = ""
    msg_type: str = ""
    page: int = 1
    page_size: int = 20

class NotificationReadForm(BaseModel):
    qike_id: str = ""
    notify_id: int = 0

class NotificationDeleteForm(BaseModel):
    qike_id: str = ""
    notify_id: int = 0

class AdminSendNotificationForm(BaseModel):
    qike_id: str = ""
    msg_type: str = "system_notify"
    title: str = ""
    content: str = ""

class HandleItemForm(BaseModel):
    item_type: str = ""
    item_id: int = 0
    qike_id: str = ""
    reply_content: str = ""
    push_notification: bool = True

_MSG_TYPE_MAP = {
    "system_notify": ("🔔", "系统通知"),
    "harbor_reply": ("💬", "港湾回复"),
    "activity_notice": ("📅", "活动通知"),
    "beta_notice": ("🧪", "内测通知"),
    "points_change": ("💰", "积分变动"),
    "member_notice": ("👑", "会员通知"),
    "report_result": ("📋", "举报结果"),
    "volunteer_result": ("🙋", "志愿者审核"),
    "feedback_reply": ("💡", "共创反馈"),
    "other": ("📌", "其他"),
}

@app.post("/get_notification_unread_count")
def get_notification_unread_count(form: NotificationUnreadForm):
    if not form.qike_id:
        return {"code": -1, "msg": "缺少qike_id"}
    with get_conn_cursor() as (conn, cursor):
        cursor.execute("SELECT COUNT(*) FROM notification WHERE qike_id=%s AND is_read=0", (form.qike_id,))
        row = cursor.fetchone()
        return {"code": 0, "unread_count": row[0] if row else 0}

@app.post("/get_unread_count")
def get_unread_count(form: NotificationUnreadForm):
    return get_notification_unread_count(form)

@app.post("/get_notifications")
def get_notifications(form: NotificationListForm):
    if not form.qike_id:
        return {"code": -1, "msg": "缺少qike_id"}
    with get_conn_cursor() as (conn, cursor):
        where = "WHERE qike_id=%s"
        params = [form.qike_id]
        if form.msg_type:
            where += " AND msg_type=%s"
            params.append(form.msg_type)
        cursor.execute(f"SELECT COUNT(*) FROM notification {where}", params)
        total = cursor.fetchone()[0]
        offset = (form.page - 1) * form.page_size
        params_ext = tuple(params + [form.page_size, offset])
        cursor.execute(f"""
            SELECT id, notify_id, msg_type, title, text_content, is_read,
                   related_id, created_at FROM notification {where}
            ORDER BY created_at DESC LIMIT %s OFFSET %s
        """, params_ext)
        rows = cursor.fetchall()
        notifications = []
        for r in rows:
            icon, name = _MSG_TYPE_MAP.get(r[2], ("📌", "其他"))
            notifications.append({
                "notify_id": r[1],
                "msg_type": r[2],
                "type_icon": icon,
                "type_name": name,
                "title": r[3],
                "content": r[4] or "",
                "is_read": bool(r[5]),
                "related_id": r[6] or "",
                "created_at": r[7].strftime("%Y-%m-%d %H:%M:%S") if isinstance(r[7], datetime) else str(r[7])
            })
        return {"code": 0, "notifications": notifications, "total": total, "page": form.page,
                "has_more": (form.page * form.page_size) < total}

@app.post("/mark_notification_read")
def mark_notification_read(form: NotificationReadForm):
    if not form.qike_id or not form.notify_id:
        return {"code": -1, "msg": "参数不完整"}
    with get_conn_cursor() as (conn, cursor):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute(
            "UPDATE notification SET is_read=1, read_at=%s WHERE id=%s AND qike_id=%s",
            (now, form.notify_id, form.qike_id))
        conn.commit()
        return {"code": 0, "msg": "已标记为已读"}

@app.post("/mark_all_notifications_read")
def mark_all_notifications_read(form: NotificationUnreadForm):
    if not form.qike_id:
        return {"code": -1, "msg": "缺少qike_id"}
    with get_conn_cursor() as (conn, cursor):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute(
            "UPDATE notification SET is_read=1, read_at=%s WHERE qike_id=%s AND is_read=0",
            (now, form.qike_id))
        marked = cursor.rowcount
        conn.commit()
        return {"code": 0, "msg": "已全部标记为已读", "marked_count": marked}

@app.post("/delete_notification")
def delete_notification(form: NotificationDeleteForm):
    if not form.qike_id or not form.notify_id:
        return {"code": -1, "msg": "参数不完整"}
    with get_conn_cursor() as (conn, cursor):
        cursor.execute("DELETE FROM notification WHERE id=%s AND qike_id=%s",
                       (form.notify_id, form.qike_id))
        conn.commit()
        return {"code": 0, "msg": "删除成功"}

@app.post("/admin/send_notification")
def admin_send_notification(request: Request, form: AdminSendNotificationForm):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return {"code": -1, "msg": "未登录"}
    if not form.qike_id or not form.title:
        return {"code": -1, "msg": "接收用户和标题不能为空"}
    with get_conn_cursor() as (conn, cursor):
        notify_id = f"NOTIFY_{int(time.time())}{random.randint(1000,9999)}"
        cursor.execute("""
            INSERT INTO notification (notify_id, qike_id, from_type, msg_type, title, text_content)
            VALUES (%s,%s,'admin',%s,%s,%s)
        """, (notify_id, form.qike_id, form.msg_type, form.title, form.content))
        conn.commit()
        return {"code": 0, "msg": "通知已发送", "data": {"notify_id": notify_id}}

@app.post("/admin/handle_item")
def admin_handle_item(request: Request, form: HandleItemForm):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return {"code": -1, "msg": "未登录"}
    if not form.item_type or not form.qike_id:
        return {"code": -1, "msg": "参数不完整"}
    with get_conn_cursor() as (conn, cursor):
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        msg_type_map = {
            "report": ("report_result", "举报处理结果"),
            "volunteer": ("volunteer_result", "志愿者审核结果"),
            "feedback": ("feedback_reply", "共创反馈回复")
        }
        msg_type, title_prefix = msg_type_map.get(form.item_type, ("other", "处理结果"))
        try:
            if form.item_type == "report":
                cursor.execute("UPDATE reports SET status='resolved' WHERE report_id=%s", (form.item_id,))
                conn.commit()
            elif form.item_type == "volunteer":
                cursor.execute("UPDATE volunteer_applications SET status='approved' WHERE application_id=%s", (form.item_id,))
                conn.commit()
            elif form.item_type == "feedback":
                cursor.execute("UPDATE co_create_feedback SET status='replied' WHERE feedback_id=%s", (form.item_id,))
                conn.commit()
        except Exception as e:
            pass
        if form.push_notification and form.reply_content:
            notify_id = f"NOTIFY_{int(time.time())}{random.randint(1000,9999)}"
            title = f"{title_prefix}：{form.reply_content[:30]}{'...' if len(form.reply_content) > 30 else ''}"
            cursor.execute("""
                INSERT INTO notification (notify_id, qike_id, from_type, msg_type, title, text_content)
                VALUES (%s,%s,'admin',%s,%s,%s)
            """, (notify_id, form.qike_id, msg_type, title, form.reply_content))
            conn.commit()
        return {"code": 0, "msg": "处理完成"}

@app.get("/admin/notifications")
def admin_notifications(request: Request, page: int = 1):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return RedirectResponse(url="/admin/login")
    with get_conn_cursor() as (conn, cursor):
        cursor.execute("SELECT COUNT(*) FROM notification")
        total_count = cursor.fetchone()[0]
        offset = (page - 1) * 20
        cursor.execute("""
            SELECT n.id, n.notify_id, n.qike_id, n.msg_type, n.title, n.text_content,
                   n.is_read, n.created_at, u.nickname
            FROM notification n LEFT JOIN user u ON n.qike_id=u.qike_id
            ORDER BY n.created_at DESC LIMIT %s OFFSET %s
        """, (20, offset))
        rows = cursor.fetchall()
        items = []
        for r in rows:
            icon, name = _MSG_TYPE_MAP.get(r[3], ("📌", "其他"))
            items.append({
                "cols": [r[0], r[8] or r[2], f"{icon} {name}", r[4],
                         (r[5] or "")[:40], "✅已读" if r[6] else "🔴未读",
                         r[7].strftime("%m-%d %H:%M") if isinstance(r[7], datetime) else str(r[7])]
            })
        template = template_env.get_template("notifications.html")
        html_content = template.render(
            request=request, page_title="通知推送管理", active_page="notifications",
            items=items, total_count=total_count
        )
        return Response(content=html_content, media_type="text/html")


@app.get("/admin/search_users")
def admin_search_users(request: Request, q: str = ""):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return {"users": []}
    if not q or len(q) < 1:
        return {"users": []}
    with get_conn_cursor() as (conn, cursor):
        cursor.execute("""
            SELECT qike_id, nickname, email FROM user
            WHERE qike_id LIKE %s OR nickname LIKE %s OR email LIKE %s
            LIMIT 10
        """, (f"%{q}%", f"%{q}%", f"%{q}%"))
        rows = cursor.fetchall()
        return {"users": [{"qike_id": r[0], "nickname": r[1], "email": r[2]} for r in rows]}


# ====================== 后台：日记管理 ======================

@app.get("/admin/diaries_v2")
def admin_diaries_v2(request: Request, page: int = 1, qike_filter: str = ""):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return RedirectResponse(url="/admin/login")

    with get_conn_cursor() as (conn, cursor):
        offset = (page - 1) * 20

        where_parts = ["d.is_deleted=0"]
        params = []
        if qike_filter:
            where_parts.append("d.qike_id LIKE %s")
            params.append(f"%{qike_filter}%")
        where = "WHERE " + " AND ".join(where_parts)

        cursor.execute(f"""
            SELECT d.id, d.diary_id, d.qike_id, d.content_encrypted, d.mood, d.tags,
                   d.word_count, d.has_image, d.ai_analyzed, d.created_at,
                   u.nickname, a.category, a.sentiment, a.summary
            FROM diaries_v2 d
            LEFT JOIN user u ON d.qike_id = u.qike_id
            LEFT JOIN diary_ai_analysis a ON d.diary_id = a.diary_id
            {where}
            ORDER BY d.created_at DESC LIMIT 20 OFFSET %s
        """, (*params, offset))

        rows = cursor.fetchall()

        cursor.execute(f"SELECT COUNT(*) FROM diaries_v2 d {where}", tuple(params))
        total = cursor.fetchone()[0]

        cursor.execute("""
            SELECT COUNT(*) FROM diaries_v2 WHERE ai_analyzed=0 AND is_deleted=0
        """)
        pending_ai = cursor.fetchone()[0]

        cursor.execute("""
            SELECT COUNT(DISTINCT qike_id) FROM diaries_v2 WHERE is_deleted=0
        """)
        active_users = cursor.fetchone()[0]


        items = []
        for r in rows:
            content_preview = "🔒 已加密" if r[3] else "[空]"
            ai_badge = {
                0: '<span class="badge-status badge-pending">待分析</span>',
                1: '<span class="badge-status badge-pending">分析中</span>',
                2: '<span class="badge-status badge-read">已完成</span>',
                3: '<span class="badge-status badge-rejected">失败</span>'
            }.get(r[8], '<span class="badge-status">未知</span>')

            items.append({
                "cols": [r[0], r[1], r[11] or r[2], content_preview, r[4] or "-", r[5] or "-",
                         r[6], ai_badge, r[9]]
            })

        template = template_env.get_template("list_page.html")
        html_content = template.render(
            request=request,
            page_title="人生系统日记管理",
            active_page="diaries_v2",
            stats=[
                {"label": "总日记", "value": total},
                {"label": "活跃用户", "value": active_users},
                {"label": "待AI分析", "value": pending_ai}
            ],
            columns=["ID", "日记ID", "用户", "内容预览", "心情", "标签", "字数", "AI状态", "时间"],
            items=items,
            back_url="/admin",
            extra_html=f'''
    <div style="margin-bottom:15px;padding:10px;background:#f8f9fa;border-radius:8px">
      <form method="GET" style="display:flex;gap:8px;align-items:center">
        <input type="text" name="qike_filter" value="{qike_filter}" placeholder="按柒客ID筛选" style="padding:6px 12px;border:1px solid #ddd;border-radius:4px">
        <button type="submit" style="padding:6px 16px;background:#667eea;color:#fff;border:none;border-radius:4px;cursor:pointer">筛选</button>
      </form>
    </div>
    '''
        )
        return Response(content=html_content, media_type="text/html")


@app.get("/admin/diary_detail/{diary_id}")
def admin_diary_detail(request: Request, diary_id: str):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return RedirectResponse(url="/admin/login")

    with get_conn_cursor() as (conn, cursor):
        cursor.execute("""
            SELECT d.diary_id, d.qike_id, d.mood, d.tags, d.word_count,
                   d.has_image, d.image_url, d.ai_analyzed, d.created_at, d.updated_at,
                   u.nickname, u.email,
                   a.category, a.sub_categories, a.keywords, a.sentiment, a.sentiment_score,
                   a.summary, a.insight, a.life_system_tags, a.progress_contribution, a.model_used
            FROM diaries_v2 d
            LEFT JOIN user u ON d.qike_id = u.qike_id
            LEFT JOIN diary_ai_analysis a ON d.diary_id = a.diary_id
            WHERE d.diary_id=%s AND d.is_deleted=0
        """, (diary_id,))
        row = cursor.fetchone()

        if not row:
            return Response(content="<h2>日记不存在</h2><a href='/admin/diaries_v2'>返回</a>", media_type="text/html")

        ai_html = ""
        if row[12]:
            ai_html = f'''
    <div style="margin-top:20px;padding:20px;background:#f0f7ff;border-left:4px solid #2196F3;border-radius:8px">
    <h4 style="margin-top:0;color:#1565C0">🤖 AI分析结果</h4>
    <table style="width:100%;border-collapse:collapse">
    <tr><td style="padding:6px 10px;border-bottom:1px solid #d6e4f0;font-weight:bold;width:120px">分类</td><td>{row[12] or "-"}</td></tr>
    <tr><td style="padding:6px 10px;border-bottom:1px solid #d6e4f0;font-weight:bold">子分类</td><td>{row[13] or "-"}</td></tr>
    <tr><td style="padding:6px 10px;border-bottom:1px solid #d6e4f0;font-weight:bold">关键词</td><td>{row[14] or "-"}</td></tr>
    <tr><td style="padding:6px 10px;border-bottom:1px solid #d6e4f0;font-weight:bold">情感倾向</td><td>{row[15] or "-"} ({row[16] or 0})</td></tr>
    <tr><td style="padding:6px 10px;border-bottom:1px solid #d6e4f0;font-weight:bold">摘要</td><td>{row[17] or "-"}</td></tr>
    <tr><td style="padding:6px 10px;border-bottom:1px solid #d6e4f0;font-weight:bold">深度洞见</td><td>{row[18] or "-"}</td></tr>
    <tr><td style="padding:6px 10px;border-bottom:1px solid #d6e4f0;font-weight:bold">人生维度</td><td>{row[19] or "-"}</td></tr>
    <tr><td style="padding:6px 10px;font-weight:bold">进度贡献</td><td>+{row[20] or 0}</td></tr>
    </table>
    </div>'''

        _ai_status_map = {0: ("pending", "待分析"), 1: ("pending", "分析中"), 2: ("done", "已完成"), 3: ("fail", "分析失败")}
        badge_cls, badge_text = _ai_status_map.get(row[7], ("pending", "未知"))

        html = f'''<!DOCTYPE html><html><head><meta charset="utf-8"><title>日记详情</title>
    <style>
    body{{font-family:-apple-system,sans-serif;max-width:900px;margin:20px auto;padding:0 20px;color:#333;background:#f5f5f5}}
    .header{{display:flex;justify-content:space-between;align-items:center;margin-bottom:20px}}
    .badge{{display:inline-block;padding:3px 10px;border-radius:12px;font-size:12px;color:#fff}}
    .badge-done{{background:#4caf50}}.badge-pending{{background:#ff9800}}.badge-fail{{background:#f44336}}
    .meta{{color:#666;font-size:14px;margin-bottom:16px}} .meta span{{margin-right:20px}}
    .content-box{{padding:24px;background:#fff;border-radius:12px;line-height:1.8;font-size:15px;box-shadow:0 1px 3px rgba(0,0,0,0.08)}}
    .content-locked{{padding:40px;background:#fff;border-radius:12px;text-align:center;box-shadow:0 1px 3px rgba(0,0,0,0.08)}}
    .btn-unlock{{background:linear-gradient(135deg,#667eea 0%,#764ba2 100%);color:#fff;border:none;padding:10px 28px;border-radius:8px;font-size:14px;cursor:pointer;margin-top:12px}}
    .btn-unlock:hover{{opacity:0.9}}
    .codename-input{{padding:8px 16px;border:2px solid #e8e8e8;border-radius:8px;font-size:14px;width:200px;text-align:center}}
    .codename-input:focus{{border-color:#667eea;outline:none}}
    .tag{{display:inline-block;padding:2px 8px;background:#e3f2fd;color:#1976d2;border-radius:4px;margin:2px;font-size:12px}}
    a.back{{color:#667eea;text-decoration:none;font-size:14px}}
    a.back:hover{{text-decoration:underline}}
    img{{max-width:100%;border-radius:8px;margin-top:10px}}
    .modal-overlay{{display:none;position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,0.5);z-index:1000;align-items:center;justify-content:center}}
    .modal-overlay.show{{display:flex}}
    .modal-box{{background:#fff;border-radius:16px;padding:32px;text-align:center;box-shadow:0 20px 60px rgba(0,0,0,0.3);max-width:400px;width:90%}}
    .modal-box h3{{margin:0 0 8px;color:#1a1a2e}}
    .modal-box p{{color:#888;font-size:13px;margin-bottom:20px}}
    .modal-box .error{{color:#f5222d;font-size:13px;margin-top:8px;display:none}}
    </style></head><body>
    <div class="header"><h2 style="margin:0">📔 日记详情</h2><a class="back" href="/admin/diaries_v2">← 返回列表</a></div>
    <div class="meta">
    <span>👤 {row[10] or row[1]} ({row[1]})</span>
    <span>📅 {row[8]}</span>
    <span>📝 {row[4]}字</span>
    <span>心情: {row[2] or "-"}</span>
    <span class="badge badge-{badge_cls}">{badge_text}</span>
    </div>
    <div class="content-locked" id="contentLocked">
    <div style="font-size:48px;margin-bottom:12px">🔒</div>
    <div style="font-size:16px;font-weight:600;color:#1a1a2e;margin-bottom:4px">日记内容已加密保护</div>
    <div style="font-size:13px;color:#888;margin-bottom:20px">需要管理员代号验证后才能查看</div>
    <button class="btn-unlock" onclick="showModal()">🔑 验证代号查看原文</button>
    </div>
    <div class="content-box" id="contentBox" style="display:none"></div>
    {ai_html}
    {f'<div style="margin-top:16px"><img src="{row[6]}"></div>' if row[6] else ''}
    <div class="modal-overlay" id="codenameModal">
    <div class="modal-box">
    <h3>🔐 管理员验证</h3>
    <p>请输入管理员代号以查看日记原文</p>
    <input type="text" class="codename-input" id="codenameInput" placeholder="输入代号" autocomplete="off">
    <br>
    <button class="btn-unlock" onclick="verifyCodename()" style="margin-top:16px">确认验证</button>
    <div class="error" id="codenameError"></div>
    </div>
    </div>
    <script>
    function showModal(){{document.getElementById('codenameModal').classList.add('show');document.getElementById('codenameInput').focus()}}
    function hideModal(){{document.getElementById('codenameModal').classList.remove('show');document.getElementById('codenameError').style.display='none'}}
    document.getElementById('codenameModal').addEventListener('click',function(e){{if(e.target===this)hideModal()}});
    document.getElementById('codenameInput').addEventListener('keydown',function(e){{if(e.key==='Enter')verifyCodename()}});
    async function verifyCodename(){{
        const codename=document.getElementById('codenameInput').value.trim();
        if(!codename)return;
        try{{
            const resp=await fetch('/admin/diary_decrypt',{{
                method:'POST',headers:{{'Content-Type':'application/json'}},
                body:JSON.stringify({{diary_id:'{diary_id}',codename:codename}})
            }});
            const data=await resp.json();
            if(data.code===0){{
                hideModal();
                document.getElementById('contentLocked').style.display='none';
                const box=document.getElementById('contentBox');
                box.style.display='block';
                box.innerHTML=data.data.content.replace(/\\n/g,'<br>');
            }}else{{
                const err=document.getElementById('codenameError');
                err.textContent=data.msg;err.style.display='block';
            }}
        }}catch(e){{
            const err=document.getElementById('codenameError');
            err.textContent='请求失败';err.style.display='block';
        }}
    }}
    </script></body></html>'''

        return Response(content=html, media_type="text/html")


ADMIN_CODE_NAME = "大魔王"

@app.post("/admin/diary_decrypt")
def admin_diary_decrypt(request: Request, body: dict = {}):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return {"code": -1, "msg": "未登录"}
    codename = body.get("codename", "")
    diary_id = body.get("diary_id", "")
    if codename != ADMIN_CODE_NAME:
        print(f"[安全] 代号验证失败: 输入='{codename}' IP={request.client.host}")
        return {"code": -1, "msg": "代号错误"}
    if not diary_id:
        return {"code": -1, "msg": "参数缺失"}
    with get_conn_cursor() as (conn, cursor):
        cursor.execute("SELECT content_encrypted, qike_id FROM diaries_v2 WHERE diary_id=%s AND is_deleted=0", (diary_id,))
        row = cursor.fetchone()
        if not row:
            return {"code": -1, "msg": "日记不存在"}
        content = diary_decrypt(row[0])
        print(f"[安全] 日记解密: diary={diary_id} user={row[1]} IP={request.client.host}")
        return {"code": 0, "data": {"content": content, "qike_id": row[1]}}

@app.get("/admin/life_system")
def admin_life_system(request: Request):
    if "admin_logged_in" not in request.cookies or request.cookies["admin_logged_in"] != "true":
        return RedirectResponse(url="/admin/login")

    with get_conn_cursor() as (conn, cursor):
        cursor.execute("""
            SELECT p.qike_id, u.nickname, p.total_diaries, p.analyzed_diaries,
                   p.current_stage, p.progress_value, p.last_diary_at
            FROM life_system_progress p
            LEFT JOIN user u ON p.qike_id = u.qike_id
            ORDER BY p.progress_value DESC
        """)
        rows = cursor.fetchall()

        stages_map = {s["key"]: f'{s["icon"]} {s["name"]}' for s in LIFE_SYSTEM_CONFIG["stages"]}
        items = []
        for r in rows:
            stage_label = stages_map.get(r[4], r[4])
            progress_bar = f'<div style="width:120px;height:8px;background:#eee;border-radius:4px;display:inline-block;vertical-align:middle"><div style="width:{min(float(r[5]),100)}%;height:100%;background:linear-gradient(90deg,#667eea,#764ba2);border-radius:4px"></div></div>'
            items.append({
                "cols": [r[0], r[1] or "-", r[2], r[3], stage_label, f"{r[5]}% {progress_bar}", r[6].strftime("%m-%d") if isinstance(r[6], datetime) else "-"]
            })

        template = template_env.get_template("list_page.html")
        html_content = template.render(
            request=request,
            page_title="人生系统进度总览",
            active_page="life_system",
            columns=["柒客ID", "昵称", "总日记", "已分析", "当前阶段", "进度", "最后活跃"],
            items=items,
            back_url="/admin"
        )
        return Response(content=html_content, media_type="text/html")

