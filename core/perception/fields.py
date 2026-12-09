"""Turn OCR lines into labelled field facts.

A line such as `型号：EDU-753` becomes ("label_model", "EDU-753"). Decoration text
(档案号 / 运输记录 / 批次备注 / 页眉页脚) is never a field: rule 04 §1.5 says those
numbers are random noise and must not drive a verdict.
"""

import re
import unicodedata
from dataclasses import dataclass

FIELD_LABELS = (
    ("覆盖型号", "cert_covered_model"),
    ("材料编号", "material_no"),
    ("有效起始日", "cert_valid_from"),
    ("有效截止日", "cert_valid_to"),
    ("主型号", "main_model"),
    ("兼容型号", "compat_models"),
    ("型号", "model"),
    ("生产日期", "production_date"),
    ("产品名称", "product_name"),
    ("Product Name", "product_name_en"),
    ("可调高度", "adjustable_height"),
    ("批次号", "batch_no"),
    ("批号", "batch_no"),
    ("序列号", "serial"),
    ("件数", "quantity"),
    ("整件数量", "quantity"),
    ("支持地址", "claim_url"),
    ("网址", "claim_url"),
    ("容量", "capacity"),
    ("标称重量", "nominal_weight"),
    ("净重", "net_weight"),
    ("总重", "gross_weight"),
    ("内含物", "contents"),
    ("启用日", "valid_from"),
    ("截止日", "valid_to"),
    ("版本", "version"),
    ("填充物a", "filler_a"),
    ("填充物b", "filler_b"),
    ("填充物c", "filler_c"),
    ("组件型号", "component_models"),
    ("套装型号", "component_models"),
    ("规格", "specification"),
    ("联系方", "cert_party"),
)

DECORATION = re.compile(
    r"^(档案|运输记录|批次备注|练习资料|包装资料|证明文件|附签|外包装$|第\s*\d+\s*页|页码)")
VOID_MARK = re.compile(r"作废")
# R046: a mark that might be 作废 but cannot be confirmed. Only positive evidence
# counts: the whole word read with low OCR confidence, or a short stamp-like line
# that kept just one of the two characters (possibly with placeholder glyphs).
# A clean page with no such line is NOT treated as unclear.
VOID_UNCLEAR = re.compile(r"^[作废?？■□*·.。\s]{1,3}$")
VOID_CLEAR_SCORE = 0.6
SPLIT_RE = re.compile(r"^(?P<label>[^:：]{1,12})\s*[:：]\s*(?P<value>.*)$")


@dataclass
class ParsedLine:
    kind: str                 # label_model / material_no / cert_* / ...
    label_text: str           # canonical label as printed
    value: str
    raw: str
    bbox_px: list
    score: float
    is_decoration: bool = False

    @property
    def canonical(self) -> str:
        """Fact text used in annotation gold: `型号：EDU-753` with a full-width colon."""
        return f"{self.label_text}：{self.value}".strip()

    @property
    def empty_value(self) -> bool:
        return not self.value.strip()


def _clean(text: str) -> str:
    return unicodedata.normalize("NFKC", str(text)).replace("\u3000", " ").strip()


def parse_line(text: str, bbox_px: list, score: float) -> ParsedLine:
    raw = _clean(text)
    if DECORATION.match(raw) or raw == "":
        return ParsedLine("decoration", "", "", raw, bbox_px, score, is_decoration=True)
    if VOID_MARK.search(raw) and ":" not in raw and "：" not in raw:
        if score >= VOID_CLEAR_SCORE:
            return ParsedLine("void_mark", "作废", "", raw, bbox_px, score)
        return ParsedLine("void_unclear", "作废?", "", raw, bbox_px, score)
    if VOID_UNCLEAR.match(raw) and ("作" in raw or "废" in raw) \
            and ":" not in raw and "：" not in raw:
        return ParsedLine("void_unclear", "作废?", "", raw, bbox_px, score)

    match = SPLIT_RE.match(raw)
    if match:
        label = match.group("label").strip()
        value = match.group("value").strip()
        for printed, kind in FIELD_LABELS:
            if label.lower() == printed.lower():
                return ParsedLine(kind, printed, value, raw, bbox_px, score)
        # a colon-bearing line that is not a known field is still not a field
        return ParsedLine("unknown_field", label, value, raw, bbox_px, score, is_decoration=True)
    return ParsedLine("text", "", raw, raw, bbox_px, score)


def parse_lines(lines) -> list:
    return [parse_line(line.text, line.bbox_px, line.score) for line in lines]


def is_void_near(parsed: list, label_bbox: list):
    """True / False / None for a 作废 mark inside/near the label it cancels.

    None means a stamp-like line is present but cannot be confirmed as 作废
    (R046: 模糊到无法确认是否为作废标记时判为 ambiguous).
    """
    unclear = False
    for item in parsed:
        if item.kind not in ("void_mark", "void_unclear"):
            continue
        x = (item.bbox_px[0] + item.bbox_px[2]) / 2
        y = (item.bbox_px[1] + item.bbox_px[3]) / 2
        if label_bbox and label_bbox[0] - 20 <= x <= label_bbox[2] + 20 \
                and label_bbox[1] - 20 <= y <= label_bbox[3] + 20:
            if item.kind == "void_mark":
                return True
            unclear = True
    return None if unclear else False
