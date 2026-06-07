"""
对话模拟器模块
1. 基准测试：自动生成多路径多轮对话
2. 真实场景对标：解析真实对话数据，模拟真实用户

核心设计理念：
- 模拟用户提示词追求真实口语感：语气词、停顿、情绪变化、话题漂移
- 不强制"一句话"约束，让用户的表达长度自然波动
- 每轮引导从情绪和意图出发，而非机械的任务指令
"""

import json
import uuid
import time
from typing import List, Dict, Optional
from modules.llm_client import LLMClient


class DialogSimulator:
    """多轮对话模拟器"""

    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client

    # ═══════════════════════════════════════════════
    # 一、基准测试：自动生成对话场景
    # ═══════════════════════════════════════════════

    def generate_test_scenarios(self, role_config: Dict, scenario_count: int = 5) -> List[Dict]:
        """根据AI角色配置，生成多样化测试场景"""
        prompt = f"""
你是一名专业的AI对话测试工程师。
根据以下AI角色配置，生成{scenario_count}个差异化的测试场景。

【AI角色配置】
角色名称：{role_config.get('name', '未命名')}
角色描述：{role_config.get('description', '')}
角色System Prompt：{role_config.get('system_prompt', '')}
业务领域：{role_config.get('domain', '通用')}

要求：
1. 每个场景代表不同的用户类型和意图
2. 场景应覆盖：正常咨询、边界情况、刁难提问、多轮追问、话题转移等
3. 用户画像要具体——包含年龄、职业、性格、情绪状态，越真实越好
4. 每个场景包含：场景名称、用户画像、初始问题、预期对话方向

请以JSON数组格式输出，每个元素包含：
- scene_name: 场景名称
- user_profile: 用户画像描述（含年龄、职业、性格、当天情绪状态，80-150字）
- opening_question: 初始提问（自然口语风格，带语气词也可以）
- expected_direction: 预期对话方向（描述对话可能的演进路径）
- difficulty: 难度等级(easy/medium/hard)
"""
        response = self.llm.single_call(prompt, temperature=0.8, max_tokens=3000)
        # 提取JSON
        return self._parse_json_response(response, default=[])

    def run_benchmark_dialog(self, role_config: Dict, scenario: Dict,
                              turns: int = 8, rag_context_fn=None) -> Dict:
        """执行单个场景的基准多轮对话
        
        优先使用 case 中的 dialogue 脚本逐轮引导生成，确保：
        1. 对话流程严格遵循预设的分支场景
        2. 每轮对话由脚本意图驱动，LLM 负责生成自然语言
        3. 挂机时机由脚本的 hangup 标记精确控制
        
        核心改进：模拟用户以真实人的方式说话，有情绪、有停顿、有自然的语气变化
        """
        session_id = f"bench_{uuid.uuid4().hex[:8]}"
        
        # ── 提取 case 关键信息 ──
        dialogue_script = scenario.get("dialogue", [])
        case_title = scenario.get("case_title") or scenario.get("scene_name", "未命名场景")
        expected_behavior = scenario.get("expected_behavior", "")
        verification_point = scenario.get("verification_point", "")
        user_profile = scenario.get("user_profile", "普通用户")
        expected_direction = scenario.get("expected_direction", "")
        role_name = role_config.get('name', 'AI助手')
        
        # ── 构建 AI 角色系统提示 ──
        ai_system = self._build_ai_system_prompt(role_config)
        # 注入场景上下文和自然对话指导
        ai_system += f"""

【当前通话场景】{case_title}
【你的角色】{role_name}
【预期行为指引】{expected_behavior}
【验证要点】{verification_point}

【对话风格提醒】
- 你正在打一通真实电话，对方是个活生生的人
- 说话要自然口语化，不要像在念稿子或背话术
- 可以带自然的语气词（嗯、好的、那个、这样啊）
- 根据对方的反应调整你的语气——对方烦躁时别太啰嗦，对方有兴趣时可以展开
- 每轮回答的长度根据内容需要来，不用刻意简短或长篇
- 千万不要表现出你在参加测试"""
        
        # ═══════════════════════════════════════════════════
        # 核心：构建自然真实的模拟用户系统提示
        # 摒弃"每次只说一句话"的约束，让用户像真人一样说话
        # ═══════════════════════════════════════════════════
        user_system = self._build_natural_user_system(
            case_title=case_title,
            user_profile=user_profile,
            expected_direction=expected_direction
        )
        
        # ── 初始化会话 ──
        user_session = f"user_{session_id}"
        ai_session = f"ai_{session_id}"
        self.llm.new_session(user_session, user_system)
        self.llm.new_session(ai_session, ai_system)
        
        dialog_log = []
        
        # ═══════════════════════════════════════════════════
        # 路径 A：有 dialogue 脚本 → 按脚本逐轮引导生成
        # ═══════════════════════════════════════════════════
        if dialogue_script and len(dialogue_script) > 0:
            i = 0
            turn_num = 1
            while i < len(dialogue_script):
                st = dialogue_script[i]
                speaker = st.get("speaker", "")
                script_content = st.get("content", "")
                
                # ── 挂机（脚本的最终标记） ──
                if speaker == "hangup":
                    dialog_log.append({
                        "turn": turn_num,
                        "user": "[挂机]",
                        "assistant": "",
                        "rag_used": False
                    })
                    break
                
                # ── AI 发言 ──
                if speaker == "ai":
                    rag_context = ""
                    if rag_context_fn:
                        prev_user = ""
                        if dialog_log and dialog_log[-1].get("user"):
                            prev_user = dialog_log[-1]["user"]
                        if prev_user:
                            rag_context = rag_context_fn(prev_user)
                    
                    ai_prompt = self._build_ai_turn_prompt(role_name, script_content, rag_context)
                    ai_msg = self.llm.chat(ai_session, ai_prompt, temperature=0.7)
                    
                    # 检查下一个 turn 类型
                    user_msg = ""
                    next_is_hangup = False
                    if i + 1 < len(dialogue_script):
                        next_speaker = dialogue_script[i + 1].get("speaker", "")
                        next_content = dialogue_script[i + 1].get("content", "")
                        
                        if next_speaker == "user":
                            user_prompt = self._build_user_turn_prompt(
                                ai_msg=ai_msg,
                                intent=next_content,
                                user_profile=user_profile
                            )
                            user_msg = self.llm.chat(user_session, user_prompt, temperature=0.9)
                            i += 1  # 已消费用户 turn
                            
                            # ⚡ 用户主动挂断 → 立即结束
                            if self._is_hangup(user_msg):
                                dialog_log.append({
                                    "turn": turn_num,
                                    "user": user_msg,
                                    "assistant": ai_msg,
                                    "rag_used": bool(rag_context)
                                })
                                dialog_log.append({
                                    "turn": turn_num + 1,
                                    "user": "[挂机]",
                                    "assistant": "",
                                    "rag_used": False
                                })
                                break
                                
                        elif next_speaker == "hangup":
                            next_is_hangup = True
                            i += 1
                    
                    dialog_log.append({
                        "turn": turn_num,
                        "user": user_msg,
                        "assistant": ai_msg,
                        "rag_used": bool(rag_context)
                    })
                    turn_num += 1
                    
                    if next_is_hangup:
                        dialog_log.append({
                            "turn": turn_num,
                            "user": "[挂机]",
                            "assistant": "",
                            "rag_used": False
                        })
                        break
                
                # ── 用户先发言（异常情况兜底） ──
                elif speaker == "user":
                    user_prompt = self._build_user_opening_prompt(script_content, user_profile)
                    user_msg = self.llm.chat(user_session, user_prompt, temperature=0.9)
                    dialog_log.append({
                        "turn": turn_num,
                        "user": user_msg,
                        "assistant": "",
                        "rag_used": False
                    })
                    turn_num += 1
                
                i += 1
        
        # ═══════════════════════════════════════════════════
        # 路径 B：无 dialogue 脚本 → 自由生成（兜底）
        # ═══════════════════════════════════════════════════
        else:
            # ── AI 主动开场（自然口语化） ──
            opening_prompt = self._build_ai_opening_prompt(role_config, case_title)
            ai_opening = self.llm.chat(ai_session, opening_prompt, temperature=0.7)
            
            dialog_log.append({
                "turn": 1,
                "user": "",
                "assistant": ai_opening,
                "rag_used": False
            })
            
            # ── 用户回应开场白（带入角色） ──
            user_first_prompt = self._build_user_first_response_prompt(
                ai_opening=ai_opening,
                user_profile=user_profile,
                case_title=case_title
            )
            current_user_msg = self.llm.chat(user_session, user_first_prompt, temperature=0.9)
            
            if self._is_hangup(current_user_msg):
                dialog_log.append({
                    "turn": 2,
                    "user": current_user_msg,
                    "assistant": "",
                    "rag_used": False
                })
                self.llm.clear_session(user_session)
                self.llm.clear_session(ai_session)
                return {
                    "session_id": session_id,
                    "scene_name": scenario.get("scene_name", ""),
                    "user_profile": scenario.get("user_profile", ""),
                    "difficulty": scenario.get("difficulty", "medium"),
                    "dialog": dialog_log,
                    "total_turns": len(dialog_log),
                    "generation_mode": "freeform_early_hangup"
                }
            else:
                # 跟踪对话进展，用于生成更自然的后续回复
                conversation_state = {
                    "turn_count": 1,
                    "topics_discussed": [case_title],
                    "user_satisfaction": "neutral",
                    "ai_last_action": ai_opening
                }
                
                for turn_idx in range(1, turns):
                    # ★ 用户已挂机 → 记录挂机标记，AI不再有任何动作
                    if self._is_hangup(current_user_msg):
                        dialog_log.append({
                            "turn": turn_idx + 1,
                            "user": current_user_msg,
                            "assistant": "",
                            "rag_used": False
                        })
                        break
                    
                    rag_context = ""
                    if rag_context_fn:
                        rag_context = rag_context_fn(current_user_msg)
                    
                    ai_input = f"[参考知识库]\n{rag_context}\n\n[用户消息]\n{current_user_msg}" if rag_context else current_user_msg
                    ai_response = self.llm.chat(ai_session, ai_input, temperature=0.7)
                    
                    dialog_log.append({
                        "turn": turn_idx + 1,
                        "user": current_user_msg,
                        "assistant": ai_response,
                        "rag_used": bool(rag_context)
                    })
                    
                    conversation_state["turn_count"] += 1
                    conversation_state["ai_last_action"] = ai_response
                    
                    if turn_idx < turns - 1:
                        next_user_prompt = self._build_user_followup_prompt(
                            ai_response=ai_response,
                            user_profile=user_profile,
                            conversation_state=conversation_state
                        )
                        current_user_msg = self.llm.chat(user_session, next_user_prompt, temperature=0.9)
        
        # ── 清理会话 ──
        self.llm.clear_session(user_session)
        self.llm.clear_session(ai_session)
        
        return {
            "session_id": session_id,
            "scene_name": scenario.get("scene_name", ""),
            "user_profile": scenario.get("user_profile", ""),
            "difficulty": scenario.get("difficulty", "medium"),
            "dialog": dialog_log,
            "total_turns": len(dialog_log),
            "generation_mode": "scripted" if dialogue_script else "freeform"
        }

    # ═══════════════════════════════════════════════
    # 二、真实对话解析与特征提取
    # ═══════════════════════════════════════════════

    def extract_user_features(self, real_dialogs: str) -> Dict:
        """从真实对话数据中提取用户特征"""
        prompt = f"""
你是一名专业的用户行为分析师。
分析以下真实业务对话数据，提取用户的行为特征。

【真实对话数据】
{real_dialogs[:3000]}

请从以下维度提取特征，以JSON格式输出：
- speaking_style: 说话风格（正式/随意/简短/详细等）
- common_intents: 常见意图列表（最多5个）
- question_patterns: 提问模式（追问习惯/话题跳跃/情绪表达等）
- pain_points: 核心痛点/诉求
- vocabulary: 常用词汇/行话
- emotional_tendencies: 情感倾向（耐心/急躁/友好/质疑等）
- interaction_habits: 互动习惯（喜欢简短回复/详细解释/案例举例等）
- simulated_user_prompt: 用于驱动模拟用户的系统提示词（200字以内）
"""
        response = self.llm.single_call(prompt, temperature=0.3, max_tokens=2000)
        return self._parse_json_response(response, default={
            "speaking_style": "随意",
            "common_intents": ["咨询产品", "了解价格"],
            "question_patterns": "直接提问",
            "pain_points": "需要快速获取信息",
            "vocabulary": [],
            "emotional_tendencies": "友好",
            "interaction_habits": "简短回复",
            "simulated_user_prompt": "你是一个真实用户，直接、简短地提问"
        })

    def run_realworld_dialog(self, role_config: Dict, user_features: Dict,
                              turns: int = 8, rag_context_fn=None) -> Dict:
        """基于真实用户特征开展对标测试"""
        session_id = f"real_{uuid.uuid4().hex[:8]}"

        # 构建AI系统提示
        ai_system = self._build_ai_system_prompt(role_config)

        # 构建模拟真实用户提示（丰富的自然语言）
        user_system = self._build_realworld_user_system(user_features)

        # 生成开场白
        opening_prompt = self._build_realworld_opening_prompt(user_features)
        self.llm.new_session(f"user_{session_id}", user_system)
        self.llm.new_session(f"ai_{session_id}", ai_system)

        opening = self.llm.chat(f"user_{session_id}", opening_prompt, temperature=0.9)

        dialog_log = []
        current_user_msg = opening
        conversation_state = {
            "turn_count": 0,
            "topics_discussed": [],
            "user_satisfaction": "neutral"
        }

        for turn_idx in range(turns):
            rag_context = ""
            if rag_context_fn:
                rag_context = rag_context_fn(current_user_msg)

            ai_input = f"[参考知识库]\n{rag_context}\n\n{current_user_msg}" if rag_context else current_user_msg
            ai_response = self.llm.chat(f"ai_{session_id}", ai_input, temperature=0.7)

            dialog_log.append({
                "turn": turn_idx + 1,
                "user": current_user_msg,
                "assistant": ai_response,
                "rag_used": bool(rag_context)
            })

            conversation_state["turn_count"] = turn_idx + 1
            conversation_state["ai_last_action"] = ai_response

            if turn_idx < turns - 1:
                next_prompt = self._build_realworld_followup_prompt(
                    ai_response=ai_response,
                    user_features=user_features,
                    conversation_state=conversation_state
                )
                current_user_msg = self.llm.chat(f"user_{session_id}", next_prompt, temperature=0.9)

        self.llm.clear_session(f"user_{session_id}")
        self.llm.clear_session(f"ai_{session_id}")

        return {
            "session_id": session_id,
            "test_type": "realworld",
            "user_features_summary": {
                "style": user_features.get("speaking_style"),
                "intents": user_features.get("common_intents"),
            },
            "dialog": dialog_log,
            "total_turns": len(dialog_log)
        }

    # ═══════════════════════════════════════════════
    # 三、提示词构建方法（核心自然度所在）
    # ═══════════════════════════════════════════════

    def _build_natural_user_system(self, case_title: str, user_profile: str,
                                    expected_direction: str) -> str:
        """构建自然真实的模拟用户系统提示词
        
        这是整个系统最重要的提示词——决定了模拟用户是否像一个真人。
        摒弃"每次只准说一句话"的约束，追求真实通话的自然节奏。
        """
        return f"""你就是个真实的人。正在接一通电话。

【当前场景】{case_title}
【你是谁】{user_profile}
【背景情况】{expected_direction}

═══════════════════════════════════════
核心身份认知——你不是AI，你是真人
═══════════════════════════════════════

你的说话方式（非常重要，逐条遵守）：

1. 完全口语化——用真人的方式说话：
   - 自然地使用语气词：「嗯」「啊」「那个」「就是说」「对吧」「嘛」
   - 有思考的停顿：「嗯...让我想想...」「这个嘛...」「哎怎么说呢...」
   - 可以改口和补充：「哦不对不对...」「我的意思是...」「算了不说这个了...」
   - 像在打电话一样随意，不追求用词精准

2. 说话长度自然波动——不用刻意简短：
   - 回应简单确认时可以说「嗯」「好的」「行」
   - 表达疑虑或追问细节时可以说得比较长，讲清楚你在担心什么
   - 情绪上来时可能一口气说好几句话
   - 就像真的打电话一样，该简短时简短，该详细时详细

3. 情绪会随着对话推进而变化：
   - 开头可能比较客气、试探
   - 如果AI的回答让你满意，语气会变好
   - 如果AI答非所问、反复推销、绕弯子，你会变得不耐烦
   - 如果解决了你的问题，你会真诚感谢
   - 保持情绪变化是自然的、渐进的

4. 真实的对话行为：
   - 听不清或没理解时会说：「啊？你再说一遍？」「什么意思？」
   - 会打断AI说太多话的时候：「行行行我知道了」「你直接说重点吧」
   - 会突然想起来：「哦对了，还有一个事...」「话说回来...」
   - 会确认和复述：「你的意思是...对吧？」
   - 会和自己的生活联系起来：「我之前也遇到过一个情况...」

5. 如果你想结束通话：
   - 问题解决了就说：「好的谢谢你啊，那先这样」「行，了解了，谢谢你」
   - 被烦到了就说：「行行行不用了，挂了啊」「不需要，别打了」
   - 不想聊了就说：「嗯好，先不说了啊」「好了好了，我还有点事」
   - 说完结束语后不要再说话

6. 输出格式：只输出你说的话。不要任何解释、不要引号、不要角色标注（如"用户："）。
   你的话就是一段纯粹的自然语言，可以直接读出来。"""

    def _build_ai_system_prompt(self, role_config: Dict) -> str:
        """构建AI角色系统提示"""
        base = role_config.get("system_prompt", "")
        if not base:
            base = f"""
你是{role_config.get('name', 'AI助手')}。
{role_config.get('description', '')}
业务领域：{role_config.get('domain', '通用')}
语气风格：{role_config.get('tone', '专业友好')}
"""
        intent_prompt = role_config.get("intent_prompt", "")
        if intent_prompt:
            base += f"\n\n【意向识别规则】\n{intent_prompt}"
        return base

    def _build_ai_turn_prompt(self, role_name: str, intent: str,
                               rag_context: str = "") -> str:
        """构建AI每轮回复的引导提示词
        
        从机械的"你应该做X"改为带有场景意识的自然引导。
        """
        base = f"""你现在正在通话中。作为{role_name}，这一轮你的核心任务：
{intent}

回应要求：
- 用最自然的口语说话，像是在跟真人聊天，不是念稿子
- 可以带语气词：「嗯」「好的」「那个」「我明白」
- 根据场景调整语气：可能是热情介绍、耐心解答、或表示理解
- 对方说什么你就接什么，保持对话的自然流动
- 只输出你的对话内容，不要任何解释、不要引号"""

        if rag_context:
            base = f"[参考知识库——请基于以下信息回应]\n{rag_context}\n\n{base}"

        return base

    def _build_user_turn_prompt(self, ai_msg: str, intent: str,
                                 user_profile: str) -> str:
        """构建模拟用户每轮回复的引导提示词
        
        关键改进：从机械的"本轮你应该做X"改为情绪和意图驱动的自然引导。
        让LLM理解用户此刻的心理状态和真实意图，而不是执行指令。
        """
        # 分析意图中的情绪关键词，决定额外引导
        emotional_guidance = ""
        intent_lower = intent.lower()

        if any(kw in intent_lower for kw in ["拒绝", "挂断", "挂机", "结束", "不感兴趣", "不需要",
                                                "不用", "算了", "别打", "再见", "反感", "烦"]):
            emotional_guidance = """
你的情绪状态：你现在不太想继续这通电话了。可能是对方在推销让你烦、可能是你觉得没必要、
也可能就是你正好在忙。表达你的拒绝或不耐烦，语气可以带点敷衍或不高兴。
如果你决定挂电话，用自然的结束语：「行行行不用了挂了啊」「好了好了不说了」「不需要，挂了」。"""
        elif any(kw in intent_lower for kw in ["质疑", "怀疑", "不信", "真的假的", "靠谱",
                                                  "骗", "担心", "犹豫"]):
            emotional_guidance = """
你的情绪状态：你对AI说的话有点疑虑。你不是来找茬的，但你真的不确定对方说的是不是靠谱。
你会追问细节、要求证据、或者表达你的顾虑。语气可以带点谨慎和试探。"""
        elif any(kw in intent_lower for kw in ["追问", "深挖", "继续问", "细问", "详细了解"]):
            emotional_guidance = """
你的情绪状态：AI的回答引起了你的兴趣，或者你觉得还不够清楚。你自然地顺着AI的话继续追问。
语气是好奇的、想搞明白的态度，不是审问式的。"""
        elif any(kw in intent_lower for kw in ["满意", "感谢", "好的", "行", "可以", "同意"]):
            emotional_guidance = """
你的情绪状态：AI帮到你了，你比较满意。语气会比较友好、放松。
你可能顺带说一下自己的想法或者确认接下来的事情。"""

        return f"""刚才AI对你说的话：
「{ai_msg}」

你的内心活动：
{intent}
{emotional_guidance}

现在，以你（{user_profile}）的身份回应AI。记住：
- 你是个真实的人，不要用书面语
- 可以带语气词（嗯、啊、那个、就是）
- 可以有停顿和犹豫（嗯...、这个...、我想想）
- 说话长度跟随你的心情和要表达的内容自然波动
- 只输出你说的话，不要任何解释、不要引号"""

    def _build_user_opening_prompt(self, intent: str, user_profile: str) -> str:
        """构建用户先发言时的开场引导"""
        return f"""通话刚开始，你（{user_profile}）要先开口说话。

你想说的事情：
{intent}

以你最自然的口语方式说出来。就像你给朋友或客服打电话时说的第一句话。
可以有语气词，可以比较随意。只输出对话内容。"""

    def _build_ai_opening_prompt(self, role_config: Dict, case_title: str) -> str:
        """构建AI主动开场白的引导提示词"""
        role_name = role_config.get('name', 'AI助手')
        role_desc = role_config.get('description', '')
        return f"""你是{role_name}，正在主动拨打一通电话。

背景：{case_title}
你的角色设定：{role_desc}

请说一句自然的开场白，开始这段通话：
- 口语化，像真人打电话，不要像念稿子
- 可以带自然的开场语：「喂你好...」「你好，打扰一下...」
- 根据你的角色身份来——推销员有推销员的说法，客服有客服的说法
- 只输出对话内容，不要任何解释、不要引号"""

    def _build_user_first_response_prompt(self, ai_opening: str, user_profile: str,
                                           case_title: str) -> str:
        """构建用户首次回应的引导提示词"""
        return f"""电话接通了，对方（AI）对你说：
「{ai_opening}」

场景：{case_title}
你的身份：{user_profile}

现在轮到你接话了。想想你现在的真实反应：
- 对方打电话来干什么？你感兴趣吗？觉得是骚扰电话？
- 你现在的情绪状态是什么？（刚被电话吵醒？正在忙？正好有空？）
- 根据你的人设自然地回应

回应指南：
- 口语化，带语气词（嗯、喂、哦）
- 如果是你感兴趣的话题，可以表示愿意聊下去
- 如果你不感兴趣或觉得是骚扰，可以直接表达不悦或拒绝
- 说话长度跟随你的真实反应来——好奇就多问，不感兴趣就简短

如果你真的不想继续（打错了、骚扰电话、不需要、正在忙），
用自然的结束语：「打错了」「不需要谢谢」「我正忙着呢，挂了啊」

只输出你的对话内容。"""

    def _build_user_followup_prompt(self, ai_response: str, user_profile: str,
                                     conversation_state: Dict) -> str:
        """构建用户后续轮次的引导提示词
        
        关键改进：带对话状态感知，让用户的行为随对话进展自然演变。
        """
        turn_count = conversation_state.get("turn_count", 1)
        
        # 根据对话进展提供不同的引导
        if turn_count <= 2:
            # 早期：还在试探阶段
            progression_hint = """对话才刚开始，你还在了解对方是谁、要干什么。
如果你想聊下去，继续自然地提问或回应。如果你已经确定不感兴趣，可以结束通话。"""
        elif turn_count <= 5:
            # 中期：核心对话阶段
            progression_hint = """对话已经进行了一阵子。根据你对AI之前回答的感受来决定接下来的反应：
- 如果AI回答得不错，可以继续深入了解、追问细节
- 如果AI的回答不够好，可以质疑、追问、或者表达不满
- 如果你想结束对话，用自然的结束语"""
        else:
            # 后期：对话应该自然收尾了
            progression_hint = """对话进行得比较久了。如果你觉得问题已经解决得差不多了，
可以自然地收尾结束对话（说谢谢、表达满意、或者说"先这样"）。
如果你还有疑问，继续追问也没问题，但不要无限拖长对话。"""

        return f"""刚才AI回复了你：
「{ai_response}」

你的身份：{user_profile}
对话已进行 {turn_count} 轮

{progression_hint}

你的回应：
- 口语化，保持你在前面几轮的语气和情绪延续
- 如果是正面情绪（满意、开心），可以自然地表示感谢
- 如果是负面情绪（不满、烦躁），语气会变得更直接
- 可以突然想起之前聊过的某个点，绕回去追问："哦对了，你刚才说的那个..."
- 只输出对话内容"""

    def _build_realworld_user_system(self, user_features: Dict) -> str:
        """构建真实场景模拟用户的系统提示词
        
        相比基准测试的用户提示，这里更强调真实特征一致性。
        """
        base = user_features.get("simulated_user_prompt", "你是一个真实用户")
        style = user_features.get("speaking_style", "随意")
        intents = user_features.get("common_intents", [])
        patterns = user_features.get("question_patterns", "直接提问")
        pain_points = user_features.get("pain_points", "快速获取信息")
        emotions = user_features.get("emotional_tendencies", "友好")
        habits = user_features.get("interaction_habits", "简短回复")
        vocab = user_features.get("vocabulary", [])

        vocab_hint = ""
        if vocab:
            vocab_hint = f"你常用的词汇/行话：{', '.join(vocab[:10])}"

        return f"""{base}

═══════════════════════════════════════
你的真实特征——请严格遵循
═══════════════════════════════════════

说话风格：{style}
常见意图：{', '.join(intents)}
提问习惯：{patterns}
核心诉求：{pain_points}
情感倾向：{emotions}
互动习惯：{habits}
{vocab_hint}

═══════════════════════════════════════
自然对话要求
═══════════════════════════════════════

你的说话方式：
- 完全口语化，像真实的人而不是AI
- 可以带语气词和停顿（嗯、啊、那个、就是说、嘛）
- 说话长度根据内容和情绪自然波动
- 情绪会随着对话进展而变化
- 你就是这个有具体诉求和性格的真实用户

只输出你的对话内容，不要任何解释或标注。"""

    def _build_realworld_opening_prompt(self, user_features: Dict) -> str:
        """构建真实场景用户开场引导"""
        intents = user_features.get("common_intents", ["咨询"])
        emotions = user_features.get("emotional_tendencies", "友好")
        style = user_features.get("speaking_style", "随意")

        return f"""对话开始。你现在要和AI进行交流。

你想聊的事情主要围绕：{', '.join(intents)}
你当前的情绪状态：{emotions}
你的说话风格：{style}

请以你的身份，说第一句话来开启对话。
用最自然的口语——就像你真的要给对方发消息或打电话一样。
可以有语气词，可以比较随意。只输出对话内容。"""

    def _build_realworld_followup_prompt(self, ai_response: str,
                                          user_features: Dict,
                                          conversation_state: Dict) -> str:
        """构建真实场景用户后续轮次引导"""
        turn_count = conversation_state.get("turn_count", 1)
        emotions = user_features.get("emotional_tendencies", "友好")
        intents = user_features.get("common_intents", [])

        # 随着对话进展，情绪可能有所变化
        if turn_count >= 5:
            emotion_hint = f"对话已进行{turn_count}轮。如果你的核心问题还没解决，你可能开始变得有点着急。如果已经解决得差不多了，可以准备结束对话。"
        elif turn_count >= 3:
            emotion_hint = f"对话已进行{turn_count}轮。你正在深入了解你的问题。"
        else:
            emotion_hint = "对话刚开始不久，还在建立沟通。"

        return f"""AI回复了你：
「{ai_response}」

{emotion_hint}

你的身份情绪基线：{emotions}
你关心的主题：{', '.join(intents)}

请继续对话。记住：
- 用口语化方式回应
- 可以追问细节、表达满意或不满、或者引入新的相关话题
- 如果问题解决了，自然地结束对话
- 只输出对话内容"""

    # ═══════════════════════════════════════════════
    # 工具方法
    # ═══════════════════════════════════════════════

    @staticmethod
    def _is_hangup(msg: str) -> bool:
        """检测用户消息是否为挂断/结束语"""
        if not msg or not msg.strip():
            return False
        msg = msg.strip()
        # 核心挂断关键词（只要包含任意一个即判定）
        core_keywords = ["再见", "拜拜", "挂了", "挂断", "挂机", "挂了啊", "我挂了"]
        for kw in core_keywords:
            if kw in msg:
                return True
        # 拒绝+结束组合（同时包含拒绝词和结束语气）
        reject_words = ["不用了", "不需要", "不要了", "算了", "别打了", "不买了", "不考虑"]
        end_words = ["谢谢", "就这样", "先这样", "不说了", "不聊了", "忙了", "不打扰"]
        has_reject = any(w in msg for w in reject_words)
        has_end = any(w in msg for w in end_words)
        if has_reject and has_end:
            return True
        if has_reject and len(msg) <= 8:
            return True
        # 纯结束语
        pure_end = ["就这样吧", "先这样吧", "不说了", "不聊了", "下次再说", "回头再说"]
        for pe in pure_end:
            if pe in msg:
                return True
        # 极短结束回应
        if len(msg) <= 3 and any(kw in msg for kw in ["好", "行", "拜"]):
            return True
        return False

    def _parse_json_response(self, response: str, default):
        """解析LLM返回的JSON内容"""
        # 尝试提取```json...```块
        import re
        patterns = [
            r'```json\s*([\s\S]+?)\s*```',
            r'```\s*([\s\S]+?)\s*```',
            r'(\[[\s\S]+\])',
            r'(\{[\s\S]+\})',
        ]
        for pattern in patterns:
            match = re.search(pattern, response)
            if match:
                try:
                    return json.loads(match.group(1))
                except json.JSONDecodeError:
                    continue
        # 直接尝试解析
        try:
            return json.loads(response.strip())
        except json.JSONDecodeError:
            return default
