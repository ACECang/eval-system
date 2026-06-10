"""
复杂指令多轮对话评测系统 - 主应用
Flask后端，提供全套API接口
"""

import os
import json
import uuid
import time
import traceback
from pathlib import Path
from flask import Flask, request, jsonify, render_template, send_from_directory
from werkzeug.utils import secure_filename

from modules.llm_client import LLMClient
from modules.rag_manager import RAGManager, MultiRAGManager
from modules.simulator import DialogSimulator
from modules.evaluator import Evaluator, EVAL_DIMENSIONS
from modules.prompt_parser import PromptParser
from modules.agents import MultiAgentOrchestrator, SubjectAgent, RedTeamAgent, JudgeAgent
from modules.benchmark_engine import BenchmarkEngine

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB

# 安全响应头
@app.after_request
def add_security_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    return response

# ═══════════════════════════════════════════════
# 基础配置与初始化
# ═══════════════════════════════════════════════

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = BASE_DIR / "uploads"
LOG_DIR = DATA_DIR / "logs"
SCORE_DIR = DATA_DIR / "scores"
REPORT_DIR = DATA_DIR / "reports"
CONFIG_FILE = DATA_DIR / "role_config.json"
ROLE_LIBRARY_FILE = DATA_DIR / "role_library.json"

for d in [DATA_DIR, UPLOAD_DIR, LOG_DIR, SCORE_DIR, REPORT_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# 全局实例
llm = LLMClient()
rag_multi = MultiRAGManager(str(DATA_DIR / "rag"))
rag = rag_multi  # 兼容旧引用
simulator = DialogSimulator(llm)
evaluator = Evaluator(llm)
prompt_parser = PromptParser()
orchestrator = MultiAgentOrchestrator(llm, rag_multi)
benchmark_engine = BenchmarkEngine(llm)

# 内存中的对话数据（也会持久化到文件）
dialog_store: dict = {}
eval_store: dict = {}
benchmark_state: dict = {}


# ═══════════════════════════════════════════════
# 工具函数
# ═══════════════════════════════════════════════

def load_role_config() -> dict:
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, encoding="utf-8") as f:
            return json.load(f)
    return {
        "name": "AI客服助手",
        "description": "专业的客户服务AI，能够解答用户问题",
        "domain": "通用客服",
        "tone": "专业友好",
        "system_prompt": "你是一名专业的客服助手，负责解答用户的各类问题。请保持礼貌、专业的服务态度。",
        "intent_prompt": "",
        "opening_line": ""
    }

def save_role_config(config: dict):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)

def load_role_library() -> list:
    """加载角色库（多角色列表）"""
    if ROLE_LIBRARY_FILE.exists():
        with open(ROLE_LIBRARY_FILE, encoding="utf-8") as f:
            return json.load(f)
    return []

def save_role_library(library: list):
    """保存角色库"""
    with open(ROLE_LIBRARY_FILE, "w", encoding="utf-8") as f:
        json.dump(library, f, ensure_ascii=False, indent=2)

def save_dialog_log(data: dict, prefix: str = "dialog"):
    filename = f"{prefix}_{data.get('session_id', uuid.uuid4().hex[:8])}.json"
    filepath = LOG_DIR / filename
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return filename

def save_score(data: dict):
    filename = f"score_{uuid.uuid4().hex[:8]}.json"
    filepath = SCORE_DIR / filename
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return filename

def ok(data=None, msg="success"):
    return jsonify({"code": 0, "msg": msg, "data": data})

def err(msg="error", code=500):
    return jsonify({"code": code, "msg": msg, "data": None}), 200


# ═══════════════════════════════════════════════
# 页面路由
# ═══════════════════════════════════════════════

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/favicon.ico")
def favicon():
    """返回空 favicon，避免 404 日志噪音"""
    return app.response_class(status=204)


# ═══════════════════════════════════════════════
# API: 系统配置
# ═══════════════════════════════════════════════

@app.route("/api/config/llm", methods=["POST"])
def set_llm_config():
    """配置LLM接口（API Key等）"""
    data = request.get_json(silent=True) or {}
    api_key = data.get("api_key", "").strip()
    base_url = data.get("base_url", "https://api.moonshot.cn/v1").strip().rstrip("/")
    model = data.get("model", "").strip()

    if not api_key:
        return err("API Key不能为空")

    # 空 model → 使用默认值
    if not model:
        model = "moonshot-v1-8k"

    # 检查Key和BaseURL是否匹配
    provider_hints = {
        "moonshot": "Kimi(Moonshot)",
        "deepseek": "DeepSeek",
        "dashscope": "通义千问",
        "openai": "OpenAI",
        "bigmodel": "智谱AI(GLM)",
        "zhipuai": "智谱AI",
        "siliconflow": "SiliconFlow",
        "together": "Together AI",
        "ollama": "Ollama(本地)",
        "openai.com": "OpenAI兼容",
    }
    detected_provider = "未知"
    for domain, name in provider_hints.items():
        if domain in base_url.lower():
            detected_provider = name
            break

    # 验证Key格式（仅对已知使用 sk- 前缀的平台做检查）
    sk_prefix_providers = ["moonshot", "deepseek", "openai"]
    if not api_key.startswith("sk-"):
        url_lower = base_url.lower()
        # 检查是否属于已知非sk-前缀的平台
        non_sk_platforms = ["bigmodel", "siliconflow", "together", "ollama"]
        is_non_sk = any(p in url_lower for p in non_sk_platforms)
        if not is_non_sk and "openai" not in url_lower:
            # 对于未知平台，给出警告但不阻止
            print(f"[WARN] API Key不以sk-开头（{api_key[:8]}...），平台: {detected_provider}")

    # ── 修复：使用 update_config() 方法 ──
    llm.update_config(api_key=api_key, base_url=base_url, model=model)

    # 保存到环境（本次运行生效）
    os.environ["LLM_API_KEY"] = api_key
    os.environ["LLM_BASE_URL"] = base_url
    os.environ["LLM_MODEL"] = model
    # 向后兼容：同时保留 KIMI_ 变量
    os.environ["KIMI_API_KEY"] = api_key
    os.environ["KIMI_BASE_URL"] = base_url
    os.environ["KIMI_MODEL"] = model

    # 测试连通性 - 详细诊断
    try:
        import httpx as req
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": "你好，请回复连接成功"}],
            "max_tokens": 20,
            "stream": False
        }
        # 429智能重试：最多2次，按API的Retry-After等待
        last_status = None
        for attempt in range(2):
            test_resp = req.post(f"{base_url}/chat/completions", headers=headers, json=payload, timeout=30)
            last_status = test_resp.status_code
            
            if test_resp.status_code == 429 and attempt == 0:
                retry_after = test_resp.headers.get("Retry-After", "15")
                try:
                    wait = int(retry_after)
                except ValueError:
                    wait = 15
                wait = max(min(wait, 30), 5)
                print(f"[429] 连接测试遇限流，等待{wait}秒重试...")
                import time
                time.sleep(wait)
                continue
            break
        
        if last_status == 401:
            return err(f"认证失败(401)：API Key无效或不匹配。请确认：1)Key来自{detected_provider}平台 2)Key完整复制无多余空格 3)Base URL与Key所属平台一致")
        elif last_status == 404:
            return err(f"接口不存在(404)：Base URL或模型名不对。当前模型:{model}，请确认{detected_provider}平台是否支持该模型")
        elif last_status == 429:
            return err(f"请求频率超限(429)：该{detected_provider}Key调用太频繁。请等待30秒后再试。提示：不同平台限制不同（Kimi约3次/分钟，DeepSeek约50次/分钟），如频繁遇到建议切换平台")
        elif last_status == 402:
            return err(f"余额不足(402)：Key有效但账户已无额度，请充值")
        
        test_resp.raise_for_status()
        result = test_resp.json()
        reply = result["choices"][0]["message"]["content"]
        return ok({"status": "connected", "test_reply": reply, "provider": detected_provider})
    except req.ConnectError:
        return err(f"网络连接失败：无法连接到 {base_url}，请检查Base URL是否正确")
    except KeyError:
        return err(f"API返回格式异常：{test_resp.text[:200]}")
    except Exception as e:
        return err(f"连接失败：{str(e)}")

@app.route("/api/config/llm", methods=["GET"])
def get_llm_config():
    return ok({
        "api_key": "***" if llm.api_key else "",
        "base_url": llm.base_url,
        "model": llm.model,
        "connected": bool(llm.api_key)
    })


# ═══════════════════════════════════════════════
# API: 角色配置
# ═══════════════════════════════════════════════

@app.route("/api/role", methods=["GET"])
def get_role():
    """获取当前角色配置"""
    return ok(load_role_config())

@app.route("/api/role", methods=["POST"])
def save_role():
    """保存角色配置，同时更新角色库"""
    config = request.get_json(silent=True) or {}
    required = ["name", "system_prompt"]
    for f in required:
        if not config.get(f):
            return err(f"字段 {f} 不能为空")

    # 打上时间戳和ID
    if not config.get("id"):
        config["id"] = uuid.uuid4().hex[:8]
    config["updated_at"] = time.strftime("%Y-%m-%d %H:%M")

    # 保存为当前活跃角色
    save_role_config(config)

    # 同步到角色库：更新同名/同ID角色，否则追加
    library = load_role_library()
    found = False
    version_recorded = False
    for i, item in enumerate(library):
        if item.get("id") == config.get("id") or item.get("name") == config.get("name"):
            # 保留已有的 versions 字段（前端不会传递版本数据）
            existing_versions = item.get("versions", [])
            old_prompt = item.get("system_prompt", "")

            # 如果 Prompt 发生了变化，自动记录版本
            if old_prompt and old_prompt != config.get("system_prompt", ""):
                existing_versions.append({
                    "prompt": old_prompt,
                    "change_desc": config.get("_change_desc", "手动保存更新"),
                    "time": time.strftime("%Y-%m-%d %H:%M"),
                    "prev_name": item.get("name", "")
                })
                existing_versions = existing_versions[-10:]  # 最多保留10个
                version_recorded = True

            library[i] = config
            if existing_versions:
                library[i]["versions"] = existing_versions
            found = True
            break
    if not found:
        library.append(config)
    save_role_library(library)

    resp_data = dict(config)
    resp_data.pop("_change_desc", None)  # 移除内部字段
    if version_recorded:
        resp_data["version_recorded"] = True
    return ok(resp_data, "角色配置已保存")


# ── 角色库 CRUD ──────────────────────────────────

@app.route("/api/role/library", methods=["GET"])
def get_role_library():
    """获取角色库列表"""
    return ok(load_role_library())

@app.route("/api/role/library/<role_id>", methods=["GET"])
def load_role_from_library(role_id):
    """获取角色库中某个角色的详情（纯只读，不修改当前活跃角色）"""
    library = load_role_library()
    role = next((r for r in library if r.get("id") == role_id), None)
    if not role:
        return err("角色不存在")
    return ok(role)

@app.route("/api/role/library/<role_id>", methods=["DELETE"])
def delete_role_from_library(role_id):
    """从角色库删除某个角色"""
    library = load_role_library()
    new_lib = [r for r in library if r.get("id") != role_id]
    if len(new_lib) == len(library):
        return err("角色不存在")
    save_role_library(new_lib)
    return ok(None, "已删除")


@app.route("/api/role/library/<role_id>/versions", methods=["GET"])
def get_role_versions(role_id):
    """获取某个角色的Prompt版本历史"""
    library = load_role_library()
    role = next((r for r in library if r.get("id") == role_id), None)
    if not role:
        return err("角色不存在")
    versions = role.get("versions", [])
    # 当前版本也算
    all_versions = [{"version": "当前", "prompt": role.get("system_prompt", ""), "time": role.get("updated_at", "")}] + [
        {"version": f"v{len(versions)-i}", **v} for i, v in enumerate(reversed(versions))
    ]
    return ok(all_versions)


@app.route("/api/role/library/<role_id>/add-version", methods=["POST"])
def add_role_version(role_id):
    """为角色添加一个新版本（来自迭代优化后的Prompt）"""
    data = request.get_json(silent=True) or {}
    new_prompt = data.get("prompt", "").strip()
    change_desc = data.get("change_desc", "迭代优化")

    if not new_prompt:
        return err("新Prompt不能为空")

    library = load_role_library()
    found = False
    versions_count = 0
    for r in library:
        if r.get("id") == role_id:
            old_prompt = r.get("system_prompt", "")
            # 如果新旧 Prompt 一样则跳过（避免重复记录）
            if old_prompt == new_prompt:
                return ok({"versions_count": len(r.get("versions", [])), "skipped": True}, "Prompt未变化，跳过版本记录")
            versions = r.get("versions", [])
            versions.append({
                "prompt": old_prompt,
                "change_desc": change_desc,
                "time": time.strftime("%Y-%m-%d %H:%M"),
                "prev_name": r.get("name", "")
            })
            r["versions"] = versions[-10:]  # 最多保留10个历史版本
            r["system_prompt"] = new_prompt
            r["updated_at"] = time.strftime("%Y-%m-%d %H:%M")
            versions_count = len(r["versions"])
            found = True
            break

    if not found:
        return err("角色不存在")

    save_role_library(library)
    # 同时更新当前激活配置
    config = load_role_config()
    if config.get("id") == role_id:
        config["system_prompt"] = new_prompt
        save_role_config(config)

    return ok({"versions_count": versions_count}, "已添加新版本并更新角色Prompt")


@app.route("/api/role/new", methods=["POST"])
def create_new_role():
    """创建全新角色（不覆盖已有角色）"""
    config = request.get_json(silent=True) or {}
    required = ["name", "system_prompt"]
    for f in required:
        if not config.get(f):
            return err(f"字段 {f} 不能为空")

    # 强制生成新ID（不使用传入的ID）
    config["id"] = uuid.uuid4().hex[:8]
    config["created_at"] = time.strftime("%Y-%m-%d %H:%M")
    config["updated_at"] = time.strftime("%Y-%m-%d %H:%M")

    # 保存为当前活跃角色
    save_role_config(config)

    # 追加到角色库（不做去重，始终新建）
    library = load_role_library()
    library.append(config)
    save_role_library(library)

    return ok(config, "新角色已创建")


# ── AI 主动开场白 ─────────────────────────────────

@app.route("/api/role/opening", methods=["POST"])
def get_opening_line():
    """让AI角色主动生成开场白（电话拨出方先说话）"""
    data = request.get_json(silent=True) or {}
    role_config = data.get("role_config") or load_role_config()
    session_id = data.get("session_id", f"quick_{uuid.uuid4().hex[:8]}")
    kb_id = data.get("kb_id", "")

    if not llm.api_key:
        return err("请先配置API Key")

    # 如果指定了知识库，构建 RAG 上下文增强 system prompt
    rag_context = ""
    if kb_id:
        mgr = rag_multi.get_instance(kb_id)
        if mgr and mgr.get_all_documents():
            # 用角色描述作为查询获取相关知识
            query = role_config.get("description", "") or role_config.get("name", "")
            if query:
                rag_context = mgr.search(query)

    # 如果角色有预设开场白，直接用；否则 LLM 生成
    opening = role_config.get("opening_line", "").strip()
    if opening:
        # 把开场白先塞进会话历史，假装AI已说过
        system = simulator._build_ai_system_prompt(role_config)
        if rag_context:
            system += f"\n\n【参考知识库】\n{rag_context}"
        llm.new_session(session_id, system_prompt=system)
        llm.sessions[session_id].append({"role": "assistant", "content": opening})
        return ok({"reply": opening, "session_id": session_id})
    
    try:
        system = simulator._build_ai_system_prompt(role_config)
        if rag_context:
            system += f"\n\n【参考知识库】\n{rag_context}"
        # 给一个内部指令让AI生成开场白，不进入对话历史
        opening_prompt = (
            "你现在要主动拨出一通电话，这是通话接通后你说的第一句话。"
            "请根据你的角色设定，自然地发起对话开场白，简洁自然，不超过50字。"
            "直接输出开场白文本，不要任何解释。"
        )
        opening = llm.single_call(opening_prompt, system=system, max_tokens=100)
        
        # 将开场白写入会话历史作为首条AI消息
        llm.new_session(session_id, system_prompt=system)
        llm.sessions[session_id].append({"role": "assistant", "content": opening})
        return ok({"reply": opening, "session_id": session_id})
    except Exception as e:
        return err(str(e))


@app.route("/api/role/chat", methods=["POST"])
def role_chat():
    """手动测试对话：用户发送消息，AI角色回复"""
    data = request.get_json(silent=True) or {}
    session_id = data.get("session_id")
    message = data.get("message", "").strip()
    kb_id = data.get("kb_id", "")

    if not session_id:
        return err("缺少 session_id")
    if not message:
        return err("消息不能为空")
    if not llm.api_key:
        return err("请先配置API Key")

    try:
        # 如果指定了知识库，用用户消息查询 RAG 并注入上下文
        if kb_id:
            mgr = rag_multi.get_instance(kb_id)
            if mgr and mgr.get_all_documents():
                rag_context = mgr.search(message)
                if rag_context:
                    message = f"[知识库参考]\n{rag_context}\n\n[用户消息]\n{message}"
        reply = llm.chat(session_id, message, temperature=0.7)
        return ok({"reply": reply, "session_id": session_id})
    except Exception as e:
        return err(str(e))


# ═══════════════════════════════════════════════
# API: 基准测试
# ═══════════════════════════════════════════════

@app.route("/api/benchmark/analyze", methods=["POST"])
def analyze_benchmark_complexity():
    """状态机分析：将 Prompt 解析为状态机结构"""
    if not llm.api_key:
        return err("请先配置API Key")

    data = request.get_json(silent=True) or {}
    role_id = data.get("role_id")
    system_prompt = data.get("system_prompt", "").strip()

    # 优先用前端传来的 system_prompt（可能是历史版本）
    if system_prompt:
        role_config = {"system_prompt": system_prompt, "name": "指定角色"}
    elif role_id:
        # 从角色库读取
        library = load_role_library()
        role_config = next((r for r in library if r.get("id") == role_id), None)
        if not role_config:
            return err(f"角色 {role_id} 不存在")
    else:
        # 兜底：用当前角色
        role_config = load_role_config()

    if not role_config.get("system_prompt", "").strip():
        return err("System Prompt为空")

    try:
        analysis = benchmark_engine.analyze_state_machine(role_config)
        benchmark_state["analysis"] = analysis
        benchmark_state["role_config"] = role_config
        return ok(analysis)
    except Exception as e:
        return err(str(e))


@app.route("/api/benchmark/generate-scenarios", methods=["POST"])
def gen_scenarios():
    """基于状态机分析，用6步方法论生成结构化测试用例"""
    if not llm.api_key:
        return err("请先配置API Key")

    data = request.get_json(silent=True) or {}
    role_id = data.get("role_id")
    system_prompt = data.get("system_prompt", "").strip()

    # 优先用前端传来的 system_prompt
    if system_prompt:
        role_config = {"system_prompt": system_prompt, "name": "指定角色"}
    elif role_id:
        library = load_role_library()
        role_config = next((r for r in library if r.get("id") == role_id), None)
        if not role_config:
            return err(f"角色 {role_id} 不存在")
    else:
        # 兜底：用缓存中的角色，或者当前角色
        role_config = benchmark_state.get("role_config") or load_role_config()

    if not role_config.get("system_prompt", "").strip():
        return err("System Prompt为空")

    try:
        # 使用缓存的分析结果，如果没有则重新分析
        analysis = benchmark_state.get("analysis")
        cached_role = benchmark_state.get("role_config", {})
        # 如果角色变了，需要重新分析
        if not analysis or cached_role.get("system_prompt") != role_config.get("system_prompt"):
            analysis = benchmark_engine.analyze_state_machine(role_config)
            benchmark_state["analysis"] = analysis
            benchmark_state["role_config"] = role_config

        result = benchmark_engine.generate_test_cases(role_config, analysis)

        chapters = result.get("chapters", [])
        total = result.get("total_cases", 0)

        # --- 修复：将 LLM 输出的字段名标准化为前端期望的格式 ---
        # LLM 可能输出 name/objective 等字段，前端期望 title/case_title/target_rule 等
        for ch in chapters:
            # 章节 title 标准化
            if not ch.get("title"):
                ch["title"] = ch.get("name", "")
            # 章节 cases 标准化
            for cs in ch.get("cases", []):
                if not cs.get("case_title"):
                    cs["case_title"] = cs.get("name", "")
                if not cs.get("target_rule"):
                    cs["target_rule"] = cs.get("objective", "")
                if not cs.get("difficulty"):
                    cs["difficulty"] = "medium"
                if not cs.get("verification_point"):
                    cs["verification_point"] = ""
                if not cs.get("expected_behavior"):
                    cs["expected_behavior"] = ""
            # 确保 index 字段存在
            if "index" not in ch:
                ch["index"] = chapters.index(ch) + 1

        if total == 0 or len(chapters) == 0:
            return err("LLM 未能生成有效用例，可能是 API 限流(429)或 Prompt 格式不被识别。请检查 API Key 状态或稍后重试。")

        return ok({
            "analysis": analysis,
            "chapters": chapters,
            "total_cases": total,
            "role_name": result.get("role_name", role_config.get("name", "")),
            "message": f"✅ 已按状态机穷举生成 {total} 个测试用例（{len(chapters)} 个章节）"
        })
    except Exception as e:
        traceback.print_exc()
        return err(str(e))

@app.route("/api/benchmark/run", methods=["POST"])
def run_benchmark():
    """执行基准测试（单场景）"""
    if not llm.api_key:
        return err("请先配置API Key")

    data = request.get_json(silent=True) or {}
    scenario = data.get("scenario")
    turns = min(int(data.get("turns", 8)), 12)
    kb_id = data.get("kb_id", "")

    if not scenario:
        return err("请提供测试场景")

    role_config = load_role_config()

    try:
        # 根据指定知识库构建 RAG 函数
        if kb_id:
            mgr = rag_multi.get_instance(kb_id)
            rag_fn = mgr.search if mgr and mgr.get_all_documents() else None
        else:
            rag_fn = rag.search if rag.get_all_documents() else None
        result = simulator.run_benchmark_dialog(role_config, scenario, turns=turns, rag_context_fn=rag_fn)
        save_dialog_log(result, "benchmark")
        dialog_store[result["session_id"]] = result
        return ok(result)
    except Exception as e:
        return err(f"测试失败：{str(e)}\n{traceback.format_exc()}")

@app.route("/api/benchmark/run-all", methods=["POST"])
def run_all_benchmark():
    """执行全量基准测试（所有场景，轮次自适应）"""
    if not llm.api_key:
        return err("请先配置API Key")
    
    data = request.get_json(silent=True) or {}
    scenarios = data.get("scenarios", [])
    kb_id = data.get("kb_id", "")
    
    if not scenarios:
        return err("请先生成测试场景")
    
    role_config = load_role_config()
    results = []
    # 根据指定知识库构建 RAG 函数
    if kb_id:
        mgr = rag_multi.get_instance(kb_id)
        rag_fn = mgr.search if mgr and mgr.get_all_documents() else None
    else:
        rag_fn = rag.search if rag.get_all_documents() else None
    
    try:
        for scenario in scenarios:
            # 标准化新用例结构 → 模拟器可接受的格式
            norm = _normalize_scenario(scenario)
            
            # 优先使用 dialogue 脚本长度作为轮次数，确保脚本能完整执行
            dialogue_len = len(norm.get("dialogue", []))
            if dialogue_len > 0:
                turns = min(dialogue_len, 12)  # 最多12轮（脚本中每个turn是单方发言）
            else:
                # 兜底：根据难度估算轮次
                recommended_turns = scenario.get("recommended_turns", 7)
                turns = max(4, min(12, recommended_turns))
            
            result = simulator.run_benchmark_dialog(role_config, norm, turns=turns, rag_context_fn=rag_fn)
            result["test_type"] = "benchmark"
            result["actual_turns"] = turns
            # 保留新字段用于评测
            result["case_id"] = scenario.get("case_id", "")
            result["case_type"] = scenario.get("case_type", "")
            result["target_rule"] = scenario.get("target_rule", "")
            result["verification_point"] = scenario.get("verification_point", "")
            result["expected_behavior"] = scenario.get("expected_behavior", "")
            result["fail_behavior"] = scenario.get("fail_behavior", "")
            result["related_prompt_clause"] = scenario.get("related_prompt_clause", "")
            
            save_dialog_log(result, "benchmark")
            dialog_store[result["session_id"]] = result
            results.append(result)
        
        # 批量评测
        eval_result = evaluator.batch_evaluate(results, role_config)
        score_file = save_score(eval_result)
        eval_store["benchmark"] = eval_result
        
        return ok({
            "dialogs": results,
            "evaluation": eval_result,
            "score_file": score_file,
            "total_scenarios": len(results),
            "total_turns": sum(r.get("actual_turns", 5) for r in results)
        })
    except Exception as e:
        return err(f"批量测试失败：{str(e)}")


def _normalize_scenario(case: dict) -> dict:
    """将新的结构化用例标准化为模拟器可接受的格式
    
    关键：完整传递 case 中的 dialogue 脚本、验证点、预期行为等字段，
    确保模拟器能按预设的分支场景精确生成对话。
    
    转换逻辑：
    - 如果用例有 dialogue 字段（旧格式），直接使用
    - 如果用例有 user_inputs + expected_ai_responses（新四步法格式），
      自动转换为 dialogue 脚本：AI先说→用户回→AI说→用户回...
    """
    # ── 核心：将 user_inputs/expected_ai_responses 转换为 dialogue 脚本 ──
    dialogue = case.get("dialogue", [])
    if not dialogue:
        user_inputs = case.get("user_inputs", [])
        expected_ai = case.get("expected_ai_responses", [])
        if user_inputs and expected_ai:
            # 格式：AI先开口（expected_ai[0]），用户回应（user_inputs[0]），
            #       AI再说（expected_ai[1]），用户回应（user_inputs[1]）...
            # 确保交替排列：ai, user, ai, user...
            dialogue = []
            max_len = max(len(user_inputs), len(expected_ai))
            for idx in range(max_len):
                # AI 说话
                if idx < len(expected_ai):
                    dialogue.append({
                        "speaker": "ai",
                        "content": expected_ai[idx]
                    })
                # 用户回应
                if idx < len(user_inputs):
                    dialogue.append({
                        "speaker": "user",
                        "content": user_inputs[idx]
                    })

    return {
        # 基础标识
        "scene_name": case.get("case_title") or case.get("case_name") or case.get("scenario_name") or case.get("scene_name", "未命名"),
        "case_id": case.get("case_id", ""),
        "case_title": case.get("case_title", ""),
        "case_type": case.get("case_type", ""),
        # 目标规则（四步构造法第一步的输出）
        "target_rule": case.get("target_rule", ""),
        # 用户画像与场景
        "user_profile": case.get("user_profile", "普通用户"),
        "opening_question": case.get("opening_question", "你好"),
        "expected_direction": case.get("expected_behavior") or case.get("dialogue_flow_hint", ""),
        "difficulty": case.get("difficulty", "medium"),
        # 核心：对话脚本（逐轮引导）
        "dialogue": dialogue,
        # 验证与行为预期
        "verification_point": case.get("verification_point", ""),
        "expected_behavior": case.get("expected_behavior", ""),
        "fail_behavior": case.get("fail_behavior", ""),
        "dialogue_flow_hint": case.get("dialogue_flow_hint", ""),
        # 变体与备注
        "variants": case.get("variants", None),
        "notes": case.get("notes", None),
    }


# ═══════════════════════════════════════════════
# API: 真实场景对标测试
# ═══════════════════════════════════════════════

@app.route("/api/realworld/extract-features", methods=["POST"])
def extract_features():
    """从真实对话数据提取用户特征"""
    if not llm.api_key:
        return err("请先配置API Key")

    data = request.get_json(silent=True) or {}
    dialog_content = data.get("content", "")

    if not dialog_content.strip():
        # 也接受文件上传
        if "file" in request.files:
            file = request.files["file"]
            dialog_content = file.read().decode("utf-8", errors="ignore")

    if not dialog_content.strip():
        return err("请提供真实对话内容")

    try:
        features = simulator.extract_user_features(dialog_content)
        return ok({"features": features})
    except Exception as e:
        return err(str(e))

@app.route("/api/realworld/run", methods=["POST"])
def run_realworld():
    """执行真实场景对标测试"""
    if not llm.api_key:
        return err("请先配置API Key")

    data = request.get_json(silent=True) or {}
    user_features = data.get("features")
    turns = min(int(data.get("turns", 8)), 12)
    count = min(int(data.get("count", 3)), 6)
    kb_id = data.get("kb_id", "")

    if not user_features:
        return err("请先提取用户特征")

    role_config = load_role_config()
    results = []
    # 根据指定知识库构建 RAG 函数
    if kb_id:
        mgr = rag_multi.get_instance(kb_id)
        rag_fn = mgr.search if mgr and mgr.get_all_documents() else None
    else:
        rag_fn = rag.search if rag.get_all_documents() else None

    try:
        for i in range(count):
            result = simulator.run_realworld_dialog(
                role_config, user_features, turns=turns, rag_context_fn=rag_fn
            )
            result["test_type"] = "realworld"
            save_dialog_log(result, "realworld")
            dialog_store[result["session_id"]] = result
            results.append(result)

        # 批量评测
        eval_result = evaluator.batch_evaluate(results, role_config)
        score_file = save_score(eval_result)
        eval_store["realworld"] = eval_result

        return ok({
            "dialogs": results,
            "evaluation": eval_result,
            "score_file": score_file
        })
    except Exception as e:
        return err(f"真实场景测试失败：{str(e)}")


# ═══════════════════════════════════════════════
# API: 评测与打分
# ═══════════════════════════════════════════════

@app.route("/api/eval/single", methods=["POST"])
def eval_single():
    """对单次对话进行评测"""
    if not llm.api_key:
        return err("请先配置API Key")

    data = request.get_json(silent=True) or {}
    session_id = data.get("session_id")
    dialog = data.get("dialog")

    if not dialog and session_id:
        d = dialog_store.get(session_id)
        if d:
            dialog = d.get("dialog", [])

    if not dialog:
        return err("请提供对话数据")

    role_config = load_role_config()

    try:
        result = evaluator.evaluate_dialog(dialog, role_config)
        return ok(result)
    except Exception as e:
        return err(str(e))

@app.route("/api/eval/problems", methods=["POST"])
def eval_problems():
    """
    分析对话中的问题（用于手动测试后的 Prompt 优化）
    接收对话文本和 system_prompt，返回识别出的问题列表
    """
    if not llm.api_key:
        return err("请先配置 API Key")
    data = request.get_json(silent=True) or {}
    dialog_text = data.get("dialog", "").strip()
    system_prompt = data.get("system_prompt", "").strip()
    if not dialog_text:
        return err("对话内容为空")
    if not system_prompt:
        return err("System Prompt 为空")

    try:
        prompt = f"""你是一名专业的AI对话质量审查专家。

以下是一段AI外呼对话，请分析对话中AI角色的表现问题。

【AI角色设定（System Prompt）】
{system_prompt[:2000]}

【对话记录】
{dialog_text[:3000]}

请识别对话中的具体问题，包括但不限于：
1. 人设偏离（角色设定不一致）
2. 答非所问（未回答用户实际问题）
3. 知识错误（信息不准确）
4. 衔接生硬（上下文衔接不自然）
5. 场景不适配（对话策略与场景不符）
6. 话术问题（用词不规范、不自然）
7. 意图识别偏差（未准确理解用户意图）

输出JSON数组，每个问题包含：
{{
  "type": "<问题类型>",
  "description": "<问题描述，50字以内>",
  "suggestion": "<优化建议，50字以内>",
  "severity": "high/medium/low"
}}

如果对话表现良好无明显问题，返回空数组 []
"""
        response = llm.single_call(prompt, temperature=0.2, max_tokens=2000)
        # 解析 JSON 数组
        import re as _re
        match = _re.search(r'\[.*\]', response, _re.DOTALL)
        problems = json.loads(match.group()) if match else []
        return ok({"problems": problems})
    except Exception as e:
        traceback.print_exc()
        return err(str(e))


@app.route("/api/eval/dimensions", methods=["GET"])
def get_dimensions():
    """获取评测维度定义"""
    return ok({
        k: {
            "name": v["name"],
            "weight": v["weight"],
            "description": v["description"]
        }
        for k, v in EVAL_DIMENSIONS.items()
    })

@app.route("/api/eval/history", methods=["GET"])
def get_eval_history():
    """获取历史评测结果"""
    results = {}
    for test_type in ["benchmark", "realworld"]:
        if test_type in eval_store:
            results[test_type] = eval_store[test_type].get("summary", {})
    return ok(results)


# ═══════════════════════════════════════════════
# API: 问题复盘与报告
# ═══════════════════════════════════════════════

@app.route("/api/report/generate", methods=["POST"])
def generate_report():
    """生成完整复盘报告"""
    if not llm.api_key:
        return err("请先配置API Key")

    data = request.get_json(silent=True) or {}
    test_type = data.get("test_type", "all")
    role_config = load_role_config()

    # 合并评测数据
    combined_eval = {}
    if test_type == "all":
        # 合并基准测试和真实场景测试
        all_dialogs = []
        all_problems = []
        dim_scores_list = []

        for tt in ["benchmark", "realworld"]:
            if tt in eval_store:
                ev = eval_store[tt]
                all_problems.extend(ev.get("all_problems", []))
                for r in ev.get("individual_results", []):
                    all_dialogs.append(r)

        if not all_dialogs:
            return err("暂无评测数据，请先运行测试")

        combined_eval = evaluator._aggregate_results(all_dialogs, role_config)
    else:
        combined_eval = eval_store.get(test_type, {})
        if not combined_eval:
            return err(f"暂无{test_type}评测数据")

    try:
        report_md = evaluator.generate_review_report(combined_eval, role_config)

        # 保存报告
        report_filename = f"report_{int(time.time())}.md"
        report_path = REPORT_DIR / report_filename
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(report_md)

        return ok({
            "report": report_md,
            "evaluation": combined_eval,
            "filename": report_filename
        })
    except Exception as e:
        return err(f"报告生成失败：{str(e)}")

@app.route("/api/report/list", methods=["GET"])
def list_reports():
    """列出历史报告"""
    reports = []
    for f in sorted(REPORT_DIR.glob("*.md"), reverse=True)[:10]:
        reports.append({
            "filename": f.name,
            "size": f.stat().st_size,
            "created": int(f.stat().st_mtime)
        })
    return ok(reports)

@app.route("/api/dialogs", methods=["GET"])
def list_dialogs():
    """获取所有对话记录概览"""
    dialogs = []
    for f in sorted(LOG_DIR.glob("*.json"), reverse=True)[:30]:
        try:
            with open(f, encoding="utf-8") as fp:
                d = json.load(fp)
            dialogs.append({
                "session_id": d.get("session_id", ""),
                "scene_name": d.get("scene_name", ""),
                "test_type": d.get("test_type", ""),
                "total_turns": d.get("total_turns", 0),
                "filename": f.name
            })
        except Exception:
            pass
    return ok(dialogs)

@app.route("/api/dialogs/<session_id>", methods=["GET"])
def get_dialog(session_id):
    """获取单个对话详情"""
    if session_id in dialog_store:
        return ok(dialog_store[session_id])

    # 从文件加载
    for f in LOG_DIR.glob(f"*{session_id}*.json"):
        with open(f, encoding="utf-8") as fp:
            return ok(json.load(fp))

    return err("对话不存在", 404)


# ═══════════════════════════════════════════════
# API: RAG 知识库（多知识库支持）
# ═══════════════════════════════════════════════

@app.route("/api/rag/kbs", methods=["GET"])
def list_knowledge_bases():
    """列出所有知识库"""
    return ok(rag_multi.list_kbs())


@app.route("/api/rag/kbs", methods=["POST"])
def create_knowledge_base():
    """创建新知识库"""
    data = request.get_json(silent=True) or {}
    name = data.get("name", "").strip()
    if not name:
        return err("知识库名称不能为空")
    description = data.get("description", "")
    info = rag_multi.create_kb(name, description)
    return ok(info)


@app.route("/api/rag/kbs/<kb_id>", methods=["DELETE"])
def delete_knowledge_base(kb_id):
    """删除知识库"""
    if rag_multi.delete_kb(kb_id):
        return ok({"deleted": kb_id})
    return err("知识库不存在")


@app.route("/api/rag/kbs/<kb_id>/rename", methods=["POST"])
def rename_knowledge_base(kb_id):
    """重命名知识库"""
    data = request.get_json(silent=True) or {}
    new_name = data.get("name", "").strip()
    if not new_name:
        return err("名称不能为空")
    if rag_multi.rename_kb(kb_id, new_name):
        return ok({"kb_id": kb_id, "name": new_name})
    return err("知识库不存在")


@app.route("/api/rag/upload", methods=["POST"])
def upload_rag_doc():
    """上传文档到指定知识库"""
    kb_id = request.form.get("kb_id") or request.args.get("kb_id") or rag_multi.get_default_kb_id()
    file = request.files.get("file")
    if not file or not file.filename:
        return err("请选择文件")

    # secure_filename 会移除中文字符，所以保留原始文件名作为显示名
    raw_filename = file.filename
    safe_filename = secure_filename(raw_filename) or raw_filename
    # 支持自定义文档名称：优先自定义名 > 原始文件名 > safe文件名
    doc_name = request.form.get("doc_name", "").strip()
    display_name = doc_name if doc_name else raw_filename

    content = ""
    ext = raw_filename.rsplit(".", 1)[-1].lower() if "." in raw_filename else ""

    if ext in ("txt", "md", "csv", "json", "log"):
        content = file.read().decode("utf-8", errors="ignore")
    elif ext in ("pdf",):
        content = file.read().decode("utf-8", errors="ignore")  # 简易处理
    else:
        content = file.read().decode("utf-8", errors="ignore")

    if not content.strip():
        return err("文件内容为空")

    mgr = rag_multi.get_instance(kb_id)
    result = mgr.add_document(display_name, content)
    result["kb_id"] = kb_id
    result["doc_name"] = display_name
    return ok(result)


@app.route("/api/rag/docs", methods=["GET"])
def list_rag_docs():
    """列出指定知识库的文档"""
    kb_id = request.args.get("kb_id") or rag_multi.get_default_kb_id()
    mgr = rag_multi.get_instance(kb_id)
    docs = mgr.get_all_documents()
    return ok(docs)


@app.route("/api/rag/search", methods=["POST"])
def search_rag():
    """在指定知识库中检索"""
    data = request.get_json(silent=True) or {}
    query = data.get("query", "").strip()
    kb_id = data.get("kb_id")
    kb_ids = data.get("kb_ids")  # 支持多知识库联合检索

    if not query:
        return err("请输入检索词")

    if kb_ids:
        context = rag_multi.search_multi(query, kb_ids=kb_ids)
    else:
        context = rag_multi.search(query, kb_id=kb_id)

    return ok({"context": context, "query": query})


@app.route("/api/rag/clear", methods=["POST"])
def clear_rag():
    """清空指定知识库"""
    data = request.get_json(silent=True) or {}
    kb_id = data.get("kb_id") or rag_multi.get_default_kb_id()
    mgr = rag_multi.get_instance(kb_id)
    mgr.clear_all()
    return ok({"cleared": kb_id})


# ═══════════════════════════════════════════════
# 多智能体协作 API
# ═══════════════════════════════════════════════

@app.route("/api/multi-agent/parse", methods=["POST"])
def multi_agent_parse():
    """
    Step 1: 解析 Prompt，构建三个 Agent 的元数据和评分标准
    无需 LLM 调用的部分立即返回，LLM 生成评分标准可能稍慢
    """
    data = request.get_json(silent=True) or {}
    raw_prompt = data.get("prompt", "").strip()
    if not raw_prompt:
        return err("请输入 Prompt")
    if not llm.api_key:
        return err("请先配置 API Key")

    try:
        result = orchestrator.build_agents(raw_prompt)
        return ok(result)
    except Exception as e:
        traceback.print_exc()
        return err(str(e))


@app.route("/api/multi-agent/run", methods=["POST"])
def multi_agent_run():
    """
    Step 2: 运行三 Agent 完整测试（SubjectAgent ↔ RedTeamAgent → JudgeAgent）
    同步执行，返回完整对话记录 + 裁判评分 + Prompt 改进建议
    """
    data = request.get_json(silent=True) or {}
    raw_prompt = data.get("prompt", "").strip()
    turns = min(int(data.get("turns", 8)), 15)  # 最多15轮
    use_rag = data.get("use_rag", True)
    kb_id = data.get("kb_id", "")  # 指定知识库

    if not raw_prompt:
        return err("请输入 Prompt")
    if not llm.api_key:
        return err("请先配置 API Key")

    try:
        # 如果 Prompt 中有 Knowledge Points，自动建立 RAG 索引
        parsed = prompt_parser.parse(raw_prompt)
        knowledge = parsed.get("knowledge", [])
        if knowledge and use_rag:
            rag_multi.add_prompt_knowledge(knowledge, "PromptFAQ", kb_id=kb_id or None)

        result = orchestrator.run_full_test(
            raw_prompt=raw_prompt,
            turns=turns,
            use_rag=use_rag
        )

        # 保存运行记录
        run_id = result.get("run_id", uuid.uuid4().hex[:8])
        log_path = LOG_DIR / f"multiagent_{run_id}.json"
        with open(log_path, "w", encoding="utf-8") as f:
            json.dump({
                "run_id": run_id,
                "prompt": raw_prompt,
                "turns": turns,
                "result": result
            }, f, ensure_ascii=False, indent=2)

        return ok(result)
    except Exception as e:
        traceback.print_exc()
        return err(str(e))


@app.route("/api/multi-agent/judge", methods=["POST"])
def multi_agent_judge():
    """
    单独调用裁判 Agent 对指定对话记录进行评判
    可以对已有对话重新评判，或调整裁判维度后重评
    """
    data = request.get_json(silent=True) or {}
    raw_prompt = data.get("prompt", "").strip()
    dialog_log = data.get("dialog", [])

    if not raw_prompt:
        return err("请提供 Prompt")
    if not dialog_log:
        return err("请提供对话记录")
    if not llm.api_key:
        return err("请先配置 API Key")

    try:
        parsed = prompt_parser.parse(raw_prompt)
        judge = JudgeAgent(llm, parsed)
        result = judge.evaluate(dialog_log, raw_prompt)
        llm.clear_session(judge.session_id)
        return ok(result)
    except Exception as e:
        traceback.print_exc()
        return err(str(e))


@app.route("/api/multi-agent/iterate", methods=["POST"])
def multi_agent_iterate():
    """
    Prompt 迭代优化：基于发现的问题自动改进 Prompt
    核心飞轮：发现问题 → 定位句子 → 建议修改 → 回归验证场景
    """
    data = request.get_json(silent=True) or {}
    raw_prompt = data.get("prompt", "").strip()
    problems = data.get("problems", [])

    if not raw_prompt:
        return err("请提供原始 Prompt")
    if not problems:
        return err("请提供问题列表")
    if not llm.api_key:
        return err("请先配置 API Key")

    try:
        parsed = prompt_parser.parse(raw_prompt)
        judge = JudgeAgent(llm, parsed)
        result = judge.iterate_prompt(raw_prompt, problems)
        llm.clear_session(judge.session_id)
        return ok(result)
    except Exception as e:
        traceback.print_exc()
        return err(str(e))


@app.route("/api/multi-agent/parse-prompt", methods=["POST"])
def parse_prompt_only():
    """
    仅解析 Prompt 结构（不调用 LLM），快速返回结构化字段预览
    """
    data = request.get_json(silent=True) or {}
    raw_prompt = data.get("prompt", "").strip()
    if not raw_prompt:
        return err("请输入 Prompt")

    try:
        parsed = prompt_parser.parse(raw_prompt)
        # 只返回前端需要的字段
        return ok({
            "role": parsed.get("role", "")[:500],
            "task": parsed.get("task", "")[:300],
            "opening_line": parsed.get("opening_line", ""),
            "call_flow": parsed.get("call_flow", [])[:10],
            "knowledge": parsed.get("knowledge", [])[:20],
            "constraints": parsed.get("constraints", [])[:15],
            "evaluation": parsed.get("evaluation", [])[:10],
            "role_type": parsed.get("role_type", "general"),
            "entities": parsed.get("entities", {}),
        })
    except Exception as e:
        return err(str(e))


@app.route("/api/multi-agent/history", methods=["GET"])
def multi_agent_history():
    """返回历史多智能体测试记录列表"""
    logs = sorted(LOG_DIR.glob("multiagent_*.json"),
                  key=lambda p: p.stat().st_mtime, reverse=True)[:20]
    records = []
    for p in logs:
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            result = d.get("result", {})
            jr = result.get("judge_result", {})
            records.append({
                "run_id": d.get("run_id", p.stem),
                "role_name": result.get("role_name", "未知角色"),
                "role_type": result.get("role_type", ""),
                "total_turns": result.get("total_turns", 0),
                "total_score": jr.get("total_score", 0),
                "grade": jr.get("grade", "N/A"),
                "problems_count": len(jr.get("problems", [])),
                "timestamp": p.stat().st_mtime
            })
        except Exception:
            pass
    return ok(records)


@app.route("/api/health", methods=["GET"])
def health():
    return ok({
        "status": "running",
        "llm_configured": bool(llm.api_key),
        "rag_docs": len(rag.get_all_documents()),
        "dialogs_count": len(list(LOG_DIR.glob("*.json"))),
        "model": llm.model
    })


if __name__ == "__main__":
    print("=" * 60)
    print("  复杂指令多轮对话评测系统")
    PORT = int(os.environ.get("PORT", 5220))
    print(f"  访问: http://localhost:{PORT}")
    print("=" * 60)
    app.run(debug=False, host="0.0.0.0", port=PORT)
