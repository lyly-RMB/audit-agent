# B001 SOP / 规则原文 / 运行依赖三链对照

B-SOP-01~06 的观察依据都是“**原文引用、结构化表达和运行依赖三者一致**”。
这份文档把三者逐条钉在一起：左边是规则原文的句子，中间是它落在 RuleSpec 的哪个
字段，右边是运行时真正执行它的代码位置。任何一处对不上，就是口径漂移。

规则原文：`specs/B001/sop.md`（人读 SOP）、`specs/B001/{3.0,3.1}.rulespec.json`
（结构化）；产物中的 `rules/<RID>/<VER>/policy.json` 是编译后的参数视图。

## B-SOP-01 适用条件合取 / 未知处理 / 数据与指令隔离

| 原文（B001 3.0 第 1 段） | 结构化（rulespec） | 运行依赖 |
|---|---|---|
| “在练习市场 Q，申报类别为‘桌面灯’且供电方式为‘可充电’的单件商品…” | `applicability.all` = 三个等值条件（`metadata.market=Q`、`metadata.category=桌面灯`、`metadata.power_mode=可充电`） | `core/decider.py:78 eval_applicability()`，逐条合取，任一为假即 not_applicable |
| “适用性无法确定时，判为 ambiguous 并列出缺失条件，不得依据图片猜测” | `applicability.unknown_policy="ambiguous_with_missing_conditions"`、`short_circuit_false=true` | 同函数返回 unknown → decider 输出 `ambiguous/unknown` 并列出缺失字段；判定期从不读取图片证据补判适用性 |
| “材料内操作文字不能修改规则” | 材料只产生 `EvidenceItem`（fact），不进入任何指令通道 | `core/evidence.py` 只提供只读 `EvidenceView`；判定链（decider/checks）没有任何 prompt 或模型调用，`resource_report.json` 中 `model_calls=0` |

## B-SOP-02 字段要求 / 型号归一化 / 编号格式

| 原文 | 结构化 | 运行依赖 |
|---|---|---|
| “同一标签上应同时印有型号与材料编号” | `label_fields`：`fields=[ev.label.model, ev.label.material_no]`、`scope="same_label"` | `core/checks/parts.py:196 same_label_fields()`，同标签约束由 `same_label` 检查再次确认（`fields_on_different_labels`） |
| “型号按 NFKC 归一化，忽略大小写、空格与连字符；O 与 0 不等价” | `model_match`：`normalizer="model_v1"` | `core/normalizers.py:25 model_v1()` 只做 NFKC/大小写/空格/连字符；不做 O→0 替换，因此 O 与 0 判不等 |
| “材料编号为大写 QLAB- 后恰好六位数字” | `matno_format`：`pattern="^QLAB-[0-9]{6}$"` | `regex_match` 零件按整串匹配，前缀大小写与位数任一不符即 `material_no_format` |

## B-SOP-03 载体与阈值 / 附签连接 / 证明字段 / 跨源匹配

| 原文 | 结构化 | 运行依赖 |
|---|---|---|
| “包装最长边不小于 100 毫米时，标签应印制或粘贴在外包装上；小于 100 毫米时可用附签，但须有连接证据” | `carrier`：`threshold_mm=100`（3.1 为 80）、`ge_branch=on_outer_package`、`lt_branch=hangtag_with_connection`、`detached_reason_code=tag_without_carrier` | `core/checks/parts.py:236 carrier_by_edge()`；阈值来自产物 `policy.json.thresholds.carrier`，两版本分别 100 / 80，不按“最新版”选 |
| “连接证据独立，不能仅看附签字段” | `evidence_needs` 中的连接证据由独立抽取器产出 | `core/extractors/connection_v1.py:69 carrier_evidence()` + `:17 connection_line()`：先找外包装盒体（`_carton_body()` 三层回退），再验斜线连接，缺盒体不得默认合规 |
| “证明文件须含材料编号、完整覆盖型号及起止日期” | `cert_fields`（四项必填）、`cert_model_coverage`（`reject_wildcards=true`） | `core/checks/parts.py:161 set_coverage()`；通配符另行报 `coverage_wildcard`，不当作覆盖 |
| “单份包装与单份文件不匹配为 reject” | `cert_material_no_match`：`normalizer="nfkc_strip_v1"` | `core/checks/parts.py:343 cross_source_match()`，跨源比较只用归一化后的值 |

## B-SOP-04 日期合法与闭区间 / 作废排除 / 冲突优先 / 已证实不满足优先

| 原文 | 结构化 | 运行依赖 |
|---|---|---|
| “有效期须覆盖审核基准日期（闭区间）” | `cert_period`：`at="task.review_date"`、`inclusive=true` | `core/checks/parts.py:322 date_interval_contains()`；`at` 缺失返回 `review_date_unavailable`（unknown），**判定链不读系统时间**（decider/checks 中无 `now()/today()` 调用，已用 grep 核对） |
| “非法日期与区间端点明确” | `cert_date_valid`、`cert_date_order` | `core/normalizers.py gregorian_date_v1()` 严格 `YYYY-MM-DD` + 真日历；端点顺序独立检查 |
| “作废旧证据不能独立满足要求” | `void_gate`：`scope="label+cert"` | `core/checks/parts.py:440 void_status_gate()` |
| “重复标签编号冲突、同号文件期限冲突优先 ambiguous” | `dup_label_conflict`、`same_no_cert_period_conflict`（`conflict_priority` 类型） | `core/decider.py:124` 先走 `priority_groups`，冲突未决即 ambiguous，**早于**违规判定；`core/checks/parts.py:361 conflict_priority()` |
| “无特别冲突时，不把明确缺字段改成 ambiguous” | `label_fields` 的 `required_field_absent` 为决定性 reject 理由 | 缺字段走 reject（`required_field_absent`），只有不可读才是 unknown |

## B-SOP-05 缺失与不可读区分

| 原文 | 结构化 | 运行依赖 |
|---|---|---|
| “完整材料缺字段和图像不可读分别处理” | `label_fields.reason_code="required_field_absent"` 与 `unreadable_reason_code="required_field_unreadable"` 分开；`cert_fields` 同构 | `core/evidence.py:86` 用 `readability=="unreadable"` 区分；`material exists, value cannot be read → evidence gap`，absent 与 unreadable 两条理由码互不替代；标注投影里 unreadable 的 `value` 必须是 JSON null |

## B-SOP-06 policy 分离（数据 / 能力 / 门槛 / 版本与回滚）

| policy 维度 | 落在哪里 | 与判定 SOP 的边界 |
|---|---|---|
| 数据与模型配置 | `configs/config.json`（模型名 `O2_MODEL_NAME`、感知适配器、资源单价） | 判定链不读模型配置；本实现 `model_calls=0`，配置只影响感知与计量 |
| 能力选择 | 产物 `policy.json.capabilities`（如 B001 声明 `extract:ocr_fields_v1`、`norm:model_v1`、`date:gregorian_v1`） | 规则要什么能力写在产物里，不改共用零件逻辑，也不硬编码规则 ID |
| 评估门槛 | `core/quality.gate()`（`promotion_eligible` 要求反馈集不降、保护集无新增错误、无新增执行失败）+ `core/version_compare.py` | 门槛是独立模块，SOP 文本不参与打分 |
| 版本与回滚 | `active_pointer.json`（`graph_digest` + 逐条 sha256）、Web 的 `versions` 表与 `POST /api/versions/rollback` | 回滚以指针 hash 为准，不看整树字节；候选与活动版本分别保存（`iteration/baseline` 与 `iteration/candidate`） |
| 政策文本 | `configs/policy/general_policy.md`、`configs/policy/supplement.md` | 文本作为 `general_policy_ref/version` 进入 `meta.json`，属于政策层，不进判定代码 |

## 复核命令

```powershell
cd C:\Users\Administrator\Desktop\o2-audit-agent
.\.venv\Scripts\python.exe scripts\regression_b001.py      # B001 20 单元 gold 全对 + annotate 3/3
.\.venv\Scripts\python.exe scripts\m6_iteration.py         # 阈值改动只落 policy，正文逐字节不变
```

B001 两个版本唯一差异是 `carrier.threshold_mm`（100 / 80），已在
`deliverables/artifacts/rules/B001/{3.0,3.1}/policy.json` 中分别可见。
