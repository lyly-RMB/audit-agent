# M4 工程闭环：依赖图、增量重建、iterate 裁决、资源计量、对照测试

对应设计文档：02 §6.2（依赖图与增量）、02 §7（迭代）、02 §10（资源计量）、03 §M4（任务与退出标准）。

一句话结论：**M4 的五条退出标准全部以脚本断言固化，`scripts\m4_selfcheck.py` 18/18 通过。**

## 1. 依赖图与影响闭包（`core/dependency.py` + `service/build.py`）

节点五类，缺一类就漏重建：

| 节点 | 含义 | 变化含义 |
| --- | --- | --- |
| `rule:<RID>@<VER>` | 该版本 RuleSpec 的摘要 | 规则作者改了 spec |
| `check:<type>` | 检查零件 + 版本号 | 零件版本变了 |
| `extract:<name>` | 抽取器 + 版本号 | 抽取器版本变了 |
| `module:<path>` | 实现该零件/抽取器的源文件 | **只改代码没 bump 版本** 也照样失效 |
| `norm:` / `date:` | 归一化与日期能力 | 总则口径变化 |

边方向是「依赖 → 被依赖」，因此变更集要沿**父边**反向传播：`reverse_closure()` 从变更节点向上遍历，`affected_rules()` 只保留 `kind=rule`。影响列表永远是图算出来的，不是手维护清单——`scripts\m4_incremental.py` 有一条断言专门比对 `closure == 直接依赖 shape 节点的规则集`，另一条断言确认 matrix 相关规则不会漏进来（不过度重建）。

`service\build.py run(..., previous_dir=...)` 的增量路径：

1. 先用所有 spec 摘要建当期图，与 `previous/dependency_graph.json` 求 `changed_nodes`；
2. `affected_rules` 得到必须重建的规则；
3. **未受影响且 previous 里存在条目** → `copytree` 复用原目录，`sha256`/`artifact_version` 原样搬运（`status="reused"`），不重新 lint、不重新序列化；
4. 受影响或首次构建 → 走原编译与 lint 路径（`status="built"`）；
5. 落盘 `dependency_graph.json`（节点 hash + 边）、`active_pointer.json`（graph_digest + 每条规则 sha）、`build_report.json` 的 `incremental` 段（changed/affected/rebuilt/reused）。

实测（`.m4_check/v1 → v2 → v3`）：

- v2 把 B001 3.0 的 `threshold_mm` 从 100 改到 90 → `changed_nodes = ["rule:B001@3.0"]`、`rebuilt = 1`、`reused = 61`，61 条复用条目的 sha 与 v1 完全一致；
- v3 用回原 spec → 只重建 B001 3.0，`active_pointer` 的 62 条 sha 与 graph_digest **全部回到 v1**（回滚恢复原 hash）。

一个必须记住的口径：`build_report.json` 记录「这次谁被重建」，属于运行元数据，**不属于版本身份**。回滚是否成功，看 manifest 条目 sha + engine sha + graph_digest，而不是整棵树的字节；否则 v1（62 条 built）与 v3（1 条 built + 61 条 reused）永远不可能相等。

## 2. iterate：从「全 defer」到有依据的逐条裁决

`service\iterate.py` 的安全边界（M1 起就在）保持不变：baseline 只读、候选目录必须不存在、反馈的 `base_artifact_sha256` 必须等于 baseline 摘要、报告写完后再校验 baseline 未被改动。

新增裁决器只有三种出口，全部可追溯到规则原文：

- **reject**：建议里出现了「数值+单位」判据，但该数值**没有出现在规则正文**。判据是正则要求「同一个数字 + 同一个单位」在正文出现，防止 `80mm` 借 `100 毫米` 的近似混过去。拒绝理由会点名这个虚构数字，`rule_citations` 引用规则原文整句。这正是 R060 那条留档偏差的正确处理姿势：不得借 R022 的 80mm 或教师给的数字补齐阈值。
- **accept**：建议有规则正文支持、且当前 spec 的对应参数与之矛盾 → 只改那一个参数位，改完立刻从磁盘重新 `rulespec.load` + `lint`，lint 有 error 就回滚并转 reject。`rule_text.md` 不动（有断言逐字节比对）。M6-③ 起参数位不再只有 `threshold_mm`，见下「诊断驱动补丁目录」。
- **defer**：repair 集合里没有该单元 / baseline 没这个版本的产物 / 建议只改结论而无规则依据 / 正文提到了数值但 spec 没有可写的参数位。

accept 之后做的是**重新密封**，而不是「假装产物变了」：重算被改规则目录的 `path_digest` 写回 manifest 条目、同步 `dependency_graph` 的 rule 节点 hash、同步 `active_pointer` 的 sha 与 graph_digest。因此 candidate 可被下一次 `build --previous` 直接当作前序版本使用。

`iteration_report.json` 字段照 `02_协议与评分\迭代反馈协议.md`：`base_artifact_sha256 / action(changed|no_change) / decisions[{packet_id, decision, reason, rule_citations}]`，额外加了 `applied_patches` 便于审计。

### 2.1 M6-③ 升级：诊断驱动的规则修复 agent

升级前裁决器只是个「阈值调节器」：accept 路径只认 `threshold_mm` 一个参数位，其余规则语义修正（op 方向、适用门）一律 defer 给人工。本轮把自主性扩到 spec 层语义修复，同时不碰已验证的判定核心：

- **先诊断**：每条裁决都带结构化 `diagnosis`（`spec_encodes` 当前 applicability/checks 编码、`observed` 观测结论、`gap` 缺口、`hypothesis` 动作假设）。可选 `--predictions PREDICTIONS_JSONL` 传入预测 trace 时，`observed` 取该单元真实 conclusion/reason_code/applicability；不传则退化为结构化诊断，向后兼容。
- **补丁目录**（reject 守卫仍最先跑，编造数值照旧 reject）：
  - `threshold`：正文原值 → `threshold_mm`（原有）。
  - `op`：建议含注册 op token（如 `gt_positive_int`），且正文带对应程度词锚点（`正整数`/`不小于`…），且存在当前 op 不同的真实参数位 → 换 op。覆盖 R056 那类「比较方向/非法值」修正。
  - `applicability`：建议含申报字段名（字段字典 §2/§3 内）+ 正文逐字出现的取值（如 `language_mode` + `双语`）→ 插入适用门。覆盖 R018 那类「适用条件」修正。
  - 每种补丁都过 `lint(strict_parts=True)`，失败回滚转 reject；接地三要素＝注册 op/申报字段 + 正文锚点 + 真实参数位，不做模糊 NLP。
- **安全网不变**：baseline 只读、candidate 过晋升门槛（反馈集升、保护集不降）才激活。agent 负责提议+落地，门槛负责否决。
- 报告新增 `agent{mode, catalog, predictions_provided, patches_by_kind, diagnosed}`。

验证：`scripts\m6_agent_upgrade.py` 24/24——R056 op 补丁与 R018 适用门补丁均从「升级前 defer」变为「自主 accept」，未接地 op 被 defer、编造数值被 reject、诊断齐全、baseline 字节不变。既有 `m4_iterate` 17/17、`m6_iteration` 20/20 不受影响。感知/抽取器代码级修正（R039/R046/R052）仍归工程，agent 给诊断并标「需工程实现」，不越权改代码。

## 3. 资源计量（`core/metering.py`）

- 计数点放在 `pipeline.build()` 里，按抽取器分列：`ocr.line_scan`、`rects.detect`、`label_boundary_v1`、`ocr_fields_v1`、`face_view_v1`、`shape_v1`、`occlusion_v1`、`geometry_v1`、`color_v1`、`connection_v1`、`doc_structure_v1`、`matrix_v1`、`printed_page_v1`；
- 时间只用 `time.monotonic()`，报告里是 `monotonic_seconds`，不吃系统时钟跳变；
- 价格：`price_version` 来自 `configs/config.json` 的 `resources.price_version`（当前 `price-2026.11`），`model_call_price_units` 未配置就写 `null`，`cost_units` 同样恒为 `null`——不估算、不伪造；
- 本方案本地 OCR/几何全部离线，`model_total = 0` 是事实而不是缺省值；
- 仓库根 `resource_report.json` 由 `scripts\m4_selfcheck.py` 汇总 build + infer 两个批次生成。实测 64 单元、866 次抽取器调用、32.0 秒、缓存 miss 64。

计量会污染「两次构建字节相同」的幂等断言，所以 build 的 `--resource-report` 是**可选参数且写在产物目录之外**，默认不写。

## 4. 对照测试（`scripts\contrast_gen.py`）

三类对照，期望标签只用两个可信来源（公开 gold + 04 文档版本锚点），绝不从新像素反推：

| 家族 | 变的是什么 | 期望 | 实测 |
| --- | --- | --- | --- |
| fact | 申报型号 `EDU-753` → `EDU-754`（图片仍印 753） | 结论必须跟着事实走 → reject | 2/2 |
| layout | 页面加白边 / 整体缩到 85% | 结论不得移动 | 42/44 |
| version | B001 3.0 ↔ 3.1 换版本（≥100mm 时阈值差异不生效 → 不变；79/90mm 用 04 锚点） | 跟版本口径 | 18/18 |

合计 62/64 = **96.88%** ≥ 90%。两处失败都在 R060 的 `ub47be305` 上（gold reject，我们按正文只能给 `rule_semantic_gap` 的 ambiguous）：放大/缩小后从「语义缺口 ambiguous」变成「读不清 ambiguous」，属于同一留档偏差的延伸，不当作新缺陷。

刻意排除「水平镜像」变体：镜像后字形不可读，此时输出 ambiguous 是正确行为，拿来当对照失败会污染指标。

## 5. 复跑方式

```powershell
cd C:\Users\Administrator\Desktop\o2-audit-agent
.\.venv\Scripts\python.exe scripts\m4_selfcheck.py      # 五条退出标准 + 资源计量，18 项
.\.venv\Scripts\python.exe scripts\m4_incremental.py    # 依赖图/增量/回滚，16 项
.\.venv\Scripts\python.exe scripts\m4_iterate.py        # iterate 裁决，17 项
.\.venv\Scripts\python.exe scripts\contrast_gen.py      # 对照生成 + 自评，<90% 退出码 1
```

复跑前须知：`m4_incremental.py` 会组装 `.m4_check\all_rules.jsonl`（官方 62 条），`m4_iterate.py` 与 `contrast_gen.py` 都依赖它；三个脚本都会自建 `.m4_check\` 下的工作目录，不写仓库里的 `specs\`。

## 6. 遗留

- R060 `ub47be305` 仍是唯一公开偏差（gold reject / 现 ambiguous），M4 不碰它——补阈值就等于凭空发明规则口径。
- `traces/infer_*.jsonl`（02 §10 的单单元 trace）目前由 `infer` 写成 `<out>.trace.jsonl`；落到 `traces\` 目录与五视图展示，留给 M5 产品层一起收口。
- `ledger/60条建设台账.csv` 尚未生成，M5 与后台「60 条台账状态计数」一起做。
