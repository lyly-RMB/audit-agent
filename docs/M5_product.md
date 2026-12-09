# M5 产品与插件：本地工作台

M5 的目标是把 M1–M4 的能力变成一个**能点的产品**，同时让评分细则里的
L-FUNC 与 P-TASK 逐条可验证。本文记录三件事：插件层交付了什么、Web 层怎么做
的、16 项操作各自的证据在哪里。

全部自检：`.\.venv\Scripts\python.exe scripts\m5_selfcheck.py` → 4/4 条验收线。

## 1. 技术形态的选择

02 文档建议 FastAPI + 轻量前端，但 02 §4.7 明确「技术形态不限，能力必须齐」。
`.venv` 里没有 fastapi / uvicorn / starlette / jinja2 / pydantic，而 M6 要求
干净环境可复现。因此 Web 层用 **stdlib `http.server` + `sqlite3` + 纯静态前端**：

- 零新增依赖，`requirements.txt` 不变，M6 重建环境不会多一步。
- 单线程服务端 + 单 SQLite 连接：一个操作员、一份状态，请求天然串行，没有并发写冲突。
- 业务逻辑**全部**走 `service/`、`plugins/`、`core/`，Web 层不写第二套判定
  （02 §9：界面不得另写一套逻辑）。

```
web/
  db.py       SQLite schema + Store（rules/builds/build_items/audits/audit_units/
              plugin_config/versions/events）
  ops.py      操作层：16 项操作的真实实现，全部复用既有 service
  server.py   路由 + 静态文件 + 错误包封
  static/     index.html / app.js（五视图、五个固定入口）
  data/       app.db、builds/、audits/、exports/（运行时产物，不入评审）
```

启动：

```powershell
cd C:\Users\Administrator\Desktop\o2-audit-agent
.\.venv\Scripts\python.exe web\server.py --port 8765
# 浏览器打开 http://127.0.0.1:8765
```

## 2. 插件层（M5-①~③）

| 插件 | 作用 | 关键口径 |
| --- | --- | --- |
| `conclusion` | 结论质量：accuracy / machine_review_rate / machine_accuracy / 错误分类计数 | 只读 outputs 与 references，缺失/重复/错版本都单独计数 |
| `evidence` | 证据依据：结构层 + 内容层分开报告 | 结构层查材料存在、页号一致、bbox 合法；内容层用同一离线 pipeline 重抽该单元，比较投影文本相等 + bbox IoU ≥ 0.5；无 `materials_root` 时只做结构层，`content_supported_rate=null` 并写明原因 |
| `suite` | 框架：注册式接入、独立进程、超时、崩溃隔离、禁用零调用 | 报告强制覆盖 `plugin_id`（runner 会往里塞 entry 串）；失败只记录不阻断主流程 |

三条验收线：44 + 20 + 15 项全绿。

## 3. Web 五视图与 16 项操作

五视图：规则管理、构建状态、审核证据、版本比较、插件配置。
五个固定入口：① 导入全部规则 ② 单条真实构建 ③ 证据定位 ④ 候选激活 ⑤ 版本回滚。

| 编号 | 操作 | 端点 | 证据（`scripts/m5_web_tests.py`） |
| --- | --- | --- | --- |
| P-TASK-01 | 导入全部规则 | `POST /api/rules/import` | 62 条记录 / 61 个唯一 ID（60 进阶 + B001 两版），列表带版本 |
| P-TASK-02 | 重复导入 | 同上 | 再次导入 `imported=0`，记录数不变 |
| P-TASK-03 | 坏行定位 | 同上（可传 `content`） | `(2, invalid_json)`、`(3, rule_text_missing)` 精确到行 |
| P-TASK-04 | 单条真实构建 | `POST /api/builds {"kind":"single"}` | 任务 ID ↔ 真实 pid + `artifact_manifest.json` / `active_pointer.json` |
| P-TASK-05 | 批量状态计数 | `POST /api/builds {"kind":"batch"}` + `GET /api/builds/{id}` | total=60，built/error/pending 各自可见 |
| P-TASK-06 | 失败过滤 | `GET /api/builds/{id}?error_code=` | 只返回该错误码的条目 |
| P-TASK-07 | 证据定位 | `GET /api/audits/{id}/units/{uid}` + `GET …/materials/{mid}` | 材料相对路径 + 页号一致 + bbox 就绪；**材料图直接在面板里显示，证据框画在图上**（图片只按单元自己的输入记录解析路径，请求里不能带路径） |
| P-TASK-08 | 规则原文追溯 | `GET /api/rules/{rid}/{ver}/text?match=` | 命中句 + 正文 sha256 |
| P-TASK-09 | 结果对比 | `POST /api/compare` | 走 `core/version_compare`，同一版本两次审核无 delta |
| P-TASK-10 | 重试幂等 | `POST /api/builds/{id}/retry` | 两次调用同一个新任务，旧任务标 `superseded` |
| P-TASK-11 | 中断恢复 | `POST /api/builds/{id}/resume` | `limit=3` 停在中途，续跑保留 3 条、处理 57 条、剩余 0 |
| P-TASK-12 | 导出 | `GET /api/audits/{id}/export?format=` | 行数 64、唯一 ID 64、版本集合与后台一致 |
| P-TASK-13 | 候选激活 | `POST /api/versions/activate` + `GET /api/versions/gate?build_id=` | 版本指针 + pointer sha256 + 62 条目；**激活前按 candidate 摘要匹配 iterate 的 `gate_report.json`，`promotion_eligible=false` 的候选被拒绝（409 `promotion_gate_failed`）、活动指针不动、留事件；显式 `force` 才放行并标记 `forced`** |
| P-TASK-14 | 版本回滚 | `POST /api/versions/rollback` | 回到上一版指针，sha256 与前次一致 |
| P-TASK-15 | 插件配置 | `GET /api/plugins` + `POST /api/plugins/{id}/toggle` + `POST /api/plugins/run` | 禁用 evidence 后 `called=['conclusion']`，`skipped=['evidence']`；开关回写 `configs/plugins.json` |
| P-TASK-16 | 重启持久化 | `GET /api/state` | 关服务再起同一 DB，rules/builds/audits/plugins 的 ID 全等，活动版本仍在 |

P-UX：五视图与五个固定入口在发布出去的 HTML 里可查（不是口头承诺）；单条结果给
五项解释（规则 ID/版本、规则原文 + sha、结论 + 理由、材料/页/区域、产物版本 +
pid）；坏规则、缺单元、未导入规则三种失败都以 `error_code` 出现在面板，而不是
500 堆栈。

## 4. 三个口径决定（避免评委追问时口径漂移）

1. **批量 60 与整包 62 是两件事。** P-TASK-05 要的是「60 条进阶规则的总计」，所以
   `kind=batch` 只建 R001–R060 的 60 个条目；而一次审核要覆盖 64 个单元（含
   B001 3.0/3.1），所以另设 `kind=bundle` 一次性构建全部 62 条并可直接激活为版本。
   两者都保留，各自对应一条评分要求，不混用。
2. **任务 ID 对应的是真实进程与产物，不是「已排队」。** 构建走 `subprocess.Popen`
   记录真实 pid、返回码、产物目录；进程结束后台仍可在构建视图里查到 pid 与
   artifact_version（`bundle` 的 62 条共享同一 pid，`batch` 的每条各自一个 pid）。
3. **「中断恢复」用可控中断而非强杀进程。** `batch` 支持 `limit`，跑到上限即停在
   `interrupted`，已完成条目不重跑；`resume` 只处理 `pending`。这是可重复、可断言的
   中断语义；强杀子进程会让 pid/返回码变得不确定，反而不利于评审复现。

## 5. 在评分要求之上做的两处改造（M6 第二轮之后）

1. **证据区域从"数字"变成"看得见的框"。** P-UX-02 要求材料/源页及可用区域定位；
   原来只给 bbox 四个数。现在单元详情按被引用的材料各渲染一张图，把每条证据的
   bbox 画成红框，并在图下按编号列出对应事实。后端只新增一个只读路由
   `GET /api/audits/{id}/units/{uid}/materials/{mid}`：路径来自该审核的输入文件并经
   `core.files.resolve_material` 校验，不接收请求里的路径，不属于该单元的材料返回 404
   （`m5_web_tests.py` 有两条断言）。纯静态 CSS 定位，没有新增依赖。
2. **候选激活与 iterate 门槛绑在一起。** B-ITER-04 要求"评估、选择、活动指针一致"。
   原来激活按钮不读门槛结论。现在 `iterate` 产出的 `gate_report.json` 以候选产物集
   的摘要封存，激活时用同一摘要匹配：反馈集未提升 / 保护集退化 / 新增执行失败的候选
   不能成为活动版本，面板给出两组准确率与报告路径；确需强制时显式点击"仍要强制激活"，
   事件里记 `forced=true`。同一摘要有多份报告时取"全部通过才可晋升"
   （`m6_product_tests.py` 新增 6 条断言，16/16）。

两处都只是把已有产物（bbox、gate_report）接到界面上，没有新增任何判定逻辑。

## 6. 已知边界

- 没有门槛报告的构建（`bundle` / `single`）不受门槛拦截，因为它们不是 iterate 的候选；
  门槛只对"由反馈驱动产生的候选"有意义。
- 门槛匹配依赖 `iteration/**/gate_report.json` 留在仓库内；删除留档后激活将退回到
  "无门槛结论"，面板会显示空值而不是假装通过。
- R060 `ub47be305` 的 gold 偏差继续留档：本次审核 64 单元 correct=63、
  accuracy=0.984375，未用任何规则常量去补这一条。
- `web/data/` 是运行态数据，演示前可整目录删除重来；`web/data/exports/` 里的导出
  文件不参与任何自动化断言。
