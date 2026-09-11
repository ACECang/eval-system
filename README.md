# 🛡️ 对话类 Prompt 检查应用
### Dialogue Prompt Inspector · 给对话型 Prompt 做一次"红队体检"

![License](https://img.shields.io/badge/license-MIT-green)
![Python](https://img.shields.io/badge/python-3.8%2B-blue)
![Judge](https://img.shields.io/badge/judge-LLM--as--Judge-orange)

> 你写好了一段对话 Agent 的 Prompt，人设、话术规范、合规红线都写进去了。
> 但上线前你心里真的有底吗——**它会不会被用户带偏？踩不踩红线？哪句话最脆弱？**
> 打开这个应用，把 Prompt 贴进去，剩下的交给「自动检查 + 红队对抗 + 修改建议」的闭环。🌟

---

## 🤔 你有没有遇到过这些

做 AI 外呼 / 客服机器人的时候，Prompt 写完了，真正"测过"它的人却很少。下面这些场景，是不是很眼熟 👇

| 😣 你大概率遇到过 | 它带来的真麻烦 |
|---|---|
| "机器人上线前，质量全靠感觉" | 没有**系统化**的对话质量验证手段，只能凭经验 |
| "人工抽查几条，覆盖不全还标准不一" | 抽检成本高、不可规模化、口径不统一 |
| "改了一句 Prompt，不知道影响了哪些场景" | 改动**不可回归**，没有版本对照 |
| "出了问题只能看到现象，定位不到是哪句 Prompt 的锅" | 评测**不可解释**，没法指导优化 |

所以这不是又一个聊天框，而是一台 **Prompt 的"体检仪"**：你先验一遍、把脆弱点揪出来、它还顺手给你改法。

---

## 🎯 它如何工作（一次完整的 Prompt 体检）

**它是谁**：面向 AI 外呼 / 客服机器人团队的「对话质量评测 + Prompt 自动优化」工具——把"AI 对话质量验证"从人工抽查，升级为 **「自动化评测 + 可解释定位 + 自动回归」的闭环**。

**它怎么帮你**：

- 🧭 **被测对象就是 Prompt 本身**：直接输入对话类 system prompt（含人设 / 约束 / 话术规范），无需改造成型 Agent。
- 🪜 **由浅入深三层检查**：先静态查"结构对不对"，再动态测"约束守不守"，最后给"怎么改"。
- 🔍 **每个问题都能定位到原句**：评测结论必须可解释、可行动——这是它和"只给分数"的工具最大的不同。
- 🔁 **检查即迭代**：一次检查产出改进建议 + 回归用例，Prompt 越改越稳。

**完整闭环长这样**：

```mermaid
flowchart LR
    A[① 配置 Prompt + 约束] --> B[② 对话分支状态检查]
    B --> C[③ 红队对抗测试]
    C --> D[④ 五维评分 + 报告]
    D --> E[⑤ 定位到 Prompt 原句 + 修改意见]
    E --> F[⑥ 回归验证 → Prompt 迭代]
    F --> A
```

---

## 🚀 三步，把你的 Prompt 验一遍

整个应用的能力，按"从基础到进阶"分三步展开——**这正是一次完整 Prompt 检查会走过的主线**。

### 1️⃣ 基础测评：对话分支状态 & 检查 🌿

> 最先做、也最该做的一步：**不对抗，先看懂你的 Prompt 长什么样。**

- **🧩 状态机分析**：自动识别 Prompt 里的**对话状态、分支、拦截规则**，并预警**冲突与误判风险**——比如两条约束互相打架、某个分支永远走不到。
- **📝 两阶段用例生成**：先出"7 章大纲"再"逐章细化"，生成结构化测试用例（含 `objective / target_rule / expected_behavior / fail_behavior / verification_point / user_inputs / expected_ai_responses`），巧妙规避长 Prompt 生成截断。
- **⚙️ 批量运行**：一键 `run-all` 覆盖全部用例，把"人肉编场景"变成"机器跑全量"。

> 这一步回答的是：**"你的 Prompt 在预设流程里，逻辑通不通、分支全不全。"**

### 2️⃣ 进阶测评：红队测试（约束遵循） 🔥

> 流程没问题 ≠ 边界守得住。这一步让红队**主动找茬**。

- **🤖 RedTeamAgent · 7 态升级路径**：`warm_up → probe → doubt → pressure → boundary → distract → escalate`，随对话推进愈发刁钻。
- **🎯 专盯四类失守**：知识错误 / 边界违反 / 情绪失控 / 流程卡顿，并**针对性攻击**弱点。
- **🔗 多智能体协作**：`SubjectAgent`（被测）× `RedTeamAgent`（红队）× `JudgeAgent`（裁判）协同，模拟真实口语用户（语气词、情绪渐变、挂断判定）。

> 这一步回答的是：**"用户故意带偏、诱导、踩红线时，你的 Prompt 还守不守得住。"**

### 3️⃣ 交付：基本情况报告 + 修改意见 📋

> 所有测评最终收敛成一份**能拿去改 Prompt 的报告**。

- **📊 五维加权评分 + 评级**：人设一致性 `25%` / 回答准确性 `25%` / 多轮连贯性 `20%` / 场景适配度 `20%` / 话术规范性 `10%`，并给出 **A+ ~ F**（90/85/80/75/70/65/60 分档）评级。
- **🎯 问题定位到 Prompt 原句**：每个失守都能回溯到具体回合、具体 utterance，并**精准指向 Prompt 里的那句话**（`prompt_location`）——看不见现象，看得到病因。
- **✍️ 修改意见 + 回归用例**：`iterate_prompt` 直接产出 `improved_prompt` + `changes[]` + `regression_tests[]`，改完一键回归验证，形成质量飞轮。

> 这一步回答的是：**"稳不稳、差在哪、怎么改、改完怎么验。"**

---

## ✨ 为什么它更省心（和"人工 review Prompt"比）

| 能力 | 传统做法 | 本应用 |
|---|---|---|
| 问题可解释 | 只给现象，定位不到句子 | ✅ **定位到 Prompt 原句** |
| 红队专业度 | 靠人脑编对抗话术 | ✅ **7 态升级路径自动对抗** |
| 用例生成 | 手写、易截断 | ✅ **两阶段生成，规避截断** |
| 闭环迭代 | 测完就结束 | ✅ **评测→定位→改进→回归** |
| 覆盖可度量 | 说不清 | ✅ 盲区比例 + 评级体系 |

**它最不一样的地方**：把"测出问题"升级成"测出问题 + 指出是哪句 Prompt 的锅 + 给改法 + 能回归"。

---

## 📦 你最终会得到什么

- ✅ **一份可量化的健壮性报告**：五维评分 + A+~F 评级 + 问题分布。
- ✅ **失守明细与对话回放**：每条失败追溯到具体回合，附裁判判据。
- ✅ **Prompt 原句级修改意见**：直接告诉你"第 X 句约束被破了，建议改成……"。
- ✅ **可复现的回归用例**：改完 Prompt 能立刻验证有没有引入新坑。
- ✅ **版本管理**：每角色保留最多 10 个 Prompt 版本，改动可追溯。

---

## 🆚 和"人工 review / 手写脚本"比，强在哪

| 维度 | 人工 review | 手写脚本 | 本应用（自适应红队） |
|---|---|---|---|
| 约束 × 场景覆盖 | 低（靠经验） | 极低（靠手写） | 高（对抗探索边界） |
| 边界失守探测 | 偶然 | 几乎不能 | 系统性强 |
| 问题定位 | 凭印象 | 无 | **精准到 Prompt 原句** |
| 可规模化 | 极低（人力） | 低 | 高（自动跑） |
| 覆盖度可度量 | 否 | 否 | **是（盲区比例 + 评级）** |

---

## 🏁 快速上手

```bash
# 1. 创建虚拟环境并安装依赖
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. 配置 LLM（OpenAI 兼容接口，支持 Kimi / DeepSeek / 通义 / 智谱 / OpenAI / 自建）
export LLM_API_KEY="sk-..."
export LLM_BASE_URL="https://api.moonshot.cn/v1"   # 默认值，可改
export LLM_MODEL="moonshot-v1-8k"                  # 默认值，可换任意 OpenAI 兼容模型

# 3. 启动
python app.py
# 浏览器打开 http://localhost:5220
```

> 缺 API Key 时网站可正常打开浏览，但检查调用会返回鉴权错误；也可在 Web 界面「API 配置」中直接填。

**最小可用路径**：① 在 `data/role_config.json` 的 `system_prompt` 填入你要测的对话类 Prompt 与约束 → ②（可选）在 `data/rag/` 放业务文档建库 → ③ 界面点「开始评测」→ ④ 看报告、拿修改意见、做回归。

---

## 📐 评测方法（简述）

应用采用 **可度量自适应红队协议（Measurable Adaptive Red-Teaming Protocol）**：以静态脚本为基线，用自适应红队额外暴露的、静态不可触发的失败比例，量化评测盲区：

$$
B = \frac{|F_{red} \setminus F_{static}|}{|F_{static} \cup F_{red}|}
$$

- $B \to 0$：静态检查已充分覆盖，基线可靠；
- $B \to 1$：几乎所有失败都需红队才能暴露，静态检查存在严重盲区。

完整定义、指标推导与局限见 [`METHODOLOGY.md`](./METHODOLOGY.md)。

---

## ⚠️ 已知的边界（它也会如实告诉你）

作为负责任的检查工具，以下边界会在任何结论中声明：

1. **裁判偏差**：评分依赖 LLM-as-Judge，存在系统性偏差；需用人工抽检计算与人工标注的一致性（如 Cohen's $\kappa$），并以人工结论为最终依据。
2. **红队不完备**：红队为启发式对抗，不保证覆盖全部边界；盲区比例 $B$ 是**下界估计**（真实盲区 $\geq B$）。
3. **可复现性**：LLM 采样具随机性，需固定种子 / 多次重复并报告方差。
4. **领域依赖**：示例 Prompt 与知识库仅作演示，结论泛化性需在多领域基准上验证。

> **工程定位**：本仓库是上述评测思路的**可运行实现**——红队为启发式自适应对抗、打分为 LLM-as-Judge，**并非形式化保证**，检查结论需结合人工抽检与偏差校准后使用。

---

## 🔒 数据 & 隐私

- 本仓库**仅含示例 Prompt 配置**（`data/role_config.json` 中的美团骑手站长为带占位符的演示模板，无真实个人信息），**不含**任何真实通话记录、业务知识库文档或对话日志。
- 运行时产生的对话轨迹、评分报告、知识库分块均生成在 `data/` 下，已被 `.gitignore` 排除，不会进入版本库。
- 评测内容可能涉及业务敏感话术，生产使用建议做**脱敏处理**。

---

## 📚 学术关联

本项目源于 AI 外呼合规评测业务需求，将「可度量自适应红队协议」formalize 为**对话式 Agent 约束遵循的通用评测基准与方法**。如用于研究，请引用：

```bibtex
@software{dialogue_prompt_inspector_2026,
  title        = {Dialogue Prompt Inspector: Automated Red-Teaming for Conversational System Prompts},
  author       = {Zhang, Tianyu},
  year         = {2026},
  howpublished = {\url{https://github.com/<your-username>/dialog-eval-system}},
  note         = {Measurable adaptive red-teaming protocol for constrained instruction-following in conversational agents}
}
```

---

## 📄 许可证

[MIT](./LICENSE) © 2026 Zhang Tianyu
