"""
大模型API封装模块（基于OpenAI兼容接口）
支持会话记忆管理与多轮对话上下文拼接
支持多提供商：Kimi、DeepSeek、通义千问、智谱、OpenAI、自定义
"""

import os
import json
import time
import httpx
from typing import List, Dict, Optional


class LLMClient:
    """大模型客户端，封装API调用与会话管理"""

    def __init__(self, api_key: str = None, base_url: str = None, model: str = None):
        # 支持通用环境变量名，不绑定特定平台
        self.api_key = api_key or os.environ.get("LLM_API_KEY", "") or os.environ.get("KIMI_API_KEY", "")
        self.base_url = base_url or os.environ.get("LLM_BASE_URL") or os.environ.get("KIMI_BASE_URL", "https://api.moonshot.cn/v1")
        self.model = model or os.environ.get("LLM_MODEL") or os.environ.get("KIMI_MODEL", "moonshot-v1-8k")
        self.sessions: Dict[str, List[Dict]] = {}

    def _normalize_base_url(self, url: str) -> str:
        """规范化 base_url，确保拼接 /chat/completions 时不会出错"""
        if not url:
            return "https://api.moonshot.cn/v1"
        # 去掉末尾所有斜杠
        url = url.rstrip("/")
        # 如果 URL 已经包含 /chat/completions，不再追加
        if url.endswith("/chat/completions"):
            return url.rsplit("/chat/completions", 1)[0]
        return url

    def _build_url(self) -> str:
        """构建完整的 API URL"""
        base = self._normalize_base_url(self.base_url)
        return f"{base}/chat/completions"

    def _call_api(self, messages: List[Dict], temperature: float = 0.7,
                  max_tokens: int = 2000, max_retries: int = 3) -> str:
        """调用LLM API（OpenAI兼容），智能429处理
        
        429策略：最多重试2次，读取Retry-After头精确等待。
        不大量重试（原来6次浪费配额），但保留足够重试跨过限流窗口。
        """
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False
        }
        last_error = None
        url = self._build_url()
        
        for attempt in range(max_retries):
            try:
                resp = httpx.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=120,
                    verify=False
                )
                # 429 = 频率限制 — 重试但按API建议等待
                if resp.status_code == 429:
                    if attempt < max_retries - 1:
                        # 读取 Retry-After 头（秒数或日期）
                        retry_after = resp.headers.get("Retry-After", "30")
                        try:
                            wait = int(retry_after)
                        except ValueError:
                            wait = 20  # 默认等20秒
                        wait = max(min(wait, 90), 10)  # 限制在10-90秒
                        print(f"[429] 频率限制，按API要求等待{wait}秒后重试(第{attempt+1}次)...")
                        time.sleep(wait)
                        continue
                    else:
                        # 最后一次还是429，报错不继续浪费配额
                        retry_after = resp.headers.get("Retry-After", "未知")
                        raise RuntimeError(
                            f"API频率限制(429)：请求太频繁。请等待{retry_after}秒后重试。"
                            f"提示：Kimi约3-5次/分钟，DeepSeek约50次/分钟。"
                            f"如频繁遇到建议切换平台或等待1分钟"
                        )
                # 402 = 余额不足，不重试
                if resp.status_code == 402:
                    raise RuntimeError("API余额不足(402)，请充值后重试")
                # 401 = 认证失败，不重试
                if resp.status_code == 401:
                    raise RuntimeError("API Key无效(401)，请检查Key是否正确且与Base URL匹配")
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"]
            except httpx.HTTPError as e:
                last_error = e
                if attempt < max_retries - 1:
                    time.sleep(3)
                    continue
        raise RuntimeError(f"API调用失败(重试{max_retries}次): {str(last_error)}")

    def chat(self, session_id: str, user_message: str,
             system_prompt: str = None, temperature: float = 0.7) -> str:
        """多轮对话接口，自动维护会话历史"""
        if session_id not in self.sessions:
            self.sessions[session_id] = []
            if system_prompt:
                self.sessions[session_id].append({
                    "role": "system",
                    "content": system_prompt
                })

        self.sessions[session_id].append({
            "role": "user",
            "content": user_message
        })

        response = self._call_api(self.sessions[session_id], temperature=temperature)

        self.sessions[session_id].append({
            "role": "assistant",
            "content": response
        })
        return response

    def single_call(self, prompt: str, system: str = None,
                    temperature: float = 0.7, max_tokens: int = 3000) -> str:
        """单次无状态调用"""
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        return self._call_api(messages, temperature=temperature, max_tokens=max_tokens)

    def clear_session(self, session_id: str):
        """清除指定会话历史"""
        if session_id in self.sessions:
            del self.sessions[session_id]

    def get_session_history(self, session_id: str) -> List[Dict]:
        """获取会话历史"""
        return self.sessions.get(session_id, [])

    def new_session(self, session_id: str, system_prompt: str = None):
        """初始化新会话"""
        self.sessions[session_id] = []
        if system_prompt:
            self.sessions[session_id].append({
                "role": "system",
                "content": system_prompt
            })

    def update_system_prompt(self, session_id: str, system_prompt: str):
        """更新会话的system prompt"""
        if session_id not in self.sessions:
            self.sessions[session_id] = []
        # 替换或插入system消息
        if self.sessions[session_id] and self.sessions[session_id][0]["role"] == "system":
            self.sessions[session_id][0]["content"] = system_prompt
        else:
            self.sessions[session_id].insert(0, {"role": "system", "content": system_prompt})

    def update_config(self, api_key: str = None, base_url: str = None, model: str = None):
        """运行时更新LLM配置（供app.py调用）"""
        if api_key is not None:
            self.api_key = api_key
        if base_url is not None:
            self.base_url = base_url
        if model is not None:
            self.model = model
