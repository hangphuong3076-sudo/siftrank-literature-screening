# SUBMISSION — SiftRank（文献筛选与智能排序）

> 作品：`literature-screening-ranking` / SiftRank v1.3.0
> 题目：Agentic Science Playground · challenge-2dd1f64c
> 公开代码：https://github.com/hangphuong3076-sudo/siftrank-literature-screening
> 本文件不含账号凭证、API Key、官方隐藏案例、预制答案或平台未提供的数据。

## 好任务

科研检索的瓶颈往往不是“没搜到”，而是**搜到之后无法可靠、可解释、可复核地筛**。题面点名的失败模式在真实初筛中反复出现：标题带关键词但研究对象/人群/设计不匹配；综述与原始研究混排；预印本与正式版、跨库重复导出、同一研究多篇报道被当成多篇；排序只有顺序和总分而无法按原文复核；真实检索有 query 命中与未命中、重复出现、先验标注和冲突意见，却很少被完整记账。

人工从头翻候选既慢又容易漏掉关键几篇；交给不透明的“智能排序”，又无法判断它的标准。**这道题的本质是让逐条判断与标注标准一致、关键文献进入优先复核位置、每条保留/待定/排除都可按原文复核**；对实际案例，还必须保留每次输入出现、原始 query/来源、版本关系和 case-native 输出契约。它值得做，因为系统综述初筛、开题调研与 R&D 情报筛选都依赖这一步。

## 好作品

**SiftRank v1.3** 是一个可由 Agent 调用、离线、纯 Python 标准库的 Skill。核心原则：**案例原生接口/输出契约 + 案例标注标准 + 实际输入事实，高于 Skill 默认规则**。v1.2 已验证“直接按案例标准写 result.json”这一方向（平台 72.0，高于 v1.0 的 65.0 与 v1.1 的 62.6667）；v1.3 在此基础上补齐案例原生交付能力，而不是再增加强制流水线。

**主路径（`SKILL.md`，直接产出）**

1. **先读全部原生输入与资源**：`/input/case.json`、`/input/task.md`，以及 `interface-example`、`execution-contract`、`environment/resources.yaml`、来源论文/PDF/附件。用 PDF text/render/OCR 工具读实际材料，抽取文本保留原文件+页码/行；示例记录/标签/数值只当格式，不当答案。
2. **枚举每条输入出现**：多个检索导出、`search.queries[].results[]`、keyed map 与嵌套候选都逐条保留（原始 id 可重复，并带 query/source 位置）。不先按 DOI/题名合并后丢行。
3. **立即写原生骨架**：从原生契约/示例确认顶层字段、每记录字段、标签字段、shortlist/ranking 字段与必需附件；每条出现一个 pending 占位，`status=partial`，严格 schema 不塞额外键。
4. **按案例标准逐条判定**：使用案例标签原值；区分 `required` 与 `priority`；题名命中不是证据，按原文写“题名命中词/原文证据/结论”；读摘要/正文/来源；缺摘要但有正文时用正文；preprint↔正式版、重复导出与同研究报告分别处理，保留每条出现与版本关系；prior labels/fixtures 不冒充 gold，冲突保留并裁定或 pending。
5. **可核对证据**：include/direct 与基于证据的 exclude 至少一条逐字引文，带 field 或 source_file+page/line/source_locator；数值证据附完整数值、单位、统计量与条件；不编造。
6. **查询、排序与 shortlist**：若提供/要求 query，记录 query 原文、范围、命中、遗漏与原因；query 命中和筛选决定分开，未命中记录仍要筛。按案例定义的排序/资格/公开阶段/tie rule 选代表；输出去重且有顺序的 `shortlist`（默认 canonical 记录 id），完整台账保留全部出现。若题面明确给出数值指标、方向、单位、cutoff 或公式，则按原文提取数值并精确比较/筛选（如 `reduction_pct = 100×(baseline−value)/baseline`；range 不当均值；未确认统计量/条件/冲突数值进 review，不强行排名）。
7. **诚实交付**：空集、缺摘要/年份、PDF/OCR/权限失败、标注/意见冲突、同分/边界、query 无法复现都在 status/uncertainty/review_queue/limitations/change_record 中说明；不宣称人工复核、实时检索、全球召回或官方分数。

**v1.3 机制摘要**

| 机制 | 做法 | 可复核落点 |
|---|---|---|
| 原生接口优先 | 读取 `interface-example`/`execution-contract`/task/contract；字段、标签、shortlist、附件按原生；示例不当答案 | 全部原生字段、`assumptions`、必需附件 |
| 每条出现独立 | occurrence 级记录，保留原始 id/query/source；重复行关联 canonical，不删行 | `records[]`、`occurrence_id`/`source`、`member_ids`、`duplicate_groups` |
| 去重短名单 | 只对合格代表做去重排序；shortlist 不含重复/pending/excluded；示范 k/短缺/边界平局 | `shortlist`、`ranking`、`counts`、`boundary_tie` |
| 查询账本 | exact query、scope、hits、omissions+reason；命中≠筛选 | `query_runs[]`（或原生字段）、`counts`、`evidence_log` |
| 来源与 PDF | 实际读取附件；提取文本作原文定位；无文本层用工具，不伪称已读 | `evidence[{quote,field|source_file,source_locator}]`、`sources` |
| 数值排序 | 仅题面明确时启用；原值/单位/统计量、公式、cutoff、精确比较、证据 | `rank_metric`/原生字段、数值 evidence、`ranking_rules` |
| 版本/冲突 | 版本特定判据只作用该版本；同研究报告关联不合并；先验意见与 fixture 保留、有据才裁定 | `relations`/`duplicate_of`、`prior_labels`、`conflicts`、`review_queue` |
| 判定与证据 | required/priority；案例标签原值；题面诱饵三段式；逐字引文和 confidence/rationale | `decision`/原生标签、`relevance`、`evidence_role`、`rationale` |
| 状态与变更 | 骨架→读源/查询→判定→归并→短名单→排序→核查；诚实状态/限制 | `status`、`uncertainty`、`limitations`、`change_record`、`evidence_log` |

**保留但非必需**：旧 `prepare → cards → assemble → commit → check` 审计流水线（固定权重/自动引文校验/独立 check）仍随包保留，供需要可复算的确定性排序或复杂契约时选择；它不是 v1.3 主流程。`screen.py validate` 是结构/覆盖/输入落地校验，不做语义裁判；它不 OCR PDF，来源文件以原文与原生契约为准。

**适用与边界**：给定研究问题、有限候选快照、可复核标注标准、原生输出契约（以及可能附带的 query/PDF/前序标注）；不负责实时数据库接入、全球召回、全文系统综述、人工双审或写作。无完整金标准时不报告 precision@k/recall@k/nDCG。有限快照/来源抽取限制与未验证项必须写入结果。

**资源清单**：`SKILL.md`、`README.md`、`SUBMISSION.md`、`CHANGELOG.md`、`LICENSE`、`GITHUB_URL.txt`；`assets/config.json`；`scripts/`（`screen.py` CLI、`lit_common.py`、`lit_screen.py`、`lit_output.py`、`selftest.py`）；`references/`（judgment-guide、method、output-contract、failure-modes）；`examples/`（`example_bundle.json` 6 个合成案例 + README）。共 18 个纯文本文件，大小 ~0.69 MB；无二进制/符号链接/第三方依赖；Python 3.9+ 标准库。

## 好效果

**实际平台结果（v1.3 尚未出分）**

- **v1.0.0**（attempt **184904**）：**65.0/100**，`outcome=partial`，当时榜单 rank 50；强制流水线。
- **v1.1.0**（attempt **185026**）：**62.6667/100**，`outcome=partial`；增加契约/证据兼容但保留强制流水线，未升反降。
- **v1.2.0**（attempt **185145**）：**72.0/100**，`outcome=partial`，当时榜单 rank 7。核心改动是直接产出、去掉强制流水线；评语仍为 *"Received and graded in full. Solid — refine for a more complete and rigorous solution."* 平台未给分项，72.0 是唯一官方结果，不能从公开作品反推出分项得分。
- **v1.3.0**（本次提交）：case-native 接口/出现级/短名单/query/来源/指标能力；分数待平台产生，本文件不预填。
- 公开参考（非本作品分数，也非受控实验）：`wuhedfdfd` 报告 65→64→69.67→71；`jiang123asad` 报告 72；`zhangkaihua88` 的 public v1.8.0 接口含 query ledger/occurrences/shortlist/prior-label/source-binding/metric 设计，但公开搜索未找到 organizer 的 `interface-example`/`execution-contract` 原件，**不能确认其字段就是官方契约**；其接口仅作为 v1.3 的通用设计参考，不作为隐藏案例答案或事实。

**可复核的本地证据（均非官方分数）**

- `scripts/selftest.py`：**128 项**合成断言通过；`tests/regression_review.py`、`edge_contracts.py`、`criteria_pollution.py`、`camel_test.py`：通过。
- v1.2 的独立 codex 审查（34 组复现，报告 2 个 P1 + 4 个 P2）已修复：虚构 record/ranking、gold 引文回退、忽略 case/task 自定义排序、priority_zone 溢出/k 忽略/record-ranking 不一致、示例文件名误当必需、prepare 文案、缺摘要/正文处理等；修复后其 34 组复现的预期通过/拒绝、本地测试和公开 71 分示例均重新验证。**未进行第二轮独立审查**。
- v1.3 的独立只读设计评审（codex）建议 native interface fidelity、occurrence 级记录与 shortlist、query/prior-label、不切回强制 assessments，并建议精简主文、谨慎启用 validator；v1.3 按此方向改写。它不构成官方成绩或独立语义验收。
- v1.3 的提交前独立只读内容审查（codex）结论为 **READY-WITH-FIXES**，发现 2 个 P1 + 2 个 P2 + 1 个 P3：① 两个 query 返回相同数组被折叠、同一 id 的两次出现只用一行并导致引文误拒；② shortlist 未拒排除项/重复代表/超 k/数字 id/空列表；③ 显式 shared rank 被误拒；④ 抽取文本引用不存在的来源文件仍可通过；⑤ 旧流水线泛化表述与因果化措辞。对应修复：按 query 路径保留不同来源、occurrence 容量检查、同 id 引文池、shortlist 成员资格/长度/代表检查、tie/case 规则放行、`source_file` 存在性检查、收窄 README/method/CHANGELOG 声明。审查者提供的 11 个反例现已按预期：3 个合法例通过，8 个坏例拒绝；本地 128 项 selftest、direct/回归/edge/污染/camel/公开 71 示例/旧流水线兼容与 34 组旧复现均通过。
- **仍未做第二轮独立复审**；校验器只做结构与输入落地检查，不是语义或官方评分裁判。残余限制：若来源文件存在，共享 `work/extracted/` 中一段无关文字仍可能只以 warning 通过，且校验器不能证明引文来自某页/某个候选文件；主指令要求在结果中写明原文件+页码/行并核对归属，不得把校验通过当作语义/页码验收。

**诚实边界**：没有取得官方隐藏案例输入、白板或评分日志；没有进行正式人工复核、双人筛选或真实在线检索。`interface-example`/`execution-contract` 的实际内容未公开获得，v1.3 的原生字段/query/指标处理是通用适配，依赖运行时读取实际资源；若官方 schema 与 fallback 不同，应以实际原生示例/契约为准并如实披露，不硬编码/伪造。OCR/PDF 依赖环境工具，无法解析的材料保持 pending/partial。平台另行评分，本文件不自行填报平台分。
