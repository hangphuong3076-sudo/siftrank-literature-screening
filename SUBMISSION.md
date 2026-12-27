# SUBMISSION — SiftRank（文献筛选与智能排序）

> 作品：`literature-screening-ranking` / SiftRank v1.1.0
> 题目：Agentic Science Playground · challenge-2dd1f64c
> 公开代码：见 `GITHUB_URL.txt`（第一行仓库链接；第二行入口 `SKILL.md`）
> 本文件不含任何账号凭证、API Key、官方隐藏案例、预制答案或平台未提供的数据。

## 好任务

科研检索的瓶颈往往不是“没搜到”，而是**搜到之后无法可靠、可解释、可复核地筛**。题面点名的四个失败模式在真实初筛里反复出现：

1. 标题堆了关键词，摘要里却是不同研究对象/人群/设计（标题词面陷阱）；
2. 综述与原始研究混在一起，核心证据被背景资料挤下去；
3. 预印本与正式版、跨库重复导出、同一研究的多篇报告被当成多篇独立论文；
4. 排序只给一个顺序和分数，说不清为什么排除、为什么第一，换一批候选是否还成立。

人工从头翻几十上百条，既慢又容易漏掉真正关键的那几篇；如果交给一个不透明的“智能排序”，又无法判断它的判断标准。**这道题的本质不是多排几篇或堆特征，而是让逐条相关性判断与隐藏的标注标准一致、让关键文献进入用户真正会看的位置、让每条 retain/pending/exclude 都能被第二个人按原文复核**。它值得做，因为这是系统综述初筛、开题调研、R&D 情报筛选共有的高频工作，而现有检索排序对“研究对象/方法/证据是否匹配”与“可复核依据”支持不足。

## 好作品

**SiftRank** 是一个可由 Agent 调用、离线、纯 Python 标准库的 Skill。它把“语义判断”和“确定性机械工作”分开：

- **Agent 做语义判断**：读候选的摘要/元数据，按纳排标准逐条给出 `yes/no/unknown`、逐字引文、keep/maybe/exclude、direct/indirect/background/irrelevant、研究类型、证据强度、置信度与理由；对冲突意见按原文裁定，对重复/版本/同研究报告提出关系。
- **脚本做确定性工作**：递归发现输入形状与候选；归一化记录；抽取纳排标准；保守识别重复/版本/同研究报告；**逐字校验**每条引文（不通过即丢弃、不模糊修复）；按固定规则算 tier、分数、排名、平局、k、计数、冲突升级与复核队列；按原 `output_contract` 递归映射字段并生成 `contract_report.json`；独立 `check` 再读产物+输入复算；最后才允许 `commit` 写最终 `result.json`。
- **不藏失败**：没有判读记录的 canonical 记录进入保守词面兜底并标 `partial`（永不凭兜底 keep/exclude）；不可读输入、空候选集、缺摘要/年份、冲突未裁定、PDF 未解析、契约字段未映射都会显式落在 `status/status_reason`、`warnings/errors`、`review_queue`、`limitations` 中。

**核心机制**

| 机制 | 做法 | 可复核落点 |
|---|---|---|
| 三值判据 | 每条 criterion 只给 yes/no/unknown；`unknown` 绝不当 `no`；E 判据 `yes` = 排除条件成立 | `criteria_hits[]`、`requirement_status`、`required_not_verified` |
| 证据硬闸门 | 引文先做去空白/大小写后的原文连续子串校验，再做仅限排印差异（弯引号/破折号/连字符/标点）的兜底；E 排除与 keep 的必需项需要已验证引文，keep 还需摘要/正文引文（标题不算）；逐项缺引文时可由已验证的摘要/正文总引文支撑并披露（`general_quote_only_criteria`），但**引文校验失败**的必需项仍降待定 | `evidence[]` 的 `verified/field/start/end`；`criteria_hits[].general_quote_supports/quote_failed`；`check` 对输入重验 |
| 分层标签 | A_core（全部必需项命中+摘要强证据）/ B_method（方法参考）/ C_background（综述/背景）/ E_pending（证据不足、缺摘要、冲突未决）/ D_excluded / V_duplicate；层优先于分数 | `tier`、`label`、`relevance`、`decision_basis`、`reason_codes` |
| 冲突处理 | 输入意见双方原样保留；只有强/中等已验证证据且置信度≥0.65 才按证据裁定，否则升级人工、进复核队列；fixtures 不冒充 gold | `conflicts[]` 的 `adjudication`、`basis_quote`、`review_queue` |
| 去重/版本/同研究 | 精确 DOI/PMID/arXiv 等 → 保守标题+作者/年份 → 预印本↔正式版；试验注册号/二次分析只链接共享 study unit，不合并；所有输入行保留，重复不占 top-k | `duplicate_groups[]`、`companion_links[]`、`duplicate_of`、`study_unit`、`unique_works/unique_studies` 守恒 |
| 稳定可解释排序 | 先 tier，层内 `score = 100 × Σ wᵢ × partᵢ`；权重与分量全部公开；固定 `year↓ → title↑ → rid↑` 破平；k 取题面/契约，否则 10；边界同分显式披露；8 个权重扰动看稳定性 | `ranked_candidates[]`、`score_parts`、`tie_groups`、`boundary_tie`、`top_k_tied_extra`、`stability` |
| 契约适配 | 递归读 dict/list/JSON Schema/嵌套/字符串；精确→别名→启发式→可披露兜底；状态枚举映射；文件名提示；嵌套 Schema 校验；`interface-example`/`execution-contract` 资源作为契约/字段提示读取（case 无契约时采用示例契约），不当作候选；未识别字段标 unresolved 并标 partial，Agent 用 `contract_overrides.json` 补齐；不静默猜测 | `contract_report.json`、`contract_compliance`、`contract` |
| 独立复核 | `check` 只读 `result.json`+输入，重算 case_id/契约字段与类型/嵌套 Schema 约束/全量覆盖/题目/摘要/正文/DOI/年份未改动/计数恒等/重复处理/排序与 k/平局/**对输入逐字重验引文**/keep-exclude 证据规则/状态诚实性；篡改结果侧摘要或引文会被拒绝 | `audit.json`、`check --json` |
| 异常/预算 | 空集 `empty`、坏输入 `error`、缺内容 `partial` 均落盘；每批 6 条判读卡、默认 8–12 次工具调用；超时仍可 `assemble/commit` 得到诚实的 partial | `status_canonical`、`status_reason`、`limitations`、`review_queue` |

**适用条件与边界**

适用于“给定研究问题 + 有限候选快照（标题/摘要/元数据，或随附正文片段）+ 纳排标准 + 输出契约”的全量初筛与优先级排序。不负责实时数据库检索、全局召回、全文精读/写作、系统综述双人纳排；不宣称人工复核已发生。PDF-only 候选不由确定性解析器 OCR（显式 `partial` 并提示用环境 PDF 文本工具）。权重/阈值先验固定、不做隐藏案例调参；无完整金标准时**不报告 precision@k/recall@k/nDCG**。

**调用与接口**：`SKILL.md` 给出 8–12 次工具调用的最短主路：`prepare → show（分批）→ 写 judgments.d/batch-NN.json → assemble → 看 contract_report/proposed → （必要时 contract_overrides.json）→ commit → check`。`assemble` 只写 `/app/work` 的 proposed，`commit` 是唯一写 `/app/output/result.json` 的命令且默认拒绝覆盖已有结果；被拒绝时完整新提案留在 `result.proposed.json + proposed/`，旧结果及其 report/evidence/audit 不被改动。若 Agent 选择按真实契约手写/改 `result.json`，`check` 仍可独立复核且会给出“与 proposed 不同”的诚实警告。

**资源清单**：`SKILL.md`、`README.md`、`SUBMISSION.md`、`CHANGELOG.md`、`LICENSE`、`GITHUB_URL.txt`；`assets/config.json`；`scripts/`（`screen.py` CLI、`lit_common.py`、`lit_screen.py`、`lit_output.py`、`selftest.py`）；`references/`（judgment-guide、method、output-contract、failure-modes）；`examples/`（`example_bundle.json` 6 个合成案例 + README）。共 18 个纯文本文件、约 0.56 MB，无二进制/符号链接/第三方依赖；Python 3.9+ 标准库。

## 好效果

**本地合成对照（明确标注：合成、非官方 baseline/白板/分数）**

用 `examples/example_bundle.json` 的 18 条合成快照（5 篇核心原始研究、2 篇背景综述、6 篇应排除、3 篇待定、2 条重复/版本导出；均为虚构 10.5555 DOI），按 `scripts/selftest.py` 内置的合成金标准比较：

| 指标 | 朴素标题/摘要词面基线 | SiftRank（同一合成判读卡） |
|---|---|---|
| ranked top-5 中的核心原始研究 | 3 / 5（precision@5 0.60） | **5 / 5（precision@5 1.00）** |
| top-10 中重复/版本导出占位 | 2（S04 预印本、S11 导出重复） | **0** |
| top-10 中应排除的标题陷阱/错干预 | 1 | **0** |
| keep/exclude 决策至少有 1 条已验证引文 | —（无引文机制） | **13 / 13** |
| 引文逐字校验 | — | **81 / 81**（干净运行，0 未通过） |
| 重复/版本合并与守恒 | 不处理 | 2 簇；18 = 16 unique works + 2 duplicate；16 保留/待定/排除 + 2 重复 = 18 条全在 |
| 关键论文前置 | 预印本/重复导出占前五、核心研究被挤 | 5 篇核心全部进入 ranked top-5；top-k=4 取 R001/R015/R005/R014，第 5 篇 R013 紧随并在报告中列出 |
| 稳定性 | 无 | 8/8 权重扰动 top-k 集合不变、top-1 不变 |
| 可复现 | — | 同一输入/判读卡两次 `assemble→commit` 的 `result.json` 字节一致；`selftest.py` **128 项断言全过** |

（基线定义：仅按题面/纳入标准里的主题词在标题/摘要的出现频次打分；这正是题面点名的“标题词面影响”失效模式。该对照只验证机制方向，不代表平台基础 Agent 或官方白板表现。）

**异常/边界自测**（同为合成）：空候选集 `status=empty`、`top_k=[]`；全同分 k=2 给出 `boundary_tie=true`、`top_k_tied_extra=["R001"]`；JSON-Schema 契约首次 `unresolved=["executive_summary","custom_notes"]`、`status` 映射 `partial`，覆盖后 `status=done`；keyed map + 意见冲突由摘要证据裁定；CSV 材料解析；删除判读卡后全部保守 `maybe`、`partial`、不虚报 keep/exclude；1 条引文改错后该记录降为待定、`partial`、top-k 不含它；空/坏输入仍写出 status=`error` 的结果且 `check` 通过。以上均在 `scripts/selftest.py` 的 128 项断言中覆盖。

**效率与复核成本**：主路径 8–12 次工具调用；每批 6 条；`review_queue` 只收集确实待定/冲突升级/链接待确认/坏记录（合成主案例为 3 条），并给出 priority、why、suggested_action；重复记录不占 top-k 槽；排序/引文/计数无需人工手算，`check` 可重跑。

**诚实边界**：以上本地合成对照**不是**平台官方成绩，也不冒称已有人工复核、实时检索或对官方隐藏 3 个案例的白板/成绩。公开可查的实际结果是：**v1.0.0（attempt 184904，2026-12-27）平台终评 65.0/100，outcome=partial，评语 "Received and graded in full. Solid — refine for a more complete and rigorous solution."；榜单 rank 50**。据此 v1.1.0 做了证据闸门、契约资源/别名、重复标记与运行效率方面的针对性增强；v1.1.0 尚未提交/评测，本文件不自行填报其平台分。官方效果最终以平台固定 3 案例、基础 Agent/Skill Agent 对照和实际运行记录为准。公开作品的一手复盘（规则引擎 vs Agent 语义判断）与权威方法（PRISMA 2020、Cochrane Ch.3/4/5、Bramer 2016、Rayyan、ASReview、LLM screening 评估）详见 `references/method.md`，它们只用于设计依据，不构成对官方案例内容的假设。

**自审结论**：当前版本在本地合成覆盖的 6 类案例 × 正常/异常路径上 `prepare/assemble/commit/check` 全绿；核心不变量（全量覆盖、计数守恒、引文对输入逐字、keep/exclude 证据、层优先、k/平局、契约字段、状态诚实）均有独立重算；未发现需要隐瞒的失败。提交前又做了一轮只读独立 codex 审查：其复现的候选发现误收/漏收、契约类型组合崩溃与嵌套 Schema 假通过、受保护 commit 旁伴随文件不一致、引文对结果侧文本自证、正文证据被丢弃、holistic 绕过时间窗等问题均已修复并补了回归探针（不属于随包 selftest 的 128 项之外，另有本地回归脚本全过）；审查结论为 READY-WITH-FIXES，修复后未见剩余阻断项。未验证项：真实官方 3 案的具体字段规模与模型运行耗时、PDF-only 输入、以及平台评分。若官方 `case.json` 形状超出当前递归发现/字段映射范围，`shape_report.json`/`contract_report.json` 会显式列出未识别键与 unresolved 字段，Agent 可按 `SKILL.md` 用 `contract_overrides.json` 补齐或直接按 `task.md` 调整，而不会静默补造。
