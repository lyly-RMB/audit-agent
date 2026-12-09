# M3 覆盖矩阵（R001–R060）

来源：`04_规则实现文档.md §3` 的逐条映射表。本表只记录「这条规则要靠哪些零件和抽取器」，以及当前代码里哪些已经能跑。

**当前盘点（2026-11-23，M3-③ 收口）**

- 检查零件：**35 / 35 已实现**。M3-③ 补齐了 `face_coverage`、`page_completeness`、`occlusion_recheck`、`position_check`、`cut_line_cross`、`shape_check`、`color_dot_match`、`ratio_check`，并给 `shape_check`/`position_check` 补了方形、实心星、圆-方次序、face 口径。
- 抽取器：**11 / 11 已实现**（新增 `occlusion_v1`、`face_view_v1`、`printed_page_v1`、`shape_v1`、`geometry_v1`、`color_v1`、`matrix_v1`）。`PERCEPTION_VERSION = perception-0.10.0`。
- RuleSpec：**60 条 + B001 3.0/3.1 共 62 份全部编译通过**（0 lint 错误，0 build error），达到 M3 退出标准。
- 开发集：64 个单元 `execution_status=completed` 100%，0 契约 invalid；B001 20/20；10 条有样例规则中 9 条全对，R060 留 1 条偏差（见下）。
- 零件级单测：`scripts/m3_part_tests.py` 91 条断言全过。

图例：✅ 有公开样例且全对｜🟢 已编译、开发集无样例（靠零件级单测与人工核验）｜🟡 已编译、有留档偏差｜🔴 未编译（缺感知或零件）。

**已知偏差（M3-③ 复测后仅余 1 条）**

- R060：`ub47be305`（gold reject / 现 ambiguous）——同一单元既有「外包装盒带型号」又有「附签带连接线」，`carrier.kind` 冲突；规则正文没有「较小」的阈值，按 04 §口径只能出 `rule_semantic_gap`。追平需把该阈值写进 clarification，不得借 80mm。

**M3-③ 修掉的三类感知缺陷（留档）**

- 标签切分：相邻两框共享边被 `detect_rects` 合并 → 新增 `rects.rule_bands()`（横线配对成 band）并把 `label.boundary`（边界是否真的画出来）作为独立事实，`same_label_fields` 在边界不可辨时出 UNKNOWN。
- 矩阵单元格：`_fact` 的 evidence_id 只取字段名，多个 `matrix.cell` 撞同一 id → 加 `tag` 参数（行/列或序号）保证唯一。
- 形状轮廓：`RETR_EXTERNAL` 会把画在三角内部的圆点当成嵌套轮廓丢掉 → 轮廓检索改 `RETR_LIST` 再用圆度/填充率过滤；三角形本身仍用 `RETR_EXTERNAL` 以免把粗线内圈数成第二个三角。


| 规则 | 族 | 零件 | 感知 | 样例 | 状态 |
| --- | --- | --- | --- | --- | --- |
| R001 包装主视图完整性 | F01 | face_coverage | face_view | - | 🟢 已编译（无样例） |
| R002 声明检查面覆盖 | F01 | face_coverage | face_view | - | 🟢 已编译（无样例） |
| R003 证明文件页码齐全 | F01 | page_completeness | printed_page | - | 🟢 已编译（无样例） |
| R004 附签连接关系取证 | F01 | connection_evidence | connection | - | ✅ |
| R005 遮挡信息补证 | F01 | occlusion_recheck | occlusion + ocr_fields | ✅样例 | ✅ 4/4 |
| R006 可变信息实拍证据 | F01 | source_type_gate | metadata | - | ✅ |
| R007 包装型号匹配 | F02 | normalized_equal | ocr_fields | - | ✅ |
| R008 套装型号覆盖 | F02 | set_coverage | ocr_fields | - | 🟢 已编译（无样例） |
| R009 序列号唯一性 | F02 | uniqueness_check | ocr_fields | - | ✅ |
| R010 主/兼容型号分离 | F02 | normalized_equal | ocr_fields + label_boundary | ✅样例 | ✅ |
| R011 新旧型号映射 | F02 | cross_source_match | doc_structure | - | 🟢 已编译（无样例） |
| R012 相似字符区分 | F02 | normalized_equal(model strict) | ocr_fields | - | ✅ |
| R013 材料编号格式 | F03 | regex_match | ocr_fields | - | ✅ |
| R014 批次日期流水号 | F03 | regex_match + date_valid | ocr_fields | ✅样例 | ✅ |
| R015 整件数量格式 | F03 | regex_match | ocr_fields | - | ✅ |
| R016 支持地址协议 | F03 | regex_match(https+host) | ocr_fields | - | ✅ |
| R017 日期区间有序 | F03 | field_present + date_valid + date_order | ocr_fields | - | ✅ |
| R018 双语字段成对 | F03 | field_present | ocr_fields | - | ✅ |
| R019 主型号在正面 | F04 | position_check | face_view + ocr_fields | - | 🟢 已编译（无样例） |
| R020 序列号在本体 | F04 | position_check | face_view | - | 🟢 已编译（无样例） |
| R021 同标签 | F04 | same_label_fields | label_boundary | ✅样例 | ✅ 4/4 |
| R022 小包装附签例外 | F04 | carrier_by_edge(80) | connection | - | ✅ |
| R023 不跨开封断面 | F04 | cut_line_cross | geometry + ocr_fields | - | 🟢 已编译（无样例） |
| R024 上半区位置 | F04 | position_check | geometry | - | 🟢 已编译（无样例） |
| R025 空心圆标志 | F05 | shape_check | shape | - | 🟢 已编译（无样例） |
| R026 三角点标结构 | F05 | shape_check | shape | ✅样例 | ✅ 4/4 |
| R027 成对图标次序 | F05 | shape_check + position_check | shape + geometry | - | 🟢 已编译（无样例） |
| R028 颜色编码匹配 | F05 | color_dot_match | color | - | 🟢 已编译（无样例） |
| R029 图标数量 | F05 | shape_check(count=3) | shape | - | 🟢 已编译（无样例） |
| R030 最小相对高度 | F05 | ratio_check | geometry | - | 🟢 已编译（无样例） |
| R031 固定警示完整 | F06 | exact_text_present | ocr_fields(text.line) | - | ✅ |
| R032 文案不自相矛盾 | F06 | text_conflict | ocr_fields | - | ✅ |
| R033 步骤顺序 | F06 | ordered_steps | ocr_fields | - | ✅ |
| R034 例外场景说明 | F06 | paired_conditions | ocr_fields | - | ✅ |
| R035 语言声明一致 | F06 | exact_text_present(by language) | ocr_fields | ✅样例 | ✅ 4/4 |
| R036 否定词保留 | F06 | exact_text_present + occlusion | ocr_fields + occlusion | - | 🟢 已编译（无样例） |
| R037 容量换算一致 | F07 | unit_convert_compare | ocr_fields | - | ✅ |
| R038 净重≤总重 | F07 | unit_convert_compare | ocr_fields | - | ✅ |
| R039 范围包含申报 | F07 | range_contains | ocr_fields | - | ✅ |
| R040 比例总和 | F07 | percent_sum | ocr_fields | - | ✅ |
| R041 双面数值容差 | F07 | unit_convert_compare(1%) | ocr_fields + face_view | ✅样例 | ✅ 4/4 |
| R042 日期加天数 | F07 | date_plus_days | ocr_fields | - | ✅ |
| R043 编号必填 | F08 | field_present | doc_structure | - | ✅ |
| R044 有效期覆盖 | F08 | date_valid + date_order + date_interval_contains | doc_structure | - | ✅ |
| R045 覆盖型号列出 | F08 | set_coverage | doc_structure | - | ✅ |
| R046 作废优先 | F08 | void_status_gate | doc_structure + label_boundary | - | ✅ |
| R047 文件版本一致 | F08 | normalized_equal(exact) | doc_structure | - | ✅ |
| R048 撤回日期边界 | F08 | conditional_trigger + date_interval_contains | doc_structure | ✅样例 | ✅ |
| R049 编号三方一致 | F09 | cross_source_match(3) | ocr_fields + doc_structure | - | ✅ |
| R050 组件逐项对应 | F09 | mapping_table_match | matrix 或 doc_structure | ✅样例 | ✅ 8/8 |
| R051 批次号区间 | F09 | range_contains(integer) | ocr_fields + doc_structure | - | ✅ |
| R052 规格对应 | F09 | mapping_table_match + cross_source_match | doc_structure + ocr_fields | - | 🟢 已编译（无样例） |
| R053 附图文字锚点 | F09 | cross_source_match(fields) | ocr_fields + doc_structure | - | ✅ |
| R054 共同编号冲突 | F09 | conflict_priority(same_no_different_party) | doc_structure + void | - | 🟢 已编译（无样例） |
| R055 充电品类触发 | F10 | conditional_trigger + exact_text_present | ocr_fields | - | ✅ |
| R056 多件装触发 | F10 | conditional_trigger + field_present | ocr_fields | - | ✅ |
| R057 两方案择一 | F10 | either_or_plan | ocr_fields + connection | - | ✅ |
| R058 生产日期定版本 | F10 | conditional_trigger + regex_match | ocr_fields | - | ✅ |
| R059 同级冲突 | F10 | clarification_gap + shape_check | shape + color | - | 🟢 已编译（无样例） |
| R060 未定义阈值 | F10 | clarification_gap + carrier_by_edge | connection | ✅样例 | 🟡 3/4 |

## 三条纪律（写 RuleSpec 时逐条对照）

1. 只在零件参数里表达规则差异，零件代码里不出现 rule_id。
2. 单位换算白名单只含原文明示项；容差只有 R041 的 1% 与原文明示的「恰 1.5 倍」「恰 100%」「恰 3 个」边界。
3. 语义缺口（R059/R060）只能输出 `rule_semantic_gap` 的 ambiguous，不得借别的规则阈值补齐，也不得标成工具失败。
