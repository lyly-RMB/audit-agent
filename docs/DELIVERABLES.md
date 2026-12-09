# 交付物清单（赛题包 12 项逐条对位）

本目录是“评委打开就能看到”的唯一入口。每份文件都由脚本从真实产物复制而来，
不是另写一份漂亮版：`deliverables/MANIFEST.json` 里逐文件记录了来源路径与
`sha256`，并断言复制前后字节一致（`scripts/m6_package.py`）。

## 一、12 项交付物

| # | 赛题要求 | 交付路径 | 复核方式 |
|---|---|---|---|
| 1 | 源码 | 仓库根（`app.py`、`core/`、`service/`、`plugins/`、`web/`、`scripts/`、`specs/`、`configs/`） | `git log` 基线提交；`scripts/m1_selfcheck.py` |
| 2 | 可操作产品 | `web/` | `.\.venv\Scripts\python.exe web\server.py --port 8765`；`scripts/m5_web_tests.py`（36 项；含材料图按单元解析、越权材料 404） |
| 3 | 依赖锁定 | `requirements.lock` | 新 venv 按 README 安装 |
| 4 | 运行说明 | `README.md` | 五命令入口 + 依赖安装 + 产品打开方式 |
| 5 | 模型配置 | `configs/config.json` | 模型名走 `O2_MODEL_NAME`、密钥只走环境变量；运行时 `model_calls=0` |
| 6 | B001 两版本 SOP | `specs/B001/sop.md` + `specs/B001/{3.0,3.1}.rulespec.json` | 与 `docs/M2_sop_traceability.md` 的三链对照表一致 |
| 7 | B001 两版本 policy | `configs/policy/{general_policy,supplement}.md` + 每份产物 `rules/<RID>/<VER>/policy.json` | `deliverables/artifacts/rules/B001/3.0/policy.json` 中 `thresholds.carrier` 分别为 100 / 80 |
| 8 | 60 条建设台账 | `deliverables/ledger/60_build_ledger.csv` | 62 行（R001–R060 + B001 两版），逐行带 `spec_digest`、产物 sha、trace、样例实证列；`scripts/m6_ledger.py` 自证唯一性与覆盖 |
| 9 | 可执行产物 | `deliverables/artifacts/` | `artifact_manifest.json` 62 条目 + `active_pointer.json` + `dependency_graph.json`；`app.py infer --artifacts` 可直接加载 |
| 10 | 轨迹 | `deliverables/traces/public_dev_traces.jsonl` | 64 行，每行含 `trace_id / spec_digest / materials(image_sha256) / decision`；运行 `infer` 会额外写 `<out>.trace.jsonl` |
| 11 | 标注输出 | `deliverables/annotations/public_sample_annotations.jsonl` | 公开 3 目标 3/3，官方 `validate_annotations.py` 给 `score7=7.0`；报告见 `official_validator_report.json` |
| 12 | 资源报告 | `deliverables/resource/{resource_report,build_resources,infer_resources}.json` | build 62 条 1.6 s、infer 64 单元 32 s、`model_calls=0`、`price_version=price-2026.11` |
| — | 安全反馈迭代留档 | `deliverables/iteration/` | `report.md`（8 条建议的裁决与原文依据）、`gate_report.json`（反馈集 0.9→1.0、保护集不降、`promotion_eligible=true`）、`baseline/` 与 `candidate/` 各自保存 |
| — | 干净环境复现 | `deliverables/eval/clean_env.json` | 新 venv + `requirements.lock` 装 16 个依赖，五命令全过，产物逐条同 sha256 |
| — | 评估插件 | `plugins/`（conclusion、evidence、suite） | `scripts/m5_conclusion_tests.py`(44)、`m5_evidence_tests.py`(20)、`m5_framework_tests.py`(15) |
| — | 规则质量证据 | `deliverables/quality/` | 62 条 spec 五关体检、57 种实测证据字段、62 条规则冒烟、82 个标注目标全对、40 分块分数账、50 条无样例规则逐条对原文核 spec（底稿 + 结论，修掉 R001 偏移，并补上包装字段 absent 判定让 R009/R017/R018/R056 的缺失情形按原文 reject）；见 `docs/M6_quality.md`、`docs/M6_rule_review.md` |

## 二、交付目录结构

```
deliverables/
  MANIFEST.json                     逐文件来源与 sha256
  artifacts/                        62 条可加载产物（含 engine、pointer、依赖图、build_report）
  traces/                           公开开发集 64 单元轨迹
  annotations/                      公开标注样例输出 + 官方校验报告
  eval/                             pred_all、M3 回归、对照报告、干净环境复现记录
  iteration/                        反馈批次、裁决报告、gate、baseline 与 candidate 两套产物（各 62 条）
  resource/                         资源报告三件
  ledger/                           60 条建设台账 + 汇总
  quality/                          规则体检、字段清单、冒烟、分数账、质量说明、逐条复核底稿
```

## 三、重新生成（任一步都可单独复跑）

```powershell
cd C:\Users\Administrator\Desktop\o2-audit-agent
.\.venv\Scripts\python.exe scripts\m6_ledger.py          # 60 条台账
.\.venv\Scripts\python.exe scripts\m6_iteration.py       # 反馈迭代 + gate 留档
.\.venv\Scripts\python.exe scripts\m6_annotate_tests.py  # 标注 3/3 + 官方校验器
.\.venv\Scripts\python.exe scripts\m6_rebuild_sample.py  # 10 条抽样重建
.\.venv\Scripts\python.exe scripts\m6_clean_env.py       # 新 venv 复现五命令
.\.venv\Scripts\python.exe scripts\m6_rule_audit.py      # 62 条 spec 五关体检
.\.venv\Scripts\python.exe scripts\m6_field_inventory.py # 实测证据字段（缓存关闭）
.\.venv\Scripts\python.exe scripts\m6_rule_smoke.py      # 62 条规则陌生材料冒烟
.\.venv\Scripts\python.exe scripts\m6_quality_audit.py   # 40 分块下限/上限
.\.venv\Scripts\python.exe scripts\m6_annotation_scale.py # 82 个标注目标（官方 gold 反推）
.\.venv\Scripts\python.exe scripts\m6_package.py         # 交付目录（只复制 + sha256 断言）
```

`scripts/m6_ledger.py` / `m6_iteration.py` 依赖 `.m4_check/v1` 与 `.m3_check/all_rules.jsonl`；
需要从零重建产物时，先按 `docs/M6_gaps.md` 里的顺序跑 `app.py build` 与 `app.py infer`。

## 四、写作/录制项进度

- ✅ 方案报告 PDF（≤10 页，前 2 页作品说明单）：`方案报告_O2_AI商品审核官.pdf`（9 页，`scripts/make_report_pdf.py` 生成，独立 `.pdf_venv`，不污染项目锁定环境）。前 2 页已按官网《作品说明单模板》9 节结构对齐（01 队伍赛题…09 来源声明），队伍信息标【队伍核填】。
- ✅ AI 协作记录（官网模板）：`AI协作记录_O2.md` / `.docx`（按官网下载模板 6 节填写，`scripts/md_to_docx.py` 转换；队伍自有信息标【队伍核填】）
- ✅ 演示视频（≤5 分钟，选交）：`演示视频_O2_AI商品审核官.mp4`（2:20，1920×1080/30fps）。纯真实录屏：CLI build/infer/iterate+Agent 裁决（gdigrab）+ Web 五视图/证据定位/版本比较/双插件（Edge 无头 CDP screencast，无浏览器外壳与个人信息）+ 中文字幕 + 真实报告数据卡 + 落版。`demo/assemble.py` 可复拼；AI 概念包装段未生成（生成确认未获答复），如需 3:00 包装版另行确认。

这三项属于写作/录制，不影响代码与评分项的机器可验证部分。
