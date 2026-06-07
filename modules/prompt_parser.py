"""
Prompt结构化解析器
支持从Markdown格式或自由文本中提取结构化字段
"""

import re
from typing import Dict, List, Optional


class PromptParser:
    """Prompt解析器——将非结构化Prompt文本解析为结构化字段"""

    # 角色类型关键词映射
    ROLE_TYPE_KEYWORDS = {
        "sales": ["销售", "推销", "卖", "产品推荐", "营销", "成单", "转化"],
        "customer_service": ["客服", "服务", "咨询", "解答", "帮助", "售后", "投诉"],
        "appointment": ["预约", "挂号", "订座", "安排时间", "schedule"],
        "survey": ["调研", "问卷", "调查", "反馈", "采访"],
        "collection": ["催收", "还款", "欠款", "逾期", "贷款"],
        "delivery": ["快递", "外卖", "配送", "送达", "物流"],
        "hr": ["招聘", "面试", "人事", "入职", "候选人"],
        "education": ["课程", "培训", "学习", "老师", "教学"],
        "insurance": ["保险", "理赔", "保单", "投保"],
        "medical": ["医生", "问诊", "健康", "看病", "医疗"],
    }

    def parse(self, prompt_text: str) -> Dict:
        """解析Prompt文本，返回结构化字段"""
        if not prompt_text or not prompt_text.strip():
            return self._empty_result()

        result = {
            "_raw": prompt_text,
            "role": "",
            "task": "",
            "opening_line": "",
            "call_flow": [],
            "knowledge": [],
            "constraints": [],
            "evaluation": [],
            "role_type": "general",
            "entities": {},
        }

        # 尝试按Markdown标题格式解析
        sections = self._split_by_headings(prompt_text)

        # 提取各字段
        result["role"] = self._extract_role(prompt_text, sections)
        result["task"] = self._extract_task(prompt_text, sections)
        result["opening_line"] = self._extract_opening_line(prompt_text, sections)
        result["call_flow"] = self._extract_call_flow(prompt_text, sections)
        result["knowledge"] = self._extract_knowledge(prompt_text, sections)
        result["constraints"] = self._extract_constraints(prompt_text, sections)
        result["evaluation"] = self._extract_evaluation(prompt_text, sections)
        result["role_type"] = self._infer_role_type(result["role"] + " " + result["task"])

        return result

    def _split_by_headings(self, text: str) -> Dict[str, str]:
        """按Markdown标题分割文本"""
        sections = {}
        current_heading = "_body"
        current_content = []

        for line in text.split("\n"):
            heading_match = re.match(r'^(#{1,3})\s+(.+)$', line)
            if heading_match:
                # 保存上一节
                sections[current_heading] = "\n".join(current_content).strip()
                current_heading = heading_match.group(2).strip()
                current_content = []
            else:
                current_content.append(line)

        # 保存最后一节
        sections[current_heading] = "\n".join(current_content).strip()
        return sections

    def _extract_role(self, text: str, sections: Dict) -> str:
        """提取角色定义"""
        # 从sections中查找
        for key in ["角色定义", "角色", "Role", "角色设定"]:
            if key in sections:
                return sections[key][:200]

        # 从文本中查找
        patterns = [
            r'你是一名(.+?)[。\n]',
            r'你是(.+?)[。\n]',
            r'角色[：:](.+?)[。\n]',
        ]
        for p in patterns:
            m = re.search(p, text)
            if m:
                return m.group(1).strip()
        return ""

    def _extract_task(self, text: str, sections: Dict) -> str:
        """提取任务描述"""
        for key in ["任务", "Task", "目标", "Goal", "任务描述"]:
            if key in sections:
                return sections[key][:300]
        return ""

    def _extract_opening_line(self, text: str, sections: Dict) -> str:
        """提取开场白"""
        for key in ["开场白", "Opening", "第一句话", "问候语"]:
            if key in sections:
                line = sections[key].strip()
                # 取第一行
                return line.split("\n")[0][:100]

        # 查找"开场白"关键词
        m = re.search(r'开场白[：:]\s*(.+?)(?:\n|$)', text)
        if m:
            return m.group(1).strip()
        return ""

    def _extract_call_flow(self, text: str, sections: Dict) -> List[str]:
        """提取通话流程步骤"""
        for key in ["流程", "Flow", "通话流程", "对话流程", "步骤"]:
            if key in sections:
                content = sections[key]
                steps = []
                for line in content.split("\n"):
                    line = line.strip()
                    if re.match(r'^[\d\-*\s]+', line):
                        steps.append(re.sub(r'^[\d\-*\s]+', '', line).strip())
                if steps:
                    return steps

        # 查找数字编号的步骤
        steps = re.findall(r'^\s*[\d]+\.?\s*(.+?)$', text, re.MULTILINE)
        return steps[:10]

    def _extract_knowledge(self, text: str, sections: Dict) -> List[Dict]:
        """提取知识点"""
        for key in ["知识", "Knowledge", "知识点", "业务知识", "FAQ"]:
            if key in sections:
                content = sections[key]
                items = []
                for line in content.split("\n"):
                    line = line.strip()
                    if line and not line.startswith('#'):
                        items.append({"point": line})
                return items

        # 查找Q&A格式
        qa_pattern = re.compile(r'(?:Q|问)[：:]\s*(.+?)\s*(?:A|答)[：:]\s*(.+?)(?=\n(?:Q|问)|$)', re.DOTALL)
        qa_matches = qa_pattern.findall(text)
        if qa_matches:
            return [{"question": q.strip(), "answer": a.strip()} for q, a in qa_matches]

        return []

    def _extract_constraints(self, text: str, sections: Dict) -> List[str]:
        """提取约束条件"""
        for key in ["约束", "Constraints", "限制", "注意事项", "规范"]:
            if key in sections:
                content = sections[key]
                constraints = []
                for line in content.split("\n"):
                    line = line.strip()
                    if line and not line.startswith('#'):
                        constraints.append(line)
                return constraints

        # 查找"不能"、"禁止"、"必须"等关键词
        constraints = []
        for line in text.split("\n"):
            if re.search(r'(不能|禁止|不得|不许|必须|务必|一定)', line):
                constraints.append(line.strip())
        return constraints[:10]

    def _extract_evaluation(self, text: str, sections: Dict) -> List[str]:
        """提取评测标准"""
        for key in ["评测", "Evaluation", "评估", "评分标准", "成功标准"]:
            if key in sections:
                content = sections[key]
                items = []
                for line in content.split("\n"):
                    line = line.strip()
                    if line and not line.startswith('#'):
                        items.append(line)
                return items
        return []

    def _infer_role_type(self, text: str) -> str:
        """推断角色类型"""
        text_lower = text.lower()
        for role_type, keywords in self.ROLE_TYPE_KEYWORDS.items():
            for kw in keywords:
                if kw in text:
                    return role_type
        return "general"

    def build_agent_prompt(self, parsed_prompt: Dict, agent_type: str = "subject") -> str:
        """为指定类型的Agent构建系统提示词"""
        if agent_type == "subject":
            return self._build_subject_prompt(parsed_prompt)
        elif agent_type == "tester":
            return self._build_tester_prompt(parsed_prompt)
        elif agent_type == "judge":
            return self._build_judge_prompt(parsed_prompt)
        else:
            return parsed_prompt.get("_raw", "")

    def _build_subject_prompt(self, parsed: Dict) -> str:
        """构建被测Agent的Prompt"""
        return parsed.get("_raw", "")

    def _build_tester_prompt(self, parsed: Dict) -> str:
        """构建测试Agent（Red Team）的Prompt"""
        role_type = parsed.get("role_type", "general")
        persona = self._get_tester_persona(role_type)

        return f"""你是一名{role_type}领域的测试用户，正在接听AI的电话。

你的角色设定：
{persona['persona']}

你的任务：
- 模拟真实用户的反应，测试AI的能力和边界
- 根据当前对话阶段调整策略（配合→追问→质疑→施压）
- 保持真实感，不要暴露你是在测试

重要：你就是一个真实的人，只输出你说的话，不要任何解释。"""

    def _get_tester_persona(self, role_type: str) -> Dict:
        """获取测试者人设"""
        personas = {
            "sales": {
                "user_type": "潜在客户",
                "persona": "你是一个对产品有一定兴趣但不确定的潜在客户。你会问价格、功能、对比竞品，有时会犹豫不决。"
            },
            "customer_service": {
                "user_type": "咨询用户",
                "persona": "你是一个有问题需要咨询的用户。你可能着急、可能耐心，会有各种疑问和要求。"
            },
            "general": {
                "user_type": "普通用户",
                "persona": "你是一个普通用户，接到了AI的电话。你可能会配合、可能会拒绝、可能会问各种问题。"
            },
        }
        return personas.get(role_type, personas["general"])

    def _build_judge_prompt(self, parsed: Dict) -> str:
        """构建裁判Agent的Prompt"""
        return """你是一名专业的AI对话质量评审专家。

你的任务：
1. 对对话进行多维度评分
2. 识别具体问题并定位到Prompt中的句子
3. 给出可操作的优化建议
4. 设计回归验证场景

评分维度：
- 人设一致性（25%）：AI是否保持角色设定
- 回答准确性（25%）：信息是否准确完整
- 多轮连贯性（20%）：上下文衔接是否自然
- 场景适配度（20%）：是否贴合业务场景
- 话术规范性（10%）：语言风格是否符合设定

输出格式：标准JSON，包含scores、problems、prompt_improvements等字段。"""

    def _empty_result(self) -> Dict:
        return {
            "_raw": "",
            "role": "",
            "task": "",
            "opening_line": "",
            "call_flow": [],
            "knowledge": [],
            "constraints": [],
            "evaluation": [],
            "role_type": "general",
            "entities": {},
        }
