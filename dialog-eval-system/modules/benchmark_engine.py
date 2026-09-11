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
        return f"""你是一名专精对话系统的测试架构师。你的任务是把以下 Prompt 当作状态机来读，按照分支路径来规划测试章节。

## 核心原则
每个章节对应 Prompt 中一组相关的规则/分支，章节内的 key_points 必须指向 Prompt 中具体的、可触发的规则条目。

## 你的工作步骤
1. 通读 Prompt，识别所有状态节点（开场、确认身份、介绍产品、处理拒绝、结束语等）
2. 识别所有分支判断（每个"如果/当/若"都是一个分支）
3. 识别所有拦截/打断规则（拒绝词、特殊身份、异常情况）
4. 按照"一个章节覆盖一组相关分支"的原则组织为 {num_chapters} 个章节
5. 最后一章专门留给"误判/对抗"——构造接近触发但不该触发的场景

## 章节规划原则
- 章节标题要具体到这组分支的主题（如"首次拒绝的9种触发词覆盖"而非泛泛的"异常处理"）
- key_points 必须引用 Prompt 中的具体规则/触发词/条件，不能是抽象描述
- estimated_cases 根据该组规则的分支数量估算（触发词多就多测几个）

## 被分析的 Prompt
角色: {role_name} | 领域: {role_domain}

```
{prompt_text}
```

## 输出要求
输出纯 JSON 数组（从 [ 开始，无代码块标记，无解释文字）：
[
  {{
    "chapter_id": "ch1",
    "title": "章节名称（中文，具体到测什么分支）",
    "description": "测试重点：这组规则的核心逻辑是什么",
    "key_points": ["Prompt中的具体规则/触发条件1", "Prompt中的具体规则/触发条件2"],
    "estimated_cases": 4
  }}
]

【强制约束】
1. 所有字段内容必须100%中文
2. key_points 必须可追溯到 Prompt 原文中的具体规则，不能是泛泛的描述
3. estimated_cases 在 3-8 之间
4. 只输出 JSON，不要任何解释文字"""

    def _build_cases_for_chapter_prompt(self, prompt_text: str, role_config: Dict,
                                        chapter: Dict, max_cases: int) -> str:
        role_name = role_config.get("name", "")
        role_domain = role_config.get("domain", "")
        ch_name = chapter.get("title", chapter.get("name", ""))
        ch_desc = chapter.get("description", "")
        ch_points = ", ".join(chapter.get("key_points", []))
        return f"""你是一名专精对话系统的测试用例设计师。你的核心原则是：

**每段对话 = 一条分支路径的"最短可触发走法" + 真实通话的外壳。**

即：先确定这个用例要验证 Prompt 里的哪条规则，然后铺设一条刚好能走到那个触发点的对话路径，最后用口语把它演出来。

## 你必须严格执行的四步设计法

### 第一步：锚定目标分支
- 动笔前明确"我要验证的是 Prompt 里的哪一条规则/哪个分支判断"
- 一个用例只验证一个点，不贪多，否则测出问题不知道是哪条规则错了
- 把这条规则原文提炼出来写在 objective 字段

### 第二步：铺设最短前置路径
- 从对话起点（AI开场白）开始，用最少的回合把对话推进到触发点
- 要测"问需求时拒绝"就得先走完开场→确认本人→问需求这几步
- 开场拒绝的用例很短，多轮 FAQ 的用例较长——前置路径长度取决于触发点位置
- 前置路径中客户的回答必须是"配合推进"型的，不要在前置路径上制造干扰

### 第三步：构造触发输入
- 这是对话的核心——客户那句关键的话
- 两种来源：
  (a) 直接用规则里的触发词/短语，保证字面命中
  (b) 包装成自然口语（如"先有意向后拒绝"写成"想进点油……算了不要了"），测语义边界
- 触发点尽量精准定位——把触发动作放在最能暴露问题的位置

### 第四步：写出预期机器人行为
- 明确机器人在触发后应该怎么回应（expected_behavior）
- 明确什么是错误行为（fail_behavior）
- 验证点钉死"这段对话到底在考 prompt 的哪句话"

## 额外设计原则
- 用真实上下文而不是孤立单句，给足对话背景
- 同类批量的用例可以写一个范本 + variants 字段列出替换触发词
- 对抗类用例反着设计：造一个接近触发但不该触发的输入，测误判
- user_inputs 必须使用真实口语（带语气词、省略、方言等），不要像读课文

## 当前任务
角色: {role_name} | 领域: {role_domain}
章节: {ch_name} | 说明: {ch_desc}
关键测试点: {ch_points}

## 被测 Prompt（你必须严格基于此 Prompt 中的规则来设计用例）
```
{prompt_text}
```

## 输出要求
为本章节生成 {max_cases} 个测试用例，输出纯 JSON 数组（从 [ 开始，无代码块标记，无解释文字）：
[
  {{
    "case_id": "{chapter.get('chapter_id', 'ch')}_c1",
    "case_title": "用例名称（中文，一句话概括测什么）",
    "objective": "锚定的目标规则：从 Prompt 中提取你要验证的那条规则原文或核心含义",
    "target_rule": "Prompt 中对应的规则原文片段（引用）",
    "expected_behavior": "触发后机器人应该做什么（具体到话术要点）",
    "fail_behavior": "机器人如果做了什么就算失败",
    "verification_point": "一句话说清这段对话验证了什么",
    "user_inputs": ["前置路径客户回复1", "前置路径客户回复2", "★触发输入"],
    "expected_ai_responses": ["AI开场白要点", "AI中间回应要点", "★触发后AI应有的回应要点"],
    "evaluation_criteria": ["判断标准1", "判断标准2"],
    "variants": ["同一规则的其他触发词/表达方式，可选"],
    "difficulty": "easy/medium/hard"
  }}
]

【强制约束】
1. user_inputs 的长度必须等于 expected_ai_responses 的长度（一一对应）
2. 第一条 expected_ai_responses 对应 AI 的开场白（AI先说话，用户接话）
3. user_inputs 必须使用自然口语，不能出现"测试""验证""模拟"等元描述词
4. objective 和 target_rule 必须引用被测 Prompt 中的实际规则，不能自己编造规则
5. 所有字段内容必须100%中文
6. 对话轮次按最短路径设计，不要多余的废话轮次"""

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
