# 50 条无样例规则：逐条对原文核 spec

50 条进阶规则没有任何公开样例，能证明的只有"引用对、字段真、能跑通"。
这份文档记的是另一件事：**把规则原文和 spec 逐条对读，看判定落点是否
真的按原文写**。方法、产出、以及还没核的部分都写在这里，不夸大。

## 一、方法

不按规则族的标题看（标题概括不了判据），按**原文里的判定动作**分类扫：

| 类别 | 原文特征 | 要核什么 |
|---|---|---|
| 缺失类 | "未提交 / 缺失 / 缺少 / 缺页 / 未列" | 缺失时是 reject 还是 ambiguous，spec 有没有对应分支 |
| 阈值类 | "小于 / 不超过 / 恰好 / 至少" | spec 的 op 与边界值是否同义 |
| 条件式 | "X 时……" | 条件是放在 applicability 还是 check 内；不成立时是否 not_applicable |
| 证据类型 | "只能由实拍图 / 设计稿判 reject" | 是否真的按 source_type 拦 |
| 冲突优先 | "优先 ambiguous / 不得改为 ambiguous" | priority_groups 是否与原文一致 |

第一轮先扫最容易出错、后果最重的一类：**缺失类**——因为"看不见"最容易被
写成 `unknown → ambiguous`，而原文往往明确要求 reject。

## 二、第一轮结果：12 条含缺失判据的规则

| 规则 | 缺失时原文要求 | spec / 代码落点 | 结论 |
|---|---|---|---|
| R001 包装主视图完整性 | 未提交主视图 → **reject**；遮挡不可确认 → ambiguous | 原先两者都走 `unknown_code=no_main_view` | **偏移，已修** |
| R003 证明文件页码齐全 | 缺页/超范围 → reject；页码不可读 → ambiguous | `reason_code` + `unreadable_code` 分开 | 一致 |
| R005 遮挡信息补证 | 已遮挡未补图 → reject；同一字段不能确认 → ambiguous | `reason_code` + `identity_code` + `unknown_code` | 一致 |
| R007 包装型号与申报匹配 | 明确缺失或不一致 → reject；读不清 → ambiguous | `field_present`(absent→reject) + `unreadable_reason_code` | 一致 |
| R008 套装型号覆盖 | 少/多型号 → reject；列表不完整可见 → ambiguous | 集合不匹配 → reject；源不可读 → `coverage_undecidable` | 一致 |
| R011 新旧型号映射 | 无替代关系 → reject | 两条 `cross_source_match`，缺字段走 unknown | 一致（前提由 `meta.old_model` 决定） |
| R016 支持地址格式 | 只有二维码无文字 → reject | `regex_match` 直接违规 | 一致 |
| R019 主型号位于正面 | 正面视图未提交 → **证据不足（ambiguous）** | `position_check` 的 `unknown_code` | 一致（原文自己要求 ambiguous） |
| R022 小包装附签例外 | 尺寸缺失 → ambiguous，不得从照片估计 | `carrier_by_edge` 取 `meta` 尺寸 | 一致 |
| R026 三角点标结构 | 缺任一元素 → reject | `shape_check` 的 `reason_code` | 一致 |
| R036 否定词完整保留 | 明确缺否定词 → reject；被遮挡 → ambiguous | `reason_code` + `unreadable_reason_code` | 一致 |
| R056 多件装数量条件 | 数量=1 → **not_applicable**；数量缺失 → ambiguous | applicability `gt 1` + `short_circuit_false` | 一致（原文直接写了 not_applicable） |

12 条里 1 条偏移，其余 11 条的 reject / ambiguous 分支在 spec 里都有明确落点。

### 第二层：包装字段的"缺失"根本没有产出

R001 修完后回头看上表，发现 R017 / R018 / R009 / R056 虽然 spec 写对了
（`field_present` / `uniqueness_check` 遇到 `absent` 就 reject），但**包装字段从来不会
产出 `absent`**：证明文件那条链（`doc_structure_v1`）会在页面清晰时给出"字段不存在"，
包装字段那条链（`ocr_fields_v1`）只在字段可见时产出，不可见就什么都不产出，状态落到
`unknown → ambiguous`。于是原文明确要求 reject 的几种情形全部被压成 ambiguous：

| 规则 | 原文 | 改前 | 改后 |
|---|---|---|---|
| R017 启用日/截止日 | 只给出一端不满足要求 | ambiguous | **reject** `valid_date_missing` |
| R018 双语名称 | 缺任一字段不满足要求 | ambiguous | **reject** `bilingual_field_missing` |
| R009 序列号唯一 | 缺号判为 reject | ambiguous | **reject**（前提条件已知时） |
| R056 内含物清单 | 数量>1 须有清单 | ambiguous | **reject**（前提条件已知时） |

做法与边界（`core/extractors/ocr_fields_v1.py::_absent_fields`）：

- 只有页面"作为整体被读到"才允许说缺失：页面上识别到标签边界，或非装饰文字行 ≥ 3。
  达不到就什么都不声称，字段保持 `unknown`。
- 字段名印了但值为空 → `unreadable`，不是 `absent`（与标签字段口径一致）。
- **格式 / 数值 / 日期类零件对 `absent` 仍然返回 UNKNOWN**：看不见值就不能判它格式错，
  所以 R015 / R016 / R037 等保持 ambiguous，没有被这次改动带偏。
- 同一字段一页清晰缺失、另一页不可读 → 判 ambiguous 而不是 reject（`field_present` 与
  `uniqueness_check` 都改成"先看有没有读不清的，再谈缺失"）。

验证：62 条冒烟里 R017 / R018 从 ambiguous 变为 reject，R015 / R016 / R037 不变；
64 个公开单元逐字段 0 变化；零件测试新增 6 条（99/99）。

## 三、R001 这条偏移具体错在哪

原文：**"未提交主视图，或明确裁去任一边界，判为 reject；遮挡导致不能确认边界时判为 ambiguous。"**

修改前的 `face_coverage(mode=edges)` 只有三个出口：

- 没有包装/附签材料 → `UNKNOWN(no_main_view)` → **ambiguous**
- 四边可见 → pass
- 只看到 1–3 条边 → `VIOLATED(main_face_boundary_cropped)` → reject

也就是说，"**一张主视图都没交**"和"**边界被挡住看不清**"被压成同一个 ambiguous。
原文把前者定成 reject，后者才是 ambiguous。

修改后：

```python
if not materials:                    # 未提交主视图
    return VIOLATED(missing_reason_code or reason_code)
if best >= need:
    return SAT(...)
if best == 0:                        # 画面里看不到边界
    if <存在可见遮挡证据>:            # 遮挡 → 无法确认
        return UNKNOWN(unknown_code)
    return VIOLATED(reason_code)     # 拍到但没拍到边界 → 裁去/未拍到
```

同时给 R001 的 spec 加 `missing_reason_code: main_view_not_submitted`，
并把改动落在生成器 `scripts/m3_gen_specs.py` 里（直接改生成的 json 会被
`m3_regression.py` 重跑生成器时覆盖——上一轮已经踩过一次）。

## 四、第二轮：十族逐条核完

第一轮只扫了"缺失类"12 条。第二轮把剩余规则按原文族逐条 dump 出来对 spec，
方法不变：只改确实写错的，改动落生成器，公开集必须 0 变化。十族全部核完，
本轮共修正 5 处偏移，其余与原文一致。

| 族 | 规则 | 结论 |
|---|---|---|
| 实拍证据完整性 | R001–R006 | 第一轮已核（R001 修） |
| 商品身份与型号 | R007–R012 | 一致；`model_v1` 确认保留 O≠0、I≠1，不做相似字符合并 |
| 字段完整性与格式 | R013–R018 | **R018 修**：补"双语版"适用门 |
| 标签位置与载体 | R019–R024 | 一致；R020 序列号 absent 经 `_gate` 返回 None→UNKNOWN，不会误判 pass |
| 图形与视觉关系 | R025–R030 | 一致；R027 圆在方左用严格 `<`，同横坐标判 violate |
| 警示与说明内容 | R031–R036 | 一致；R035 三语门控、R036 否定词遮挡→ambiguous 已公开验证 |
| 参数与数值边界 | R037–R042 | **R039 修**：区间端点按目标单位换算 |
| 证明与时效 | R043–R048 | **R046 修**：模糊作废标记→ambiguous |
| 跨材料一致性 | R049–R054 | **R052 修**：按申报型号配对规格，不借他型 |
| 适用边界与冲突优先 | R055–R060 | **R056 修**：非法数量→ambiguous；R060 留档不动 |

### 本轮 5 处偏移具体错在哪

1. **R039 区间单位**：`range_contains` 的 range_field 分支用区间印刷单位去解析
   申报裸数——`declared_height_cm=55` 遇到 `300-600mm` 被当成 55mm 误拒。
   改为申报值按 target 单位解析、区间端点乘 `units[unit]/units[target]` 换算。
2. **R046 模糊作废**：原文"模糊到无法确认是否为作废标记时判为 ambiguous"，
   但 `void_status_gate` 只认 readable+True，其余一律 SAT→pass。感知层补
   `void_unclear`（低分整词/残字），gate 改为逐标签/逐材料遍历，unclear→UNKNOWN。
   只对有正证据的残字判 unclear，空白页不猜。
3. **R056 非法数量**：原文"数量缺失或不是正整数时判为 ambiguous"，`gt 1` 把
   0/-2 判 not_applicable、1.5 判 applicable。新增 `gt_positive_int` op，
   非法操作数进 missing→APP_UNKNOWN。
4. **R018 双语门**：原文"标为双语版的包装"，字段字典确认 `language_mode` 为申报
   字段、总则禁止从外观推断适用条件→生成器加 applicability
   `metadata.language_mode eq 双语`（缺→ambiguous，中/英→not_applicable）。
5. **R052 规格配对**：`spec_for_declared` 只在"第一个型号行==申报型号"时产出，
   多型号证书会借错/漏配。改为按 `model_v1` 归一化找申报型号行，取其后、下一个
   型号行之前的 specification 行配对。

### 仍如实留档的边界

- **50 条无公开样例**，隐藏集表现无法自证；R059 仍无任何样例，只能靠零件级单测。
- **冲突优先**：`priority_groups`/`conflict_priority` 只在 B001 与少数规则上有
  明确原文，其余规则的冲突用法没有公开样例可验证，按总则默认处理。
- 唯一留档偏差仍是 R060 `ub47be305`（gold reject / 现 ambiguous），不借其他规则
  常量补齐。

## 五、这一轮的验证

| 项 | 结果 |
|---|---|
| 62 条 spec 五关体检 | A/B/C/D/E 全 PASS |
| 64 单元预测 | 改动前后逐字段 0 变化 |
| 公开集回归 | 抽样规则全精确，唯一已知偏差 R060 |
| 零件测试 | 128/128（本轮 R039×4、R046×13、R056/R018 适用性×12 等） |
| 规则冒烟 | 62/62 完成，零失败 |
| 产品测试 | 16/16 |
| Web 测试 | 36/36 |
| 干净环境 | 8/8，digest `e2d6d8e3d546…` |
| 打包 | 1053 文件 / 1.53 MB，逐文件 sha256 与来源一致 |
| 基线改动集 | 27 项 |

改动只落在"原文要求的判定动作、代码走错"这五处，没有为了让账面好看去调任何阈值。
