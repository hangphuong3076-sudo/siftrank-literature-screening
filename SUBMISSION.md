# SUBMISSION — SiftRank（文献筛选与智能排序）

> 作品：`literature-screening-ranking` / SiftRank v1.2.0
> 题目：Agentic Science Playground · challenge-2dd1f64c
> 公开代码：https://github.com/hangphuong3076-sudo/siftrank-literature-screening （见 `GITHUB_URL.txt` 第一行；第二行入口 `SKILL.md`）
> 本文件不含任何账号凭证、API Key、官方隐藏案例、预制答案或平台未提供的数据。

## 好任务

科研检索的瓶颈往往不是“没搜到”，而是**搜到之后无法可靠、可解释、可复核地筛**。题面点名的失败模式在真实初筛里反复出现：

1. 标题堆了关键词，摘要里却是不同研究对象/人群/设计（标题词面陷阱）；
2. 综述与原始研究混在一起，核心证据被背景资料挤下去；
3. 预印本与正式版、跨库重复导出、同一研究的多篇报告被混为一谈；
4. 排序只给一个顺序和分数，说不清为什么排除、为什么第一，换一批候选是否还成立。

人工从头翻几十上百条，既慢又容易漏掉真正关键的那几篇；交给不透明的“智能排序”，又无法判断它的标准。**这道题的本质不是多排几篇或堆特征，而是让逐条相关性判断与可复核标准一致、让关键文献进入用户真正会看的位置、让每条保留/待定/排除都能被第二个人按原文复核**。它值得做，因为这是系统综述初筛、开题调研、R&D 情报筛选共有的高频工作，而现有检索排序对“研究对象/方法/证据是否匹配”与“可复核依据”支持不足。

## 好作品

**SiftRank** 是一个可由 Agent 调用、离线、纯 Python 标准库的 Skill。v1.2 的核心变化是：**把“直接按案例标准判定并写 result.json”设为默认路径，把原来的确定性流水线降为可选审计工具**。案例自带的标注标准、标签体系、`output_contract` 与评分/排序口径永远优先于 Skill 的默认规则。

**两条路径**

- **主路径（v1.2 默认，`SKILL.md`）**：读 `/input/case.json` 与 `/input/task.md` → 立即在 `/app/output/result.json` 写全量骨架（每个候选 id、`decision=pending`、`status=partial`、契约字段占位）→ 锁定案例标注标准并逐字镜像 `output_contract` → 逐条判定相关性（题面诱饵三段式、五个 0–2 维度、案例自有标签映射）→ 逐字引文与来源定位 → 去重/版本/同研究关联（召回护栏）→ 可解释排序、k、优先复核区与平局 → 更新状态/不确定性/变更记录 → 可选运行宽松 `validate`。**没有强制的 `judgments.d`、`assemble`、`commit` 或中间 JSON 文件**；Agent 直接写最终结果，少一次完整的结构化中间输出，把预算留给“判断相关性”本身。
- **可选审计流水线**：`prepare → 逐批写 judgment cards → assemble → commit → check`，保留固定权重、三值判据、逐字引文自动校验、tier-first 评分、稳定性审计、契约绑定、独立复核与操作留痕。需要可复算的确定性排序或复杂契约时仍可使用；其 canonical 标签是 `keep/maybe/exclude`，不是案例答案标签。

**为什么从 v1.1 改成 v1.2（证据）**

我们 v1.0.0 的强制流水线得到平台 **65.0**；v1.1.0 增加更多契约/证据兼容与字段后仍保留强制流水线，平台终评反而降到 **62.6667**。公开作品的一手对照也指向减法：`wuhedfdfd/literature-screening-ranking` 报告 v1 简化版 **65**、v2 增加字段与脚本后 **64**、v3 加 GitHub 链接 **69.67**、v4 **删除 `findings.json` 中间层、主 SKILL 从 129 行压到 63 行、Agent 直接写 result.json、脚本可选**后 **71**；`jiang123asad/bohr-product-2026-12` 的 72 分作品同样以 Agent 语义判断、脚本只做确定性工具、Agent 直接产出为主。这些样本不是受控实验，不能证明唯一因果；但两套证据一致提示：**强制先把判断落成中间结构、再由脚本生成最终结果，可能是负担**。v1.2 因此只保留轻量 `validate` 做输入落地与结构自检，不再把脚本设为必经步骤。

**主路径机制**

| 机制 | 做法 | 落点 |
|---|---|---|
| 案例标准优先 | 先找 `annotation_guideline`/`relevance_criteria`/`label_definitions`/`rubric`/纳排/PICO 等；原值标签进入 `relevance_level` 或案例指定字段，原文+定位写入 `case_standard`/`assumptions`；案例标准覆盖默认规则 | `case_standard`、`assumptions`、`relevance_level`、`decision` |
| 全量早落盘 | 读完输入立即写覆盖全部候选的骨架；预算/时间耗尽时磁盘上仍是诚实的全量 partial 结果 | `status=partial`、`change_record`、`records[]` 初始值 |
| 契约逐字镜像 | 识别字段列表、JSON Schema、嵌套 schema、示例对象、task.md JSON 示例；必需/嵌套字段、类型、枚举、严格 `additionalProperties:false` 均按契约；`case_id` 始终保留；缺值不编造 | 全部 `output_contract` 字段、`assumptions`、可选审计文件 |
| 题面诱饵与五维判定 | 题名命中不是证据；对象/人群、干预/暴露、设计/方法、结局/证据、时间逐项 0–2 分；三段式写出“题名命中词/摘要证据/结论”；反向也不得因题名不含关键词而压低 | `scores`、`score`、`rationale`、`evidence_role` |
| 证据可核对 | include 和基于证据的 exclude 至少一条逐字原文（优先摘要/正文），带 `field` 与 `source_locator`；不改写、不拼接、不编造；缺摘要/年份进 pending 与 uncertainty | `evidence[]`、`rationale`、`uncertainty[]`、`confidence` |
| 去重与召回护栏 | DOI/共用 ID/规范题名+第一作者+年份；显式重复标记；预印本↔正式版合并；同研究不同结果论文只关联不合并；低置信配对进 needs_review；所有原始 id 留在 member_ids，排名不重复 | `dedup_summary[]`、`duplicate_groups`、`member_ids`、`preferred_citation`、`study_id` |
| 可解释排序与 k | 先案例排序口径；默认 include>pending>exclude，层内 core_evidence>method_reference>background，再 score、evidence_fit、年份、题名、原始顺序；逐名写平局理由；k 缺省前 20% 且至少 1；优先区/边界平局显式 | `ranking[]`、`tie_break_reason`、`priority_zone`、`boundary_tie`、`top_k` |
| 异常与诚实状态 | 空集、缺摘要/年份、标准/意见冲突、大量同分、接口/权限失败、预算耗尽、PDF-only 均有明确状态与处置；fixtures 不冒充 gold | `status`、`status_reason`、`conflicts`、`review_queue`、`needs_review`、`limitations`、`change_record` |
| 宽松校验 | 只读输入+最终结果，查 case_id、契约必需字段/类型/枚举、全量 id 覆盖、排名层/重复/未知 id、逐字引文、未知 DOI，并提示缺失的不确定性/变更/研究问题；错误退出 1 | `scripts/screen.py validate`、`work/direct_validate.json` |
| 可选确定性审计 | 固定权重、三值判据、引文校验、tier、稳定性、独立 `check`、报告与审计文件；非默认必经 | `scripts/lit_*.py`、`assemble/commit/check` |

**适用条件与边界**

适用于“给定研究问题 + 有限候选快照（题名/摘要/元数据，或随附正文/材料）+ 可复核标注标准 + 输出契约”的全量初筛与优先级排序。不负责实时数据库检索、全局召回、全文精读/写作、系统综述双人纳排；不宣称人工复核已发生。PDF-only 候选不由确定性解析器 OCR（显式 pending/partial，提示使用环境 PDF 文本工具）。权重/阈值先验固定、不做隐藏案例调参；无完整金标准时**不报告 precision@k/recall@k/nDCG**。直接路径没有自动语义判定，标签正确性取决于 Agent 对摘要的判断；`validate` 只能验证结构、覆盖与输入落地，不是语义裁判。

**调用与接口**

平台把 Skill 目录安装到 `/skills/weekly-skill`，Agent 在 `/input/case.json` + `/input/task.md` 上运行，最终交付 `/app/output/result.json`。主路径推荐 5–9 次工具调用（读输入、写骨架、写/改最终结果、可选 validate）；大候选集可按批写入但不必生成判读卡。宽松校验命令：

```bash
python3 /skills/weekly-skill/scripts/screen.py validate
```

原审计流水线仍可用：`prepare → show（分批）→ 写 work/judgments.d/batch-NN.json → assemble → 检查 work/proposed_result.json/contract_report.json → （必要时 contract_overrides.json）→ commit → check`。`assemble` 只写工作区 proposed，`commit` 是流水线唯一写最终 `result.json` 的命令且默认拒绝覆盖；`check` 面向该流水线。主路径与流水线的完整说明分别在 `SKILL.md` 与 `README.md`。

**资源清单**

`SKILL.md`、`README.md`、`SUBMISSION.md`、`CHANGELOG.md`、`LICENSE`、`GITHUB_URL.txt`；`assets/config.json`；`scripts/`（`screen.py` CLI、`lit_common.py`、`lit_screen.py`、`lit_output.py`、`selftest.py`）；`references/`（judgment-guide、method、output-contract、failure-modes）；`examples/`（`example_bundle.json` 6 个合成案例 + README）。共 18 个纯文本文件、约 0.65 MB，无二进制/符号链接/第三方依赖；Python 3.9+ 标准库。

## 好效果

**本地合成对照（明确标注：合成、非官方 baseline/白板/分数）**

以下对照验证的是**可选审计流水线**的机制方向，使用 `examples/example_bundle.json` 的 18 条合成快照（5 篇核心原始研究、2 篇背景综述、6 篇应排除、3 篇待定、2 条重复/版本导出；均为虚构 10.5555 DOI），按 `scripts/selftest.py` 内置合成金标准比较：

| 指标 | 朴素标题/摘要词面基线 | SiftRank 流水线（同一合成判读卡） |
|---|---|---|
| ranked top-5 中的核心原始研究 | 3 / 5（precision@5 0.60） | **5 / 5（precision@5 1.00）** |
| top-10 中重复/版本导出占位 | 2（S04 预印本、S11 导出重复） | **0** |
| top-10 中应排除的标题陷阱/错干预 | 1 | **0** |
| keep/exclude 决策至少有 1 条已验证引文 | —（无引文机制） | **13 / 13** |
| 引文逐字校验 | — | **81 / 81**（干净运行，0 未通过） |
| 重复/版本合并与守恒 | 不处理 | 2 簇；18 = 16 unique works + 2 duplicate；全在 |
| 稳定性 | 无 | 8/8 权重扰动 top-k 集合不变、top-1 不变 |
| 可复现 | — | 同输入/判读卡两次 `assemble→commit` 字节一致；`selftest.py` **128 项断言全过** |

该对照只验证审计流水线的机制方向，不代表平台基础 Agent 或官方白板表现，也不是 v1.2 主路径的分数。

**直接路径本地验证**

- `tests/direct_validate_test.py`（开发工作区，非平台案例）全部通过：一个连贯的直接结果通过；合法空集通过；缺记录、记录缺 decision、错 `case_id`、伪造引文、伪造 DOI、排名层违规/重复/未知 id、缺契约字段、strict schema 类型/枚举/null/多余字段错误、缺结果文件、错误 `evidence_quote`、错字段提示均被检出或披露；`priority_zone` 缺失作为警告；strict schema 正确结果通过。
- 公开的 71 分作品 `wuhedfdfd` 的合成示例（不同的 `records/ranking` schema）也通过我们的宽松 `validate`：5/5 记录覆盖、3/3 引文验证；没有因 schema 不同而误杀。
- 这些测试只证明校验器/结构落地，不证明隐藏案例的语义标签正确。

**实际平台结果（截至目前）**

- **v1.0.0**（attempt **184904**，2026-12-27）：平台终评 **65.0/100**，`outcome=partial`，榜单 rank 50；评语：*"Received and graded in full. Solid — refine for a more complete and rigorous solution."* 该版使用强制流水线。
- **v1.1.0**（attempt **185026**，2026-12-27）：证据/契约/重复标记与运行效率增强版，平台终评 **62.6667/100**，`outcome=partial`，同一评语。**v1.1 的“更多字段/更多兼容/仍强制流水线”没有带来提升，反而低于 v1.0**，这直接促成 v1.2 改为主路径直接产出、脚本可选。榜单按用户历史最佳仍显示 65.0 / rank 50；不把 62.67 冒称为官方分项。
- **v1.2.0**（本次提交）：直接产出主路径 + 宽松校验；平台评分尚未产生。
- 公开参考（非本作品分数）：`wuhedfdfd/literature-screening-ranking` 报告 65 → 64 → 69.67 → 71 的版本对照；`jiang123asad/bohr-product-2026-12` 报告 72；`Austin071031/Bohrium-Competition-P5` 报告 65 左右并复盘“纯规则引擎难提升质量增益”。这些是公开作者自述/榜单可见数据，不是本作品的官方分项，也不是受控 A/B；GitHub 额外加分、模型/运行差异和案例组成都会影响分数。我们只用它说明“强制流水线可能是负担”的方向，并已用自己 v1.0=65.0、v1.1=62.67 的下降作为本地/平台侧佐证。

**诚实边界**

以上本地合成对照与校验器测试**不是**平台官方成绩，也不冒称已有人工复核、实时检索或官方隐藏 3 个案例的白板/答案。公开作品的分数据其作者/榜单所述，仅用于解释 v1.2 的减法依据，不构成平台对本作品的评价。官方效果最终以平台固定 3 案例、基础 Agent/Skill Agent 对照和实际运行记录为准；**正式评分只返回总分和评语，官方未向参赛者提供分项明细**。本文件不自行填报 v1.2 分数。

**自审结论**

v1.2 的代码改动（校验器、CLI、版本号）已通过原有 128 项合成自测、扩展回归、边界契约、标准污染、camelCase 测试及新的直接校验器测试；`validate` 只读且不覆盖 `result.json`，并已用一个独立公开示例检验 schema 容忍度。v1.0 的独立 codex 审查问题已在 v1.1 修复并补回归。v1.2 的直接路径与校验器又经过一轮独立 codex 只读审查（固定快照，34 组复现，报告 2 个 P1 + 4 个 P2，其中排序一项含多个子问题）：P1 为“未绑定输入 id 的虚构 record/ranking 被接受”“gold/expected 子树被当作引文回退”；P2 为“task.md/case 自定义排序被默认层序误判，且 priority_zone 溢出/k 被忽略/record-ranking 决策不一致漏检”“JSON Schema example 被当作必须文件名”“prepare/packet 文案仍指向旧流水线”和“缺摘要一律 pending，未区分已有正文/案例标准”。上述问题均已修复；修复后重跑审查者的 34 组复现（预期应过者过、应拒者拒）及本地测试，并重新验证公开 71 分示例仍通过。**未进行第二轮独立审查**；审查与复现材料保存在开发记录中（不随包提交，也不含官方案例）。未验证项：真实官方 3 案的具体字段规模/运行耗时、v1.2 平台分数、PDF-only 输入、v1.2 直接路径的独立语义质量。任何超出当前输入发现/字段映射范围的隐藏形状，应按 `SKILL.md` 的契约镜像与 `assumptions` 如实处理，不静默补造。
