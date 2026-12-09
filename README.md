# O2 AI 商品审核官

SHEIN AI 创新挑战赛 Track A · O2 参赛作品。执行协议 **1.3.1**；规则基线 总则 3.0 / B001 3.0+3.1 / R001–R060。

核心原则：大模型只做规则编译、感知抽取、教师反馈裁决三件事；`label` 只能由纯代码三值判定器写入；所有事实先进证据库，判定器与 annotate 共用同一证据库。

## 当前进度

| 里程碑 | 状态 |
| --- | --- |
| M1 契约打通 | ✅ 通过 `scripts\m1_selfcheck.py`（19 项） |
| M2 B001 闭环 | ✅ 通过 `scripts\regression_b001.py`（9 项） |
| M3 60 条覆盖 | ✅ 通过 `scripts\m3_regression.py`（62 份 Spec 全部编译、64 单元 completed 100%、91 条零件单测） |
| M4 工程闭环 | ✅ 通过 `scripts\m4_selfcheck.py`（18 项，覆盖五条退出标准） |
| M5 产品与插件 | ✅ 通过 `scripts\m5_selfcheck.py`（4 条验收线：结论插件/比较 44、证据插件 20、插件框架 15、Web 34） |
| M6 提交就绪 | ✅ 代码、交付物、规则质量证据已完成（台账/迭代/候选激活/抽样重建/干净环境/交付目录/62 条体检与冒烟/50 条无样例规则逐条对原文复核）；产品层补了证据框画图与激活门槛拦截；方案报告 PDF（9 页）、演示视频（2:20）、AI 协作记录均已齐备 |

M2 已把 B001 打成真实垂直切片：离线 RapidOCR 感知 → 四个抽取器写事实 → 12 个检查零件 → 三值判定器写 `label`；公开开发集 20 个 B001 单元 gold 全对、conclusion 插件 Q=1.0，3 个官方标注目标 IoU 0.82/0.85/0.88。其余 44 单元仍诚实报 `execution_status=error`（`rule_not_compiled`），绝不会用 `ambiguous` 冒充。

M3-③ 新增：`occlusion_v1`（灰色遮挡块 vs 字段值区域，区分「没写」与「写了被挡」）、`face_view_v1`（按 `face_id` 把事实挂到面）、`shape_v1`（闭合三角/实心点/空心圆，空心圆内含墨迹即判不合格）、`geometry_v1`（页面边框四条边是否都在画面内、标准正视图标记、任务切线）、`color_v1`（饱和度判断黑白照 + 色块归类）、`printed_page_v1`（图内印刷页码）、`matrix_v1`（列表/网格两种组件表）；零件补 `occlusion_recheck`、`position_check`（face/region/标准视图三种口径）、`face_coverage`、`page_completeness`、`cut_line_cross`、`shape_check`、`color_dot_match`、`ratio_check`。RuleSpec 由 38 份扩到 60 份（+B001 两版共 62 份全部编译通过，0 lint 错误），公开样例 10 条全部跑回归：B001 20/20、R005/R010/R014/R021/R026/R035/R041/R048 各 4/4、R050 8/8、R060 3/4（唯一留档偏差）。零件单测 91 条全过。

M3-② 新增：`ocr_fields_v1` 补通用字段（主/兼容型号、批次、序列号、件数、地址、容量、净重/总重、内含物、版本、填充物）+ 逐行 `text.line`；`docs/M3_coverage.md` 列出 60 条的零件/感知/样例矩阵；`core/checks/parts_m3.py` 15 个纯逻辑零件（54→55 条单测）；`scripts/m3_gen_specs.py` 按规则原文生成 38 份 RuleSpec，`scripts/m3_regression.py` 做编译+开发集回归。当前 B001 20/20，R010/R014/R035/R048 全对，R021 2/4、R060 3/4（偏差与原因见文档）。

M5 新增：`core/version_compare.py`（修复/新增错误/未变化/仍错四集合 + 新增执行失败 + 版本不混算）、`plugins/conclusion.py` 与 `plugins/evidence.py`（结构层/内容层分开报告）、`plugins/suite.py`（独立进程、超时、崩溃隔离、禁用零调用）。产品层是 `web/`：stdlib `http.server` + `sqlite3`，零新增依赖；五视图（规则管理/构建状态/审核证据/版本比较/插件配置）、五个固定入口、16 项操作全部走 `service/` 与 `plugins/`，不另写判定。启动：`.\.venv\Scripts\python.exe web\server.py --port 8765`，细节见 `docs/M5_product.md`。

## 安装

```powershell
cd C:\Users\Administrator\Desktop\o2-audit-agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
```

Python 3.10+（本机验证 3.13）。

### 复现所需的官方资料包

公开开发集、规则包与协议校验工具来自赛事资料包，不随仓库分发。脚本按以下顺序自动查找：

1. 环境变量 `O2_AUDIT_PACK` 指向的目录；
2. 本仓库上一级目录下的 `O2_AI商品审核官_资料包`；
3. 本仓库内部同名目录。

```powershell
$env:O2_AUDIT_PACK = "D:\O2_AI商品审核官_资料包"   # 按实际解压位置修改
```

都找不到时会直接打印可照做的提示，不会静默跳过。唯一例外：`scripts\verify_official_copies.py`
在资料包缺失时退化为**冻结 sha256 基线**比对，因此在没有资料包的机器上也能跑通。

## 五类命令

```powershell
.\.venv\Scripts\python.exe app.py build    --rules  rules.jsonl --config configs\config.json --out build\baseline
.\.venv\Scripts\python.exe app.py infer    --input  inputs.jsonl --artifacts build\baseline --out runs\predictions.jsonl
.\.venv\Scripts\python.exe app.py annotate --input  tasks.jsonl --targets targets.jsonl --artifacts build\baseline --out runs\annotations.jsonl
.\.venv\Scripts\python.exe app.py iterate  --base build\baseline --feedback feedback.json --input tasks.jsonl --out build\candidate
.\.venv\Scripts\python.exe app.py evaluate --plugin conclusion --inputs inputs.jsonl --outputs predictions.jsonl --references gold.jsonl --out runs\report.json
```

退出码：`0` 成功；`2` 契约/参数/哈希不匹配；`3` 输出行未通过校验；`1` 未预期错误。每次失败都打印 `{"ok": false, "error_code": ..., "reason": ...}`。

## 自检

```powershell
.\.venv\Scripts\python.exe scripts\verify_official_copies.py
.\.venv\Scripts\python.exe scripts\m1_spec_selftest.py
.\.venv\Scripts\python.exe scripts\m1_selfcheck.py
.\.venv\Scripts\python.exe scripts\regression_b001.py
```

`verify_official_copies.py` 逐字节比对官方 `contracts.py` / `artifact_hash.py` / `normalization.py` / `quality.py` / `plugin_runner.py` 与 schema，任何改动都会失败。
`m1_spec_selftest.py` 覆盖 RuleSpec 结构与 linter 的负向用例（未知零件、写死 rule_id、伪造原文引用、缺阈值、路径前缀错误、优先级组引用缺失），以及 EvidenceItem 五态、bbox、跨单元材料的拒绝逻辑。
`m1_selfcheck.py` 一次跑完 M1 退出标准：官方 smoke、hash 向量、62 条构建幂等、64 单元 infer、3 标注行契约、iterate 基线不可变与哈希门、conclusion 插件 Q=1、两条负向控制。
`regression_b001.py` 是 M2 退出标准：两版本阈值唯一差异、20/20 gold、Q=1.0、90mm 阈值对照（3.0 pass / 3.1 reject）、79mm 双 pass、标注 3/3 且 IoU≥0.5、冷/热缓存判定一致、OCR 事实跨版本共享而证据包严格按版本隔离。

本地跑开发集时，材料默认解析到 `--input` 同目录；只有筛过的子集才用环境变量 `O2_MATERIALS_DIR` 指向官方 `assets` 目录，评测路径不依赖它。

## 目录

```
app.py               CLI 五命令
core/                官方模块（原样）+ RuleSpec/EvidenceItem/linter/产物契约
  perception/        PIL 载图、RapidOCR 适配、矩形/几何、字段行解析
  extractors/        label_boundary_v1 / ocr_fields_v1 / connection_v1 / doc_structure_v1
                     + occlusion_v1 / face_view_v1 / shape_v1 / geometry_v1 / color_v1
                     + printed_page_v1 / matrix_v1 + pipeline 调度
  checks/            35 个检查零件（parts.py + parts_m3.py）+ EvidenceView（只读证据库）
  decider.py         纯代码三值判定器（唯一写 label 的地方）
service/             build/infer/annotate/iterate/evaluate 唯一实现（CLI 与 Web 共用）
specs/               RuleSpec（B001 3.0/3.1 + 60 份 M3 规则，均由 m3_gen_specs.py 按原文生成）
plugins/             插件注册与隔离运行（官方 plugin_runner 原样）+ conclusion / evidence
web/                 本地工作台：stdlib http.server + sqlite3 + 纯静态前端（五视图 / 16 项操作）
configs/             模型配置（名称从配置读，密钥只走环境变量）+ 总则/policy 文本 + plugins.json
schemas/             官方 JSON Schema 原样
scripts/             官方副本校验、M1 自检、M2 回归、开发集切片、M3 零件单测 + Spec 生成 + 开发集回归、
                     M4 增量/iterate/对照/自检、M5 插件与 Web 验收
iteration/           iterate 裁决的证据留档（运行态，按需生成）
```

## 红线（实现 checklist）

1. build/infer/annotate/iterate 不打开 references / 保护集 / final 标签；只有 evaluate 的独立进程收到 references。
2. 密钥只从环境变量读取，不写入产物与输出。
3. 材料内文案只作为 fact，不进入指令通道。
4. 拒绝绝对路径、`..`、反斜杠、符号链接。
5. 不从 ID / 文件名 / 档案号 / 版式推断结论，ID 原样回传。
6. 缓存键必须含规则版本 + 材料 hash（M2 落地）。
