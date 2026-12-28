# SUBMISSION — SiftRank（文献筛选与智能排序）

> 作品：`literature-screening-ranking` / SiftRank **v1.4.0（证据优先·复核版）**
> 题目：Agentic Science Playground · challenge-2dd1f64c
> 公开代码：https://github.com/hangphuong3076-sudo/siftrank-literature-screening
> 入口：`SKILL.md`；运行接口与最小示例见 `references/output-contract.md`、`examples/README.md`。
> 本文件不含账号凭证、API Key、官方隐藏案例、预制答案或平台未提供的数据。

## 好任务

科研检索真正的瓶颈往往不是“没搜到”，而是**搜到之后无法可靠、可解释、可复核地筛**。题面点名的失败模式在真实初筛里反复出现：标题堆了关键词，摘要却研究不同对象/人群/设计；综述与原始研究混排；预印本与正式版、跨库重复导出、同一研究多篇报告被当成多篇；关键是有些真实输入还有 query 命中与未命中、重复出现和互相冲突的先验意见；排序只有顺序和分数，却说不清为何保留、为何第一。

本题 concrete scope 是固定研究问题、**九篇真实署名论文**、实际 query 输入与 all-record screening；`search09` 的 synthetic 重复导出/冲突意见是输入 fixtures，不是标准答案。人工从头翻候选既慢又易漏掉关键几篇；交给不透明的“智能排序”，又无法判断它的标准和可靠性。**这道题的本质是：逐条判断与可复核标准一致，关键文献进入用户会先看的位置，每条保留/待定/排除都能按原文、定位和理由复核；同时不丢输入出现、不误并版本、不剪掉应有的召回。** 它值得做，因为系统综述初筛、开题调研与 R&D 情报筛选都依赖这一步，而当前检索排序对研究对象/方法/证据是否匹配与可复核依据支持不足。

## 好作品

**SiftRank v1.4** 是一个可由 Agent 调用、离线、主要为纯 Python 标准库的 Skill（文本材料可用环境 PDF/OCR 工具读取）。它做的是**有限候选快照上的全量筛选、去重、分层排序与人工复核分诊**；不做实时数据库接入、全球召回、全文系统综述或论文写作。核心原则：

> **案例原生接口/输出契约 + 案例标注标准 + 实际输入事实 > Skill 默认规则。**

v1.2 采用“直接按案例标准写 `result.json`、不强制中间流水线”的路径并观察到平台 **72.0**（高于 v1.0 的 65.0 与 v1.1 的 62.6667）；v1.3 增加 case-native 字段/出现级/短名单/查询/指标支持后观察到 **71.0**，未显示总分提升。版本差异未作受控消融，不能据此认定某项具体能力导致了升降。v1.4 因此恢复并强化与 72 分结果相关的直接判定核心，把原生能力保留为**按需触发**，拟用第二遍复核和来源绑定改善判定与核验——这些改动尚无平台验证。

**主路径（`SKILL.md`，直接产出）**。工具/模型请求数随输入与 PDF 解析而变，**尚未测量官方 Agent 的请求数或耗时**；按一次读取、一次骨架、批量判定、必要提取、复核与可选校验规划，约为 7–12 次模型请求，这是估算而非实测。

1. **读案面，按需读源**：读 `/input/case.json`、`/input/task.md`；若存在 `interface-example`/`execution-contract`/`environment/resources.yaml`/schema，只读相关文件，没有就继续，不递归搜不存在资源。先读候选自带题名/摘要/元数据/query；缺摘要、摘要不足以判断 required、需要精确数值/全文细节，或记录可能合格/进入 shortlist/处于边界或冲突时，用环境 PDF/OCR 工具读来源相关页段并把真实抽取放 `/app/work/extracted/`，保留原文件+页/行/表；摘要已清楚不符 required 的排除项可不读全文。
2. **清点全部出现，立即写骨架**：枚举 `candidates`/`records`/`papers`/`works`/`search.queries[].results[]`/导出文件中的每条出现（原始 id 可重复），写真实 `case_id`、每条出现一个 pending 占位、原生字段与 `status=partial`；严格 schema 只放允许键。
3. **冻结判据，同一版本判一次**：逐条保留案例的 required 资格条件与 priority 排序判据（不得为凑数漏掉或把 priority 升格；案例未明确时再从研究问题推导 2–6 条并说明）；每条 required 记 `match`/`mismatch`/`unclear` + 逐字证据。有证据的 mismatch → 排除；unclear 且无独立排除证据 → pending；全部 match → 合格；priority 只影响顺序。相同版本的重复导出继承同一标签；**不同版本或同一研究的不同结果论文可分别判定、可有不同标签**，并写出差异证据。质量只取决于案例标签、原文证据与可复核判断，不靠题名词面。
4. **第二遍聚焦复核**：回看每条非 pending 的判据↔引文支持；双向检查题名诱饵（含“题名不含词但内容匹配”的漏检）；能由现有材料解决的 pending 就解决；相同版本簇标签一致，不同版本/同研究不同结果允许不同但证据写清；核对 top-k 边界、同分/cutoff/指标公式；修改写入 `change_record`。预算不足时优先保全量出现覆盖 + 真实标签/证据 + 诚实 partial。
5. **排序、shortlist、k 与显式指标**：案例排序/tie/阈值优先；没有时按唯一的默认比较序：资格/决策层 → 证据角色 → priority 命中 → 五维 `score`（仅未决冲突扣分；五个 0–2 锚点见 SKILL）→ 公开阶段（仅案例有偏好）→ 年份 → 题名 → 输入序。`shortlist` 是去重合格代表的有序列表；**明确给 k 才截断**，要求全量或未给 k 时列入全部合格代表，不自创 20% 上限。若题面明确定义数值指标（`value`/`reported_mean`/`reduction_pct`、方向、单位、cutoff、tie），按原文提取完整数值/单位/条件与证据，精确比较后再显示；range 不当均值，统计量/条件不明或冲突进 review，cutoff 外留在台账。
6. **查询、来源、交付**：有 query 时记录 literal、来源、范围、hits、omissions 与原因，命中≠筛选，未命中仍筛；已给结果不重跑。附件/文本按 `source_file`+页/行绑定，多个候选共用材料时按声明的 source bindings/行区间归属。必填附件真实生成。最后可选运行校验（不覆盖 `result.json`，只写 `work/direct_validate.json`）并修复结构错误。

**关键机制**

| 机制 | 做法 | 可复核落点 |
|---|---|---|
| 判据优先 | 从案例标准取 required/priority，逐条三值核对+逐字锚点；unknown 不等于 exclude | 原生标签、`required_checks`、`rationale`、`evidence` |
| 原生接口优先 | 有 native 契约/示例就逐字跟随字段、标签、shortlist、附件；示例/gold 不当答案 | 契约字段、`assumptions`、附件 |
| 全部出现守恒 | 同一工作只判一次，结果传播到每条出现；重复/版本仍各有行并保留原始 id | `records`、`member_ids`、`occurrence_id`、`duplicate_groups` |
| 版本/同研究 | 关系有据才合并；版本特定条件只作用该版本；不同论文/二次分析只关联不合并 | `duplicate_of`/`relation`、`study_id`/`companion_of` |
| 先验意见/fixtures | 保留原意见、来源与 fixture 性质；证据够才裁定，未决就 pending 并写双方 | `prior_labels`、`conflicts`、`review_queue`、`uncertainty` |
| 证据与错源防护 | include/direct 与有据 exclude 至少一条逐字引文；校验器绑定 source_file 与对应抽取文本，错源报错 | `evidence[{quote,field|source_file,source_locator}]`、校验报告 |
| 第二遍复核 | 证据对账、双向诱饵、pending 收敛、top-k/cutoff 边界；修改留痕 | `change_record`、`rationale`、最终标签 |
| 排序与召回 | 案例规则优先；去重合格代表；k 明示才截断，否则全部合格；同分/平局显式 | `shortlist`、`ranking`、`counts`、`boundary_tie` |
| 显式指标 | 仅在题面定义时启用；原文数值+单位+统计量+公式+精确比较+cutoff | 原生指标字段/`rank_metric`、数值 `evidence`、`ranking_rules` |
| 异常与边界 | 空集、缺摘要/年份、PDF/OCR/权限失败、冲突、同分、不可复现 query、预算尽 | `status`/`status_reason`、`uncertainty`、`limitations`、`review_queue` |

**适应条件与边界**：给定研究问题、有限候选快照（可含 query/PDF/前序标注）、可复核标注标准和输出契约。不负责实时数据库、全球召回、全文系统综述、人工双审/写作；不声称人工复核已发生或官方分数。PDF/OCR 解析失败、缺失、权限问题如实记录；无完整金标准时不报 precision@k/recall@k/nDCG。旧 `prepare→judgment cards→assemble→commit→check` 确定性流水线保留为可选审计工具，**不是 v1.4 主流程**，也不用于替代直接结果。

**资源清单**：`SKILL.md`、`README.md`、`SUBMISSION.md`、`CHANGELOG.md`、`LICENSE`、`GITHUB_URL.txt`；`assets/config.json`；`scripts/`（`screen.py` CLI、`lit_common.py`、`lit_screen.py`、`lit_output.py`、`selftest.py`）；`references/`（judgment-guide、method、output-contract、failure-modes）；`examples/`（`example_bundle.json` 6 个合成案例 + README）。18 个纯文本文件，约 0.75 MB；无二进制/符号链接/第三方依赖；Python 3.9+ 标准库（PDF/OCR 依赖环境工具）。

## 好效果

**实际平台结果（唯一官方证据；平台未提供分项）**

| 版本 | attempt | 平台分 | 方向 |
|---|---:|---:|---|
| v1.0.0 | 184904 | **65.0** | 强制确定性流水线 |
| v1.1.0 | 185026 | **62.6667** | 更多字段/规则，仍强制流水线；未升反降 |
| v1.2.0 | 185145 | **72.0** | 直接按案例标准写 result.json；去掉强制流水线 |
| v1.3.0 | 185457 | **71.0** | 加 native/occurrence/shortlist/query/指标能力；未升反降 |
| v1.4.0 | 本次 | 待平台产生 | 恢复 v1.2 判定核心 + 判据矩阵、两遍复核、全部合格 shortlist、错源校验；原生能力按需 |

这些是本作品的实际平台总分；不是分项、也不是受控消融（每版还可能有模型/系统随机性、案例与时间差异）。公开分数是参照而非因果证明：榜上当时最高 74.33、同模型公开 73.67；`wuhedfdfd` 报告 65→64→69.67→71（v4 删除中间层、直接写结果）；`jiang123asad` 报告 72。我们据此做了减法；v1.3 的 71 未显示总分提升，不能据此判断具体能力的效果，所以 v1.4 把重点转回判定正确性与可复核证据。**80 是未验证的冲刺目标；本次是最后一次提交候选，不承诺达到；本文件不预填 v1.4 分数，也不把公开作品当隐藏答案。**

**本地可复核证据（均非官方分数/隐藏案例）**

- 旧可选流水线 `scripts/selftest.py` **128 项合成断言**通过；`regression_review.py`、`edge_contracts.py`、`criteria_pollution.py`、`camel_test.py` 通过；公开 71 分作品的合成示例通过宽松校验（5/5 记录覆盖、3/3 引文）；旧流水线兼容探针通过。
- 直接路径校验器测试（`tests/direct_validate_test.py`，开发工作区）：连贯直接结果通过；缺记录/错 id/伪造引文/伪造 DOI/排名层错误/严格 schema 错误等被检出；**每条出现覆盖**、**shortlist 排除/重复/超 k/未知 id/空列表**、**同 id 出现引文**、**无合格项空 shortlist** 等反例通过相应检查。
- v1.4 新增来源归属正反例：声明 `source_file` 的抽取引文可验证；同一引文只出现在**另一份**抽取文本、所声明 source 的已匹配文本中不存在时，不再被当成已验证，而是报错；文件名仅前缀相同（如 paper 与 paper-other）或路径指向另一份同名文件也不会被误绑定。仅当声明来源存在可核对的 supplied/extracted 文本时才做此核对；未抽取的 PDF 只能给人工核验 warning，校验器不验证页码或语义（由独立复现确认）。
- **隔离盲跑（合成、非官方）**：把最终 Skill 包复制到隔离目录，交给一个全新的 DSH 子代理，只提供合成的 9 条原生案例（含题名诱饵、重复导出、版本对、冲突意见、query、缺摘要且带真实文本 PDF 的 P07）。子代理产出原生 `result.json`：**9/9 出现覆盖**，标签与预先手推的 9 条预期**9/9 一致**，`shortlist` 与手推的 5 个代表一致（未包含 P01-export）；**45/45** 硬证据引文经当前校验器验证，严格 schema 与宽松校验均通过；它实际用 pypdf 读取 P07 的 PDF 并把抽取文本绑定到原文件页码。该实验只测“新 Agent 按 Skill 完成一个合成原生契约”的可执行性，**不是官方案例、基础 Agent 对照或平台分数证据**；案例和结果均在开发工作区，不在提交包内。
- 旧流水线合成快照（18 条，5 篇核心原始研究；非官方、非基础 Agent）上，朴素词面基线 vs 流水线：top-5 核心 3/5→5/5，重复/版本占位 2→0，应排除标题陷阱 1→0，13/13 决策有已验证引文，81/81 引文通过，8/8 权重扰动 top-k 不变，两次组装字节一致。**这只证明确定性流水线机制，不代表 v1.4 直接路径或平台基础 Agent 对照**；平台自行用固定案例/基础 Agent 做比较，我们不把本地合成表冒称质量增益。
- 未使用外部 LLM 评审冒充人工复核；未做系统综述 PICO/PRISMA 全流程；无完整金标准故不报检索指标。

**独立审查与处置（不构成官方分数）**

- v1.0 起多次独立 codex 只读审查；v1.2 的 **34 组复现**（2 个 P1 + 4 个 P2）均已修复并回归：虚构 record/ranking、gold 引文回退、忽略 case/task 自定义排序、priority_zone/k 不一致、示例文件名误当必需、缺摘要/正文处理等。
- v1.3 提交前独立审查 **READY-WITH-FIXES**（2 P1 + 2 P2 + 1 P3）发现并修复：不同 query 的同结果数组被折叠、同 id 出现引文误拒、shortlist 漏检、合法 shared rank 被误拒、来源不存在仍可通过、旧文档泛化措辞；11 个反例现按预期 3 过/8 拒。
- v1.4 再做两路独立只读审查（实现/评分视角）：共同指出 v1.3 的负担（先读全部资源、逐出现重复判定、query 重放、默认 20% shortlist、弱化了 v1.2 的逐维评分）；并复现“引文来自另一抽取文本仍通过”。处置：主指令压到约 **13.5 KB**（细节在 references）、按证据需要读源、相同版本重复只判一次后传播（不同版本可异标）、k 未给则全部合格、恢复五维透明分与唯一比较序、按 source_file/抽取文本绑定并让错源成为 error、补全量 shortlist 集合核对、路径/前缀碰撞与 locator 归属校验、测试同步。实现审查随后发现的两个 P1（缺源处理崩溃、带空格 PDF 文件名误报）及 P2（错误归属仍计入 verified）均已修复并复跑正反例；最终定向复核对当前 `lit_output.py` 给出 **READY**（无剩余 P1/P2：29 个来源探针、错主计数、原始 native09 合法结果和截断负例均符合预期）。评分审查在修正后建议提交当前 v1.4，并明确 80 仍缺乏官方增益证据。另 1 路建议的 12 次 base-vs-skill 本地对照**未做**；我们不以未执行实验声称增益。
- 审查者做的 9 条 native 契约手推（**本地合成走查，不是官方模型重跑**）：9/9 覆盖、9/9 引文、5 个合格代表、严格 schema 0 错；这不是官方标签准确率、基础 Agent 对照或 80 分证据。审查发现的 no-k 全名单漏检、重复导出被误计为必选、前缀错源、locator 错主等已修并复测；无官方隐藏输入、输出、白板、分项或评分日志。**v1.4 尚无官方平台分数或分项。**

**诚实边界与 80 分目标**

没有官方案例输入/输出、白板或分项，无法知道 72→71 的精确原因，也无法保证最后一次提交达到 80；公开最高分当时为 74.33，80 高于已见公开值，属于冲刺目标而非已证上限。我们不再用“字段更多”“审计更长”替代判断质量，也不退回强制流水线或复制 v1.2；v1.4 的变化是判据矩阵、两遍复核、全部合格 shortlist、来源错配拦截和按需原生能力。最终分数由平台在 3 个固定案例、基础 Agent/Skill Agent 对照与 3 次重复上独立产生。本文件只报告已验证事实与未验证项，不自行填报任何官方分数。
