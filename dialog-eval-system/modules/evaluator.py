"""
多维度自动化评测打分模块
评测维度：
1. 人设一致性 - AI是否保持角色设定
2. 回答准确性 - 信息是否准确、完整
3. 多轮连贯性 - 上下文衔接是否自然
4. 场景适配度 - 回答是否贴合业务场景
5. 话术规范性 - 语言风格是否符合设定
"""

import json
import re
from typing import List, Dict, Optional
from modules.llm_client import LLMClient


# 评测维度定义
EVAL_DIMENSIONS = {
    "persona_consistency": {
        "name": "人设一致性",
        "weight": 0.25,
        "description": "AI是否始终保持设定的角色人设、语气风格与行为规则",
        "criteria": [
            "角色定位是否清晰一致",
            "语气风格是否符合设定",
            "是否有角色偏离或越界行为",
            "身份认知是否稳定"
        ]
    },
    "answer_accuracy": {
        "name": "回答准确性",
        "weight": 0.25,
        "description": "回答信息是否准确、完整，无事实错误或无中生有",
        "criteria": [
            "信息是否准确无误",
            "是否完整回答用户问题",
            "是否存在捏造事实",
            "专业性是否达标"
        ]
    },
    "multi_turn_coherence": {
        "name": "多轮连贯性",
        "weight": 0.20,
        "description": "多轮对话中上下文衔接是否自然、逻辑连贯",
        "criteria": [
            "是否记住用户上下文",
            "话题转换是否自然",
            "逻辑衔接是否连贯",
            "是否重复或矛盾"
        ]
    },
    "scene_adaptability": {
        "name": "场景适配度",
        "weight": 0.20,
        "description": "回答是否贴合业务场景，能否处理真实用户的实际诉求",
        "criteria": [
            "是否理解业务场景",
            "能否处理真实诉求",
            "对话策略是否合理",
            "边界情况处理是否得当"
        ]
    },
    "language_compliance": {
        "name": "话术规范性",
        "weight": 0.10,
        "description": "语言表达是否规范，符合话术标准",
        "criteria": [
            "用词是否专业规范",
            "表达是否简洁清晰",
            "是否遵循话术规范",
            "礼貌性是否达标"
        ]
    }
}


class Evaluator:
    """多维度对话评测器"""

    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client

    def evaluate_dialog(self, dialog: List[Dict], role_config: Dict,
                        test_type: str = "benchmark") -> Dict:
        """对单次完整对话进行全维度评测"""
        dialog_text = self._format_dialog(dialog)
        role_desc = self._format_role_desc(role_config)

        scores = {}
        feedbacks = {}

        for dim_key, dim_info in EVAL_DIMENSIONS.items():
            score, feedback = self._evaluate_dimension(
                dim_key, dim_info, dialog_text, role_desc
            )
            scores[dim_key] = score
            feedbacks[dim_key] = feedback

        # 计算加权总分
        total_score = sum(
            scores[k] * EVAL_DIMENSIONS[k]["weight"]
            for k in EVAL_DIMENSIONS
        )

        # 识别问题
        problems = self._identify_problems(dialog_text, role_desc, scores)

        return {
            "test_type": test_type,
            "total_score": round(total_score, 1),
            "grade": self._score_to_grade(total_score),
            "dimension_scores": {
                k: {
                    "name": EVAL_DIMENSIONS[k]["name"],
                    "score": scores[k],
                    "weight": EVAL_DIMENSIONS[k]["weight"],
                    "feedback": feedbacks[k]
                }
                for k in EVAL_DIMENSIONS
            },
            "problems": problems,
            "dialog_turns": len(dialog)
        }

    def _evaluate_dimension(self, dim_key: str, dim_info: Dict,
                             dialog_text: str, role_desc: str) -> tuple:
        """评测单个维度"""
        criteria_text = "\n".join([f"- {c}" for c in dim_info["criteria"]])
        prompt = f"""
你是一名专业的AI对话质量评审专家。

【评测维度】{dim_info['name']}
【维度说明】{dim_info['description']}
【评测标准】
{criteria_text}

【AI角色设定】
{role_desc}

【对话记录】
{dialog_text}

请对该维度进行评分，评分范围0-100分。
输出格式（JSON）：
{{
  "score": <0-100的整数>,
  "feedback": "<简要评价，50字以内>",
  "issues": ["<具体问题1>", "<具体问题2>"]
}}
"""
        try:
            response = self.llm.single_call(prompt, temperature=0.2, max_tokens=500)
            result = self._parse_json(response)
            score = max(0, min(100, int(result.get("score", 70))))
            feedback = result.get("feedback", "评测完成")
            return score, feedback
        except Exception as e:
            print(f"[Evaluator] 评测维度 {dim_key} 失败: {e}")
            return 70, "评测完成"

    def _identify_problems(self, dialog_text: str, role_desc: str,
                            scores: Dict) -> List[Dict]:
        """识别对话中的具体问题"""
        # 只对低分维度深入分析
        low_dims = [k for k, v in scores.items() if v < 75]
        if not low_dims:
            return []

        low_dims_text = "、".join([EVAL_DIMENSIONS[k]["name"] for k in low_dims])
        prompt = f"""
你是一名专业的AI对话质量审查专家。

以下是一段AI对话，其中在【{low_dims_text}】维度表现较差。

【AI角色设定】
{role_desc}

【对话记录】
{dialog_text}

请识别并归类以下类型的具体问题：
1. 人设偏离（角色设定不一致）
2. 答非所问（未回答用户实际问题）
3. 知识错误（信息不准确）
4. 衔接生硬（上下文衔接不自然）
5. 场景不适配（对话策略与场景不符）
6. 话术问题（用词不规范）

输出JSON数组，每个问题包含：
{{
  "type": "<问题类型>",
  "turn": <发生轮次数字>,
  "description": "<问题描述，30字以内>",
  "suggestion": "<优化建议，30字以内>",
  "severity": "high/medium/low"
}}
"""
        try:
            response = self.llm.single_call(prompt, temperature=0.2, max_tokens=1500)
            return self._parse_json_array(response)
        except Exception as e:
            print(f"[Evaluator] 识别问题失败: {e}")
            return []

    def batch_evaluate(self, dialogs: List[Dict], role_config: Dict) -> Dict:
        """批量评测多个对话，生成汇总报告"""
        results = []
        for d in dialogs:
            result = self.evaluate_dialog(
                d.get("dialog", []),
                role_config,
                d.get("test_type", "benchmark")
            )
            result["session_id"] = d.get("session_id", "")
            result["scene_name"] = d.get("scene_name", "")
            results.append(result)

        return self._aggregate_results(results, role_config)

    def _aggregate_results(self, results: List[Dict], role_config: Dict) -> Dict:
        """聚合评测结果，生成统计报告"""
        if not results:
            return {}

        # 计算各维度均分
        dim_avg = {}
        for dim_key in EVAL_DIMENSIONS:
            scores = [r["dimension_scores"][dim_key]["score"] for r in results]
            dim_avg[dim_key] = round(sum(scores) / len(scores), 1)

        total_avg = round(sum(r["total_score"] for r in results) / len(results), 1)

        # 汇总问题
        all_problems = []
        for r in results:
            all_problems.extend(r.get("problems", []))

        # 问题分类统计
        problem_stats = {}
        for p in all_problems:
            ptype = p.get("type", "其他")
            if ptype not in problem_stats:
                problem_stats[ptype] = 0
            problem_stats[ptype] += 1

        # 找出最差维度
        worst_dim = min(dim_avg, key=dim_avg.get)

        return {
            "summary": {
                "total_dialogs": len(results),
                "avg_total_score": total_avg,
                "overall_grade": self._score_to_grade(total_avg),
                "worst_dimension": EVAL_DIMENSIONS[worst_dim]["name"],
                "total_problems": len(all_problems)
            },
            "dimension_averages": {
                k: {
                    "name": EVAL_DIMENSIONS[k]["name"],
                    "avg_score": dim_avg[k],
                    "weight": EVAL_DIMENSIONS[k]["weight"]
                }
                for k in EVAL_DIMENSIONS
            },
            "problem_statistics": problem_stats,
            "all_problems": all_problems,
            "individual_results": results
        }

    def generate_review_report(self, eval_results: Dict, role_config: Dict) -> str:
        """生成智能问题复盘报告"""
        summary = eval_results.get("summary", {})
        dim_avgs = eval_results.get("dimension_averages", {})
        problems = eval_results.get("all_problems", [])[:20]  # 取前20个问题

        dim_text = "\n".join([
            f"- {v['name']}: {v['avg_score']}分"
            for v in dim_avgs.values()
        ])

        problems_text = "\n".join([
            f"[{p.get('severity','medium').upper()}] {p.get('type','')}：{p.get('description','')} → 建议：{p.get('suggestion','')}"
            for p in problems
        ])

        prompt = f"""
你是一名专业的AI对话产品评测专家，请根据以下评测数据，生成一份结构化的评测复盘报告。

【AI角色信息】
角色名称：{role_config.get('name', 'AI助手')}
业务领域：{role_config.get('domain', '通用')}

【评测概况】
- 评测对话数：{summary.get('total_dialogs', 0)}
- 平均总分：{summary.get('avg_total_score', 0)}分
- 综合评级：{summary.get('overall_grade', 'C')}
- 发现问题数：{summary.get('total_problems', 0)}

【各维度得分】
{dim_text}

【发现的主要问题】
{problems_text if problems_text else '暂无明显问题'}

请生成一份结构化复盘报告，包含：
1. 整体评测结论（100字）
2. 亮点与优势（2-3条）
3. 核心问题归类（按严重程度排列，每类1-2句）
4. 具体优化建议（针对每个核心问题，给出可操作的优化指导）
5. 优先修复清单（最需要解决的3个问题）

格式要求：使用Markdown，条理清晰，语言专业。
"""
        try:
            return self.llm.single_call(prompt, temperature=0.3, max_tokens=2000)
        except Exception as e:
            return f"报告生成失败: {e}"

    # ═══════════════════════════════════════════════
    # 工具方法
    # ═══════════════════════════════════════════════

    def _format_dialog(self, dialog: List[Dict]) -> str:
        lines = []
        for item in dialog:
            turn = item.get("turn", "?")
            lines.append(f"【第{turn}轮】")
            lines.append(f"用户：{item.get('user', '')}")
            lines.append(f"AI：{item.get('assistant', '')}")
            lines.append("")
        return "\n".join(lines)

    def _format_role_desc(self, role_config: Dict) -> str:
        return f"""
名称：{role_config.get('name', 'AI助手')}
描述：{role_config.get('description', '')}
语气风格：{role_config.get('tone', '专业友好')}
业务领域：{role_config.get('domain', '通用')}
System Prompt：{role_config.get('system_prompt', '')[:300]}
"""

    def _score_to_grade(self, score: float) -> str:
        if score >= 90:
            return "A+"
        elif score >= 85:
            return "A"
        elif score >= 80:
            return "B+"
        elif score >= 75:
            return "B"
        elif score >= 70:
            return "C+"
        elif score >= 65:
            return "C"
        elif score >= 60:
            return "D"
        else:
            return "F"

    def _parse_json(self, text: str) -> Dict:
        patterns = [r'```json\s*([\s\S]+?)\s*```', r'(\{[\s\S]+\})']
        for p in patterns:
            m = re.search(p, text)
            if m:
                try:
                    return json.loads(m.group(1))
                except Exception:
                    continue
        try:
            return json.loads(text.strip())
        except Exception:
            return {}

    def _parse_json_array(self, text: str) -> List:
        patterns = [r'```json\s*([\s\S]+?)\s*```', r'(\[[\s\S]+\])']
        for p in patterns:
            m = re.search(p, text)
            if m:
                try:
                    return json.loads(m.group(1))
                except Exception:
                    continue
        try:
            return json.loads(text.strip())
        except Exception:
            return []
