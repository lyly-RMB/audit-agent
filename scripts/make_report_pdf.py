# -*- coding: utf-8 -*-
"""Generate the O2 submission report PDF (<=10 pages, first 2 = 作品说明单).

Runs in the isolated .pdf_venv (reportlab + pymupdf); the project .venv and its
requirements.lock are untouched. All figures are taken from the verified docs
(M6_quality.md / M6_rule_review.md / M4_engineering.md / DELIVERABLES.md).
"""
import os
import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame, Paragraph,
                                Spacer, Table, TableStyle, PageBreak, KeepTogether)

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.environ.get("O2_PDF_OUT") or (ROOT / "方案报告_O2_AI商品审核官.pdf"))

pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
FONT = "STSong-Light"
NAVY = colors.HexColor("#1a3c6e")
BLUE = colors.HexColor("#2c5aa0")
LIGHT = colors.HexColor("#eef2f8")
GREY = colors.HexColor("#5a5a5a")
LINE = colors.HexColor("#c9d4e4")

TITLE = ParagraphStyle("title", fontName=FONT, fontSize=19, leading=25, textColor=NAVY, spaceAfter=4)
SUB = ParagraphStyle("sub", fontName=FONT, fontSize=10.5, leading=15, textColor=GREY, spaceAfter=10)
H1 = ParagraphStyle("h1", fontName=FONT, fontSize=13.5, leading=18, textColor=NAVY, spaceBefore=10, spaceAfter=6)
H2 = ParagraphStyle("h2", fontName=FONT, fontSize=11, leading=15, textColor=BLUE, spaceBefore=7, spaceAfter=3)
BODY = ParagraphStyle("body", fontName=FONT, fontSize=9.8, leading=15, spaceAfter=5, alignment=TA_LEFT)
SMALL = ParagraphStyle("small", fontName=FONT, fontSize=8.6, leading=12.5, textColor=GREY, spaceAfter=4)
CELL = ParagraphStyle("cell", fontName=FONT, fontSize=8.8, leading=12.2)
CELLH = ParagraphStyle("cellh", fontName=FONT, fontSize=8.8, leading=12.2, textColor=colors.white)
BULLET = ParagraphStyle("bullet", fontName=FONT, fontSize=9.8, leading=15, leftIndent=12, spaceAfter=3,
                        bulletIndent=2, bulletFontName=FONT)


def P(text, style=BODY):
    return Paragraph(text, style)


def bullets(items):
    return [Paragraph(t, BULLET, bulletText="•") for t in items]


def table(headers, rows, widths, header=True):
    data = []
    if header:
        data.append([Paragraph(h, CELLH) for h in headers])
    for row in rows:
        data.append([Paragraph(str(c), CELL) for c in row])
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ("FONTNAME", (0, 0), (-1, -1), FONT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
        ("ROWBACKGROUNDS", (0, 1 if header else 0), (-1, -1), [colors.white, LIGHT]),
    ]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), NAVY),
                  ("LINEBELOW", (0, 0), (-1, 0), 0.6, NAVY)]
    t.setStyle(TableStyle(style))
    return t


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont(FONT, 8)
    canvas.setFillColor(GREY)
    canvas.drawString(2 * cm, 1.15 * cm, "O2 AI 商品审核官 · 方案报告")
    canvas.drawRightString(A4[0] - 2 * cm, 1.15 * cm, "第 %d 页" % canvas.getPageNumber())
    canvas.setStrokeColor(LINE)
    canvas.setLineWidth(0.4)
    canvas.line(2 * cm, 1.45 * cm, A4[0] - 2 * cm, 1.45 * cm)
    canvas.restoreState()


def build():
    doc = BaseDocTemplate(str(OUT), pagesize=A4,
                          leftMargin=2 * cm, rightMargin=2 * cm,
                          topMargin=1.8 * cm, bottomMargin=1.8 * cm,
                          title="O2 AI 商品审核官 方案报告", author="参赛团队")
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="main")
    doc.addPageTemplates([PageTemplate(id="all", frames=[frame], onPage=footer)])
    W = doc.width
    s = []

    # ===== 作品说明单：严格按官网模板 9 节（第 1–2 页）=====
    CC = ParagraphStyle("cc", fontName=FONT, fontSize=8.2, leading=11)
    CCH = ParagraphStyle("cch", fontName=FONT, fontSize=8.2, leading=11, textColor=colors.white)
    CB = ParagraphStyle("cb", fontName=FONT, fontSize=9.2, leading=13.5, spaceAfter=4)
    CH2 = ParagraphStyle("ch2", fontName=FONT, fontSize=10.5, leading=14, textColor=NAVY, spaceBefore=6, spaceAfter=3)

    def ctable(headers, rows, widths):
        data = [[Paragraph(h, CCH) for h in headers]] + [[Paragraph(str(c), CC) for c in r] for r in rows]
        t = Table(data, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, -1), FONT), ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
            ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
            ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("LINEBELOW", (0, 0), (-1, 0), 0.6, NAVY),
        ]))
        return t

    # ---------- PAGE 1：01–04 ----------
    s.append(P("SHEIN AI 创新挑战赛 · 作品说明单", TITLE))
    s.append(P("O2 AI 商品审核官 · 全球智能运营赛道　|　方案报告第 1–2 页（第 3 页起为正文）", SUB))

    s.append(P("01 队伍与赛题", CH2))
    s.append(ctable(["项目", "填写"], [
        ["队伍名称", "艾枫欧队"],
        ["所选赛题", "O2 AI 商品审核官（B001 两版本 + 进阶 R001–R060，共 62 条规则产物）"],
        ["成员人数", "2 人（含队长 1 人）"],
    ], [3.0 * cm, W - 3.0 * cm]))
    s.append(P("<b>成员分工</b>：刘宇（建模与调参 / 工程实现）；王诗韵（数据分析 / 报告与演示）", CB))

    s.append(P("02 一句话概述", CH2))
    s.append(P("针对 SHEIN 自营商品合规审核，以规则编译+离线感知+三值判定，做到 62 条规则可执行、公开集 63/64 正确且可复现。", CB))

    s.append(P("03 我们理解的业务问题", CH2))
    s.append(P("商品上架前需核对包装标签、附签与证明文件是否符合合规规则（尺寸、材质、警示语、型号一致性等），"
               "现靠人工逐条比对，慢且易漏。关键约束：判据须来自规则原文、结论可回查证据、缺失与不可读不能混淆、版本隔离与安全更新。"
               "我们抓住“原文唯一判据 + 证据可回查 + 全离线可复现”，放弃在线大模型直接判定（不可复现、易幻觉、隐藏集调参风险）。", CB))

    s.append(P("04 方法与技术路线", CH2))
    s.append(P("让规则原文成为唯一判据来源：每条 spec 逐句引用原文 sha256，数字+单位须正文出现，证据字段须真有抽取器产出。"
               "AI（GPT-5.6）用于规则编译、缺陷诊断与回归；作品推理本身 model_calls=0。较基线 B001 单条，扩展到 62 条十族规则，"
               "并加诊断驱动修复 Agent 与晋升门槛。流程：", CB))
    s.append(P("输入单元 → 适用性门 → RapidOCR 离线感知 → 12 类抽取器产证据 → 35 种检查零件核验 → 三值判定器（冲突优先）→ 结论+证据+trace", SMALL))
    s.append(PageBreak())

    # ---------- PAGE 2：05–09 ----------
    s.append(P("作品说明单（续）", SUB))
    s.append(P("05 关键结果", CH2))
    s.append(ctable(["指标", "基线或对照", "本方案", "怎么得到（数据范围 / 命令 / 表格位置）"], [
        ["公开集判定准确率", "B001 起点单条", "63/64 = 0.9844", "公开开发集 64 单元；baseline/diff_at_family_review.json"],
        ["规则覆盖", "B001 仅 1 条", "62/62 active", "coverage_matrix.csv；冒烟 0 异常"],
        ["零件 / 产品 / Web 测试", "无", "128/128 · 16/16 · 36/36", "scripts/m3_part · m6_product · m5_web"],
        ["Agent 自主修复", "仅阈值调节", "op/适用门自主 accept 24/24", "scripts/m6_agent_upgrade.py"],
        ["干净环境复现", "无", "8/8，digest e2d6d8e3d546", "clean_run_report.json；打包 1053 文件 sha256 一致"],
        ["模型调用", "—", "0 次", "metrics.jsonl（model_calls 恒 0）"],
    ], [2.7 * cm, 2.5 * cm, 3.0 * cm, W - 8.2 * cm]))

    s.append(P("06 如何复现", CH2))
    s.append(ctable(["项目", "填写"], [
        ["运行环境", "Windows / Linux，Python 3.13（.venv 锁定），离线零联网；依赖按 requirements.lock 安装"],
        ["运行命令", "仓库根：.\\.venv\\Scripts\\python.exe app.py {build|infer|annotate|iterate|evaluate}；产品 web\\server.py --port 8765；回归 scripts\\m3_regression.py --rebuild（无随机种子，确定性）"],
        ["成果位置", "源码仓库根；deliverables/（MANIFEST.json 逐文件 sha256）；iteration/（gate_report）。仓库链接 https://github.com/lyly-RMB/audit-agent"],
        ["需要说明的限制", "隐藏规则无公开样例、未验证；感知依赖本地 RapidOCR；无联网步骤"],
    ], [3.0 * cm, W - 3.0 * cm]))

    s.append(P("07 给评委的一页看点", CH2))
    s += bullets([
        "<font color='#1a3c6e'>核心结论</font>：62 条规则全离线可执行、公开集 63/64 正确、产物逐字节可复现。",
        "<font color='#1a3c6e'>最有说服力证据</font>：干净环境 8/8 复现 digest 一致 + 诊断驱动 Agent 24/24 自主修复（op 方向 / 适用门）。",
        "<font color='#1a3c6e'>最值得追问</font>：唯一偏差 R060（题目语义缺口）与 50 条无公开样例规则的隐藏集表现。",
    ])

    s.append(P("08 局限与风险", CH2))
    s.append(P("50 条进阶规则无公开样例，隐藏集表现未验证（如实留档，不造 gold）；唯一公开偏差 R060 源于题目语义缺口；"
               "极端模糊/遮挡图像判 ambiguous；落地前需补真实隐藏集回归与多语言 OCR 鲁棒性。", CB))

    s.append(P("09 AI 工具与来源声明", CH2))
    s.append(ctable(["AI 工具 / 开源代码 / 外部数据", "用在哪里", "来源或许可证"], [
        ["GPT-5.6 AI 编程助手", "规则编译 / 诊断 / 回归 / 文档（协作，非作品推理）", "队伍自备订阅"],
        ["RapidOCR（rapidocr_onnxruntime）", "作品离线文字感知", "开源 Apache-2.0"],
        ["Python 标准库（http.server / sqlite3）", "产品与五命令实现", "PSF License"],
    ], [4.6 * cm, 5.2 * cm, W - 9.8 * cm]))
    s.append(P("详细分工、纠错与成本见《AI 协作记录》。", SMALL))
    s.append(PageBreak())

    # ===================== PAGE 3 — §1 任务理解 + §2 架构 =====================
    s.append(P("方案报告正文", TITLE))
    s.append(P("1 任务理解与总体思路", H1))
    s.append(P("赛题要求把自然语言规则转为结构化要求、审核与标注 SOP、policy 与可执行能力，并完成评估、反馈迭代与版本管理。"
               "难点不在单条原子检查，而在复杂材料关联、条件组合、边界处理、版本隔离与安全更新上的稳定正确。"
               "我们的总体思路是：<font color='#1a3c6e'>让规则原文成为唯一判据来源</font>——每条 spec 逐句引用原文，"
               "每个数字+单位必须在正文出现，每个证据字段必须真有抽取器产出；判定只消费 spec 与证据库，不嵌入任何结论。"))
    s.append(P("三条设计原则贯穿全系统：", BODY))
    s += bullets([
        "确定性优先：全离线、model_calls=0，同一输入产物逐字节一致，可在干净环境复现。",
        "证据可回查：结论必须引用真实材料与源页码，bbox 为有序归一化坐标，fact 不空白。",
        "安全更新：baseline 只读，候选过晋升门槛（反馈集升、保护集不降、无新增执行错误）才激活。",
    ])
    s.append(P("2 系统架构", H1))
    s.append(P("五命令共用同一 service 层，Web 产品调用同一实现，保证“只有一份实现”。推理流水线为：", BODY))
    s.append(P("输入单元 → 适用性判定 → 感知（RapidOCR + 几何）→ 12 类抽取器产出证据 → "
               "35 种检查零件逐项核验 → 三值判定器（含冲突优先）→ 结论 + 证据 + trace。", BODY))
    s.append(table(["命令", "职责", "关键产物"], [
        ["build", "规则编译 + 依赖图 + 增量重建", "artifact_manifest / active_pointer / dependency_graph"],
        ["infer", "对审核单元推理", "predictions.jsonl + <out>.trace.jsonl"],
        ["annotate", "标注投影（字段寻址 + 框选）", "annotations.jsonl（官方校验器 score7）"],
        ["iterate", "诊断驱动规则修复", "candidate 目录 + iteration_report + gate"],
        ["evaluate", "双插件评估", "conclusion / evidence 报告（进程隔离）"],
    ], [2.2 * cm, 5.0 * cm, W - 7.2 * cm]))
    s.append(Spacer(1, 4))
    s.append(P("依赖图把每条规则节点与其 spec/能力哈希绑定，build --previous 只重建受影响闭包；"
               "改感知或抽取器必须 bump PERCEPTION_VERSION（缓存键），避免旧证据冒充新实现。", SMALL))
    s.append(PageBreak())

    # ===================== PAGE 4 — §3 规则结构化与三值判定 =====================
    s.append(P("3 规则结构化与三值判定", H1))
    s.append(P("3.1 RuleSpec DSL", H2))
    s.append(P("每条规则版本编译为 JSON RuleSpec：source（原文 sha256 + 逐句 quote）、applicability（适用性门）、"
               "evidence_needs、priority_groups（冲突优先）、checks（检查零件参数）、capabilities。"
               "DSL 只存参数、不存结论；lint 静态校验引用完整性、结构完整性、数值落地、证据字段可达与编译一致性。"))
    s.append(P("3.2 三值判定与默认顺序", H2))
    s.append(P("结论只有 pass / reject / ambiguous。默认顺序：适用性 → 原文特别冲突或例外 → 已证实的不满足 → "
               "影响结论的未知 → 全部满足。明确不适用用 pass/not_applicable；适用条件未知用 ambiguous/unknown；"
               "工具失败/超时/崩溃用 execution_status=error、label=null，绝不以 ambiguous 掩盖故障。"))
    s.append(P("3.3 “缺失”与“不可读”严格分离", H2))
    s.append(P("这是隐藏集最易踩的坑。包装字段链只在页面“整体被读到”（识别到标签边界，或非装饰行 ≥ 3）时才产出 absent；"
               "字段名印了但值为空 → unreadable。一页清晰缺失、另一页不可读 → ambiguous，而非直接 reject。"
               "据此 R009/R017/R018/R056 的确认缺失情形按原文 reject，不可读情形按原文 ambiguous。"))
    s.append(P("3.4 适用性门与冲突优先", H2))
    s.append(P("适用条件只按申报字段判断，缺失不默认 false/0，不从外观推断（总则）。例如 R018 仅适用 language_mode=双语，"
               "R056 非法数量（0/负数/非整数）经 gt_positive_int 判 ambiguous。B001 指定的有效材料冲突优先于一般违规；"
               "R059 同级冲突、R060 未定义“较小”属题目本身缺口，不借其他规则阈值补齐，但不依赖缺口的分支仍执行。"))
    s.append(P("3.5 反作弊约束内建", H2))
    s.append(P("审核 ID/样本 ID/材料 ID/文件名均为随机标识，只用于定位材料；程序原样回传当前输入 ID，"
               "不从 ID、文件顺序或装饰编号（归档号/运输记录/批次备注）推断结论。物理尺寸只读申报，不从图片大小猜测；"
               "位置只依据指定视图。", BODY))
    s.append(PageBreak())

    # ===================== PAGE 5 — §4 规则覆盖与质量 =====================
    s.append(P("4 规则覆盖与质量", H1))
    s.append(P("4.1 覆盖：62 条产物，十族全做", H2))
    s.append(table(["规则族", "规则", "规则族", "规则"], [
        ["实拍证据完整性", "R001–R006", "参数与数值边界", "R037–R042"],
        ["商品身份与型号", "R007–R012", "证明与时效", "R043–R048"],
        ["字段完整性与格式", "R013–R018", "跨材料一致性", "R049–R054"],
        ["标签位置与载体", "R019–R024", "适用边界与冲突优先", "R055–R060"],
        ["图形与视觉关系", "R025–R030", "警示与说明内容", "R031–R036"],
    ], [3.6 * cm, 2.6 * cm, 3.6 * cm, W - 9.8 * cm]))
    s.append(Spacer(1, 4))
    s.append(P("4.2 五道规则级体检（62/62 全 PASS）", H2))
    s.append(P("A 引用完整性（原文 sha 与逐句 quote）· B 结构完整性（检查类型注册、能力覆盖、reject/ambiguous 落点）· "
               "C 数值落地（每个数字+单位有同单位等值参数）· D 证据字段可达（每个 ev.x.y 真有抽取器产出）· "
               "E 编译一致性（磁盘 spec digest == 产物 == manifest）。D 关揪出并修复 3 条死规则（R047/R051/R058）。", BODY))
    s.append(P("4.3 公开集结果与逐族复核", H2))
    s.append(P("公开 64 单元正确 63（accuracy 0.9844，机审率 0.7969）；gold pass24/reject28/ambiguous12。"
               "唯一留档偏差 R060 ub47be305（gold reject / 现 ambiguous），按口径留档、不借常量补齐。"
               "对 50 条无公开样例规则按原文逐族复核，本轮修正 5 处真实偏移（公开集逐字段 0 变化）：", BODY))
    s.append(table(["规则", "偏移", "修正"], [
        ["R039", "区间用印刷单位解析申报裸数（55cm 遇 300-600mm 误拒）", "端点按目标单位换算"],
        ["R046", "模糊作废标记一律放行", "残字→unclear→ambiguous"],
        ["R056", "gt 1 把 0/负数/1.5 判错", "gt_positive_int，非法→ambiguous"],
        ["R018", "缺“双语版”适用门", "language_mode eq 双语"],
        ["R052", "多型号证书借错规格", "按申报型号配对规格行"],
    ], [1.5 * cm, 7.0 * cm, W - 8.5 * cm]))
    s.append(Spacer(1, 3))
    s.append(P("62 条规则陌生材料冒烟 62/62 出结论、0 异常；判 pass 的均检查到实物字段，非“没找到所以合规”。", SMALL))
    s.append(PageBreak())

    # ===================== PAGE 6 — §5 诊断驱动修复 Agent =====================
    s.append(P("5 诊断驱动的规则修复 Agent", H1))
    s.append(P("iterate 不是摆设：基线产物里 B001 3.0 阈值被错误编译成 90mm（原文“不小于 100 毫米”），"
               "教师给来 8 条建议（正确/错误/无需修改/无归属四类），系统逐条裁决、只改参数不改原文、跑 gate 决定能否激活。"))
    s.append(P("5.1 从“阈值调节器”到诊断驱动修复", H2))
    s.append(P("升级前 accept 路径只认 threshold_mm 一个参数位，op 方向、适用门等语义修正一律 defer 给人工。"
               "本轮把自主性扩到 spec 层语义修复，形成闭环：", BODY))
    s.append(P("<font color='#1a3c6e'>观察</font>（读预测 trace 与 spec）→ <font color='#1a3c6e'>诊断</font>"
               "（每条裁决带 spec_encodes/observed/gap/hypothesis）→ <font color='#1a3c6e'>动作</font>"
               "（接地补丁目录）→ <font color='#1a3c6e'>验证</font>（重 lint + 晋升门槛）。", BODY))
    s.append(P("5.2 接地补丁目录（reject 守卫最先跑）", H2))
    s.append(table(["补丁", "接地条件", "覆盖修正"], [
        ["threshold", "数值+单位在正文逐字出现", "B001 阈值 90→100"],
        ["op", "注册 op token + 正文程度词锚点 + 真实参数位", "R056 gt→gt_positive_int"],
        ["applicability", "申报字段 + 正文逐字取值", "R018 language_mode eq 双语"],
    ], [2.6 * cm, 7.2 * cm, W - 9.8 * cm]))
    s.append(Spacer(1, 4))
    s.append(P("每种补丁过 lint(strict_parts=True)，失败回滚转 reject；接地三要素＝注册 op/申报字段 + 正文锚点 + 真实参数位，"
               "不做模糊 NLP。编造数值（如 80mm/115mm/0.05kg）照旧 reject 并引用原文整句。", BODY))
    s.append(P("5.3 安全网与实测", H2))
    s += bullets([
        "baseline 只读（digest 变了即中止）；candidate 必须不存在、不可覆盖；反馈 base_artifact_sha256 绑定基线。",
        "晋升门槛：反馈集准确率上升、保护集不降、无新增执行错误才 promotion_eligible；否则保留 baseline。",
        "实测：反馈集 0.9→1.0、保护集 0.9815 不降、promotion_eligible=true（迭代效果 3.96/4）。",
        "m6_agent_upgrade 24/24：R056 op 补丁与 R018 适用门补丁均从“升级前 defer”变为“自主 accept”；既有 m4_iterate 17/17、m6_iteration 20/20 不受影响。",
    ])
    s.append(P("边界如实留档：感知/抽取器代码级修正（R039/R046/R052）仍归工程，Agent 给诊断并标“需工程实现”，不越权改代码。", SMALL))
    s.append(PageBreak())

    # ===================== PAGE 7 — §6 标注证据 + §7 产品插件 =====================
    s.append(P("6 标注与证据", H1))
    s.append(P("标注经 annotate 提交，按官方口径联合校验 value/JSON 类型/status/label/材料/页码/区域 IoU≥0.5。"
               "公开 3 目标 score7=7.0（IoU 0.821/0.850/0.878）。为评估隐藏 42 目标的能力，从公开 gold 的 "
               "visible_facts（原文+可读性+官方 bbox，非自造）反推 82 个目标，修掉“证明页材料编号”硬编码字段名问题"
               "（FIELD_FALLBACKS 同概念回退：label.material_no→cert.material_no），82/82 全对。"))
    s.append(P("每条 completed 结论至少一条有效材料引用；证据框为有序归一化坐标。Web 产品把证据框画在材料图上，"
               "材料路径只从该审核输入记录解析并过 resolve_material 校验，越权材料返回 404。", BODY))
    s.append(P("7 产品化与插件", H1))
    s.append(P("7.1 Web 审核产品（零新依赖）", H2))
    s.append(P("stdlib http.server + sqlite3 + 纯静态前端，完成评分细则 16 项操作任务（P-TASK-01–16）与双评审体验。"
               "五视图覆盖审核单元、证据回查、版本比较、迭代门槛、插件评估；m5_web_tests 36/36。"
               "版本激活前过 iterate 门槛：未过门槛返回 409 promotion_gate_failed、指针不动、留 version_activate_blocked 事件，"
               "force 显式放行标 forced。"))
    s.append(P("7.2 双评估插件（进程隔离）", H2))
    s.append(table(["插件", "职责", "测试"], [
        ["conclusion", "结论质量评估 + 版本比较", "m5_conclusion_tests 44"],
        ["evidence", "证据依据评估（语义支持）", "m5_evidence_tests 20"],
        ["suite/framework", "异常隔离 + 只读输入 + 结构隔离", "m5_framework_tests 15"],
    ], [3.0 * cm, 7.0 * cm, W - 10.0 * cm]))
    s.append(Spacer(1, 4))
    s.append(P("插件独立进程运行、超时隔离、只读输入，主流程 hash 不变；支持版本比较与故障隔离，满足插件化 10 分的功能与结构要求。", SMALL))
    s.append(PageBreak())

    # ===================== PAGE 8 — §8 工程可复现 + §9 局限上限 =====================
    s.append(P("8 工程与可复现", H1))
    s += bullets([
        "依赖锁定：requirements.lock，新 venv 按 README 安装 16 个依赖即可复现。",
        "干净环境复现：新 venv 五命令全过，产物逐条同 sha256，8/8，digest e2d6d8e3d546。",
        "打包：deliverables/ 1053 文件，MANIFEST.json 逐文件来源 + sha256，复制前后字节一致断言。",
        "资源：build 62 条 1.6s、infer 64 单元 32s、model_calls=0、price_version=price-2026.11；未知单价 null 不估算。",
        "基线追溯：source_manifest.csv（181 文件）+ 逐轮 diff 快照（无 git 环境下以 sha256 基线替代）。",
    ])
    s.append(P("回归测试矩阵（全绿）", H2))
    s.append(table(["入口", "结果", "入口", "结果"], [
        ["m1_selfcheck", "19/19", "m6_iteration", "20/20"],
        ["m3_part_tests", "128/128", "m6_agent_upgrade", "24/24"],
        ["m4_incremental", "16/16", "m6_product_tests", "16/16"],
        ["m4_iterate", "17/17", "m5_web_tests", "36/36"],
        ["m6_rule_smoke", "62/62", "m6_annotation_scale", "82/82"],
    ], [3.4 * cm, 2.4 * cm, 3.6 * cm, W - 9.4 * cm]))
    s.append(P("9 局限与上限（如实留档）", H1))
    s.append(table(["项", "状态"], [
        ["50 条无公开样例规则", "只能证“引用对/结构全/字段真/能跑通”，不能证“判得对”；靠逐族对原文复核兜底"],
        ["隐藏 42 标注目标", "版式未知，82 反推目标全对证明链路通，不声称 42/42"],
        ["R060 ub47be305", "题目语义缺口，gold reject / 现 ambiguous，确定性失分约 0.33"],
        ["保护集 0.9815", "迭代效果 3.96/4，差的 0.04 来自保护集 1 个单元"],
    ], [3.6 * cm, W - 3.6 * cm]))
    s.append(Spacer(1, 4))
    s.append(P("分数账：40 分质量块按“公开集能证多少”下限 23.2、证据上限 39.87；理论天花板≈99.6（50 条全对+42 标注全对+保护集补满+过程/UX 满分），"
               "最可能区间 93–97。这不是承诺，是“如果实现真的对”的上界。", SMALL))
    s.append(PageBreak())

    # ===================== PAGE 9 — §10 交付复核入口 =====================
    s.append(P("10 交付与复核入口", H1))
    s.append(P("统一入口 deliverables/（评委打开就能看到），每份文件由脚本从真实产物复制并断言字节一致。赛题 12 项逐条对位：", BODY))
    s.append(table(["#", "赛题要求", "交付路径"], [
        ["1", "源码", "仓库根 app.py / core / service / plugins / web / scripts / specs / configs"],
        ["2", "可操作产品", "web/（server.py --port 8765）"],
        ["3", "依赖锁定", "requirements.lock"],
        ["4", "运行说明", "README.md（五命令 + 依赖 + 产品打开方式）"],
        ["5", "模型配置", "configs/config.json（密钥走环境变量，model_calls=0）"],
        ["6", "B001 两版 SOP", "specs/B001/sop.md + {3.0,3.1}.rulespec.json"],
        ["7", "B001 两版 policy", "configs/policy/* + 产物 rules/B001/*/policy.json（100/80）"],
        ["8", "60 条建设台账", "deliverables/ledger/60_build_ledger.csv（62 行）"],
        ["9", "可执行产物", "deliverables/artifacts/（62 条目 + pointer + 依赖图）"],
        ["10", "轨迹", "deliverables/traces/public_dev_traces.jsonl（64 行）"],
        ["11", "标注输出", "deliverables/annotations/（3/3，score7=7.0）"],
        ["12", "资源报告", "deliverables/resource/（三件，model_calls=0）"],
    ], [0.9 * cm, 3.4 * cm, W - 4.3 * cm]))
    s.append(Spacer(1, 6))
    s.append(P("复核方式：任一步可单独复跑（m6_ledger / m6_iteration / m6_clean_env / m6_rule_audit / m6_package 等，见 README 与 DELIVERABLES.md）。"
               "建设产物实际约束推理，非展示文档；组织方受控运行五命令即可验证。", BODY))
    s.append(P("结语", H2))
    s.append(P("本作品以“规则原文为唯一判据、全离线可复现、证据可回查、安全迭代”为核心，把 62 条规则做成可加载、可回查、可执行的能力，"
               "并以诊断驱动 Agent 把规则语义修复从人工兜底推向自主闭环。质量与上限已逐条核清并如实留档，"
               "机器可验证部分全部绿；方案报告、AI 协作记录与演示视频按提交清单补齐。"))

    doc.build(s)
    import pymupdf
    with pymupdf.open(str(OUT)) as d:
        n = d.page_count
    print("PDF written:", OUT, "pages:", n)
    return n


if __name__ == "__main__":
    n = build()
    sys.exit(0 if n <= 10 else 1)