"""
BenchmarkEngine - 状态机驱动的基准测试引擎

核心理念：不依赖硬编码例子，而是教会 LLM 用 6 步方法论自己去分析任意 Prompt、穷举所有场景。

六步工作流（由 LLM 自主执行）：
1. 把 prompt 当成状态机来读，识别状态和跳转条件
2. 穷举每个分支节点的"出边"
3. 重点盯住改动点（回归测试思维）
4. 找逻辑冲突和"卡死"风险，造对抗性用例
5. 补"误判类"反向用例
6. 套一层真实通话的"皮"，保证可执行
"""

import json
import re
from typing import List, Dict, Optional


class BenchmarkEngine:
    """状态机驱动的基准测试引擎"""

    def __init__(self, llm_client):
        self.llm = llm_client

    # ═══════════════════════════════════════════════
    # 阶段一：状态机分析
    # ═══════════════════════════════════════════════

    def analyze_state_machine(self, role_config: Dict) -> Dict:
        system_prompt = role_config.get("system_prompt", "")
        role_name = role_config.get("name", "")
        role_domain = role_config.get("domain", "")

        if not system_prompt.strip():
            return self._empty_analysis()

        analysis_prompt = self._build_analysis_prompt(system_prompt, role_name, role_domain)
        response = self.llm.single_call(analysis_prompt, temperature=0.3, max_tokens=4000)
        return self._parse_json(response, default=self._empty_analysis())

    def _build_analysis_prompt(self, prompt_text: str, role_name: str, domain: str) -> str:
        return f"""你是一名顶级的对话系统测试架构师。请将以下对话 Prompt 当作一个状态机来分析。

## 你的分析任务：逐步骤完成以下 6 件事

### 1. 区分两类内容
- **主干流程**（normal flow）：对话按顺序从开始走到结束的路径
- **打断/拦截规则**（interrupt rules）：什么情况下对话应该中断、退出、转人工

### 2. 穷举每个状态的"出边"
对于主干流程中每一个步骤/状态节点，提取：
- 这个状态下有几个分支？（prompt 里每出现一个"如果/当/若/假如/客户如果"就至少一条）
- 每个分支的触发条件是什么？（关键词、客户意图）
- 漏掉任何一个分支，就漏掉一条逻辑

### 3. 枚举所有触发词
对于每条拦截规则，提取所有显式列举的触发词/短语列表。
这些是"字面量级"条件，模型可能识别 A 但漏识别 B。

### 4. 识别逻辑冲突和死锁风险
- prompt 中有没有互相矛盾的规则？
- 有没有会导致对话卡死、无法推进的条件组合？
- 有没有"必须先说完 X"和"Y 情况下立即中断"共存的冲突？

### 5. 识别误判风险
哪些正常的用户表达可能被模型误判为拒绝/触发词？
比如：语气词、犹豫、确认性反问、没听清要求重复等。

### 6. 标记改动/重点区域
如果 prompt 中有明显的规则删除痕迹、版本迭代痕迹、近期修改痕迹，
标记这些区域为重点回归测试区域。

## 被分析的角色信息
- 角色名称：{role_name}
- 业务领域：{domain}

## 被分析的 Prompt
```
{prompt_text}
```

## 输出格式
严格返回纯 JSON 对象（直接从 {{ 开始，不要 ```json 代码块标记，不要任何解释文字）：
{{
  "state_machine": {{
    "main_flow_states": [
      {{"state_id": "唯一标识", "name": "状态名称", "description": "该状态做什么",
        "branches": [
          {{"target_state": "跳转到哪个状态", "trigger_condition": "触发条件描述", "customer_keywords": ["关键词1","关键词2"]}}
        ]}}
    ],
    "interrupt_rules": [
      {{"rule_id": "唯一标识", "rule_name": "规则名称", "trigger_condition": "触发条件描述",
        "trigger_words": ["词1","词2","词3"], "expected_action": "应执行的动作"}}
    ],
    "constraints": [
      {{"desc": "约束描述", "violation_risk": "什么情况下可能违反此约束"}}
    ],
    "deadlock_risks": [
      {{"scenario": "可能导致卡死的场景", "conflicting_rules": ["规则A","规则B"]}}
    ]
  }},
  "logic_conflicts": [
    {{"description": "冲突描述", "involved_rules": ["规则1","规则2"]}}
  ],
  "false_positive_risks": [
    {{"normal_expression": "正常用户表达", "risk_of_misjudgment": "可能被误判为什么"}}
  ],
  "regression_focus": [
    {{"area": "需要重点验证的区域", "reason": "为什么这里是高风险改动点"}}
  ],
  "summary": {{
    "total_main_flow_branches": 数字,
    "total_interrupt_rules": 数字,
    "total_unique_trigger_words": 数字,
    "estimated_cases": 数字,
    "coverage_strategy": "一句话概括测试覆盖策略"
  }}
}}"""

    # ═══════════════════════════════════════════════
    # 阶段二：两阶段生成测试用例（核心改进）
    # ═══════════════════════════════════════════════

    def generate_test_cases(self, role_config: Dict, analysis: Dict = None,
                           num_chapters: int = 7, max_total_cases: int = 30) -> Dict:
        """
        两阶段生成测试用例：
        Stage 1: 生成章节大纲（轻量级，避免 token 截断）
        Stage 2: 为每个章节单独生成详细用例（独立 token 预算）

        解决问题：之前测试用例数量越来越少，因为 DeepSeek-V3 有 8192 token
        输出限制，单个调用中 max_tokens=16384 无效，导致 JSON 被截断。
        两阶段策略让每个 LLM 调用都有完整的 16384 token 预算。

        参数兼容：保持与 app.py 调用 `generate_test_cases(role_config, analysis)` 兼容。
        """
        prompt_text = role_config.get("system_prompt", "") if isinstance(role_config, dict) else str(role_config)
        role_name = role_config.get("name", "") if isinstance(role_config, dict) else ""
        print(f"[BenchmarkEngine] Stage 1: 生成 {num_chapters} 个章节大纲...")
        outlines_prompt = self._build_outlines_prompt(prompt_text, role_config, num_chapters)
        outlines_response = self.llm.single_call(outlines_prompt, temperature=0.7, max_tokens=4096)
        outlines = self._parse_json(outlines_response, default=[])

        if not outlines:
            print("[BenchmarkEngine] 大纲生成失败，使用默认章节")
            outlines = [
                {"chapter_id": f"ch{i}", "title": f"测试章节{i}",
                 "description": "", "key_points": [""], "estimated_cases": 4}
                for i in range(1, num_chapters + 1)
            ]
        print(f"[BenchmarkEngine] Stage 1 完成: {len(outlines)} 个章节")

        all_cases = []
        max_per_chapter = min(8, max(3, max_total_cases // max(len(outlines), 1)))
        for i, chapter in enumerate(outlines):
            ch_name = chapter.get("title", chapter.get("name", f"章节{i+1}"))
            print(f"[BenchmarkEngine] Stage 2 [{i+1}/{len(outlines)}]: {ch_name}...")
            cases_prompt = self._build_cases_for_chapter_prompt(
                prompt_text, role_config, chapter, max_per_chapter
            )
            cases_response = self.llm.single_call(cases_prompt, temperature=0.7, max_tokens=16384)
            cases = self._parse_json(cases_response, default=[])
            # ★ 关键修复：将生成的用例塞回到对应章节中
            chapter["cases"] = cases
            all_cases.extend(cases)
            print(f"  -> 生成 {len(cases)} 个用例，累计 {len(all_cases)} 个")

        # ★ 如果总用例超出上限，从后往前裁剪章节中的用例
        total_in_chapters = sum(len(ch.get("cases", [])) for ch in outlines)
        if total_in_chapters > max_total_cases:
            overflow = total_in_chapters - max_total_cases
            for ch in reversed(outlines):
                ch_cases = ch.get("cases", [])
                if overflow <= 0:
                    break
                cut = min(overflow, len(ch_cases))
                ch["cases"] = ch_cases[:len(ch_cases) - cut]
                overflow -= cut

        # ★ 确保每个章节有 index 字段（前端渲染需要）
        for i, chapter in enumerate(outlines):
            chapter["index"] = i + 1

        # 重新计算实际总用例数（基于 chapters 中的 cases）
        actual_total = sum(len(ch.get("cases", [])) for ch in outlines)
        print(f"[BenchmarkEngine] 完成: {actual_total} 个用例 ({len(outlines)} 章节)")

        return {
            "chapters": outlines,
            "test_cases": all_cases[:max_total_cases],
            "total_cases": actual_total,
            "role_name": role_name,
            "metadata": {
                "method": "two_stage",
                "chapters_count": len(outlines),
                "total_generated": len(all_cases),
                "total_returned": actual_total
            }
        }

    def _build_outlines_prompt(self, prompt_text: str, role_config: Dict, num_chapters: int) -> str:
        role_name = role_config.get("name", "")
        role_domain = role_config.get("domain", "")
        return f"""你是一名顶级测试架构师。请为以下 Prompt 规划 {num_chapters} 个测试章节大纲。

角色: {role_name} | 领域: {role_domain}

Prompt:
```
{prompt_text}
```

请规划 {num_chapters} 个测试章节，按主题覆盖：正常流程、异常分支、边界条件、冲突场景、误判风险等。

输出纯 JSON 数组（从 [ 开始，无代码块标记）：
[
  {{
    "chapter_id": "ch1",
    "title": "章节名称（中文）",
    "description": "测试重点",
    "key_points": ["测试点1", "测试点2"],
    "estimated_cases": 4
  }}
]
【强制要求】输出语言必须是中文，所有字符串值（title/description/key_points/case_title 等）必须100%使用中文书写，禁止任何英文字母、英文单词、英文标点。凡包含英文字母的输出视为无效。
key_points 要具体可测试，estimated_cases 在 3-8 之间。只输出 JSON，不要任何解释文字。"""

    def _build_cases_for_chapter_prompt(self, prompt_text: str, role_config: Dict,
                                        chapter: Dict, max_cases: int) -> str:
        role_name = role_config.get("name", "")
        role_domain = role_config.get("domain", "")
        ch_name = chapter.get("title", chapter.get("name", ""))
        ch_desc = chapter.get("description", "")
        ch_points = ", ".join(chapter.get("key_points", []))
        return f"""你是一名顶级测试用例设计师。为以下章节生成 {max_cases} 个测试用例。

角色: {role_name} | 领域: {role_domain}
章节: {ch_name} | 说明: {ch_desc}
关键点: {ch_points}

Prompt:
```
{prompt_text}
```

每个用例包含：case_id, name, objective, user_inputs(多轮), expected_ai_responses(多轮), evaluation_criteria。

输出纯 JSON 数组（从 [ 开始，无代码块标记）：
[
  {{
    "case_id": "ch1_c1",
    "case_title": "用例名称（中文）",
    "objective": "目标",
    "user_inputs": ["第1轮用户输入", "第2轮用户输入"],
    "expected_ai_responses": ["第1轮预期", "第2轮预期"],
    "evaluation_criteria": ["标准1", "标准2"]
  }}
]
user_inputs 要模拟真实对话，不要机械。"""

    # ═══════════════════════════════════════════════
    # 工具方法
    # ═══════════════════════════════════════════════

    def _empty_analysis(self) -> Dict:
        return {
            "state_machine": {
                "main_flow_states": [],
                "interrupt_rules": [],
                "constraints": [],
                "deadlock_risks": []
            },
            "logic_conflicts": [],
            "false_positive_risks": [],
            "regression_focus": [],
            "summary": {
                "total_main_flow_branches": 0,
                "total_interrupt_rules": 0,
                "total_unique_trigger_words": 0,
                "estimated_cases": 0,
                "coverage_strategy": "无法分析"
            }
        }

    def _parse_json(self, response: str, default=None):
        if not response:
            return default
        try:
            return json.loads(response)
        except json.JSONDecodeError:
            try:
                match = re.search(r"\[.*\]|\{.*\}", response, re.DOTALL)
                if match:
                    return json.loads(match.group())
            except:
                pass
        print(f"[BenchmarkEngine] JSON 解析失败: {response[:200]}...")
        return default
