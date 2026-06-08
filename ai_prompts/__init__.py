"""
AI Prompt 管理模块
所有 AI 调用的 prompt 都在此文件夹中管理，方便修改和维护
"""

import os
import json
from pathlib import Path

PROMPTS_DIR = Path(__file__).parent

def load_prompt(filename: str) -> str:
    """加载 prompt 文件内容"""
    filepath = PROMPTS_DIR / filename
    if filepath.exists():
        return filepath.read_text(encoding='utf-8')
    return ""

def load_json(filename: str) -> dict:
    """加载 JSON 配置文件"""
    filepath = PROMPTS_DIR / filename
    if filepath.exists():
        return json.loads(filepath.read_text(encoding='utf-8'))
    return {}
