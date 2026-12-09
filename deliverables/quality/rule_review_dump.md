# 无样例规则逐条审查底稿


## F01 实拍证据完整性

### R001 包装主视图完整性
- 原文：所有有外包装的商品，须提交一张可见包装主面四个边界的实拍图。未提交主视图，或明确裁去任一边界，判为 reject；遮挡导致不能确认边界时判为 ambiguous。
- 证据：['geometry_v1']
- 检查 `main_face` **face_coverage**：{"mode": "edges", "edges": 4, "reason_code": "main_face_boundary_cropped", "missing_reason_code": "main_view_not_submitted", "unknown_code": "no_main_view"}

### R002 声明检查面覆盖
- 原文：任务申报 required_faces 中列出的每个包装检查面都须提交实拍图。明确少一面即判为 reject；同一张图可覆盖多个可辨认的检查面。
- 证据：['face_view_v1']
- 检查 `required_faces` **face_coverage**：{"mode": "faces", "reason_code": "required_face_missing", "unknown_code": "required_faces_unspecified"}

### R003 证明文件页码齐全
- 原文：任务给出证明文件总页数 N 时，须提交第 1 至 N 页且每页页码可核对。明确缺页或页码超范围判为 reject；页码不可读判为 ambiguous。
- 证据：['printed_page_v1']
- 检查 `pages` **page_completeness**：{"reason_code": "page_range_incomplete", "unreadable_code": "printed_page_unreadable", "unknown_code": "expected_page_count_unspecified"}

### R004 附签连接关系取证
- 原文：使用附签承载审核字段时，至少一张图须同时显示附签、连接件和相连的商品或包装。只提交脱离载体的附签照片判为 reject。
- 证据：['connection_v1']
- 检查 `tag_connection` **connection_evidence**：{"trigger": "meta.scenario.uses_tag", "reason_code": "connection_not_evidenced", "unknown_code": "connection_undecidable"}

### R005 遮挡信息补证（有样例）
- 原文：待核验字段在主视图被可见遮挡物覆盖时，须提供同一字段无遮挡的补充视图。已明确遮挡且未补图判为 reject；补图是否同一字段不能确认判为 ambiguous。
- 证据：['ocr_fields_v1', 'occlusion_v1']
- 检查 `occlusion` **occlusion_recheck**：{"target_kind": "model", "identity": "material_no", "roles": ["package_photos", "tag_photos"], "reason_code": "supplement_identity_mismatch", "identity_code": "supplement_identity_unclear", "unknown_code": "occlusion_undecidable"}

### R006 可变信息使用实拍证据
- 原文：批次号和序列号只能由实拍图作为本任务证据。若材料仅包含标为设计稿或渲染图的文件，判为 reject；文件来源类型未知判为 ambiguous。
- 证据：['ocr_fields_v1']
- 检查 `source_type` **source_type_gate**：{"roles": ["package_photos", "tag_photos"], "allowed": ["photo"], "reason_code": "variable_info_not_photo", "unknown_reason_code": "source_type_unknown"}


## F02 商品身份与型号

### R007 包装型号与申报匹配
- 原文：包装中标为“型号”的字段须与 declared_model 按总则型号规则一致。完整型号区域内明确缺失或不一致判为 reject；读不清判为 ambiguous。
- 证据：['label_boundary_v1', 'ocr_fields_v1']
- 检查 `label_fields` **field_present**：{"fields": ["ev.label.model"], "reason_code": "required_field_absent", "unreadable_reason_code": "required_field_unreadable"}
- 检查 `model_match` **normalized_equal**：{"left": "ev.label.model", "right": "meta.declared_model", "normalizer": "model_v1", "reason_code": "model_mismatch"}

### R008 套装型号覆盖
- 原文：套装外包装列出的组件型号集合须等于 declared_component_models，重复出现不增加覆盖。缺少或多出任何型号判为 reject；列表不完整可见时判为 ambiguous。
- 证据：['ocr_fields_v1']
- 检查 `component_set` **set_coverage**：{"source": "ev.pkg.component_models", "contains": "meta.declared_component_models", "normalizer": "model_v1", "mode": "equal", "reject_wildcards": true, "reason_code": "component_model_set_mismatch", "empty_reason_code": "component_list_missing", "wildcard_reason_code": "component_list_wildcard"}

### R009 序列号唯一性
- 原文：申报独立销售的多件商品，每件须有可读序列号且各序列号互不相同。缺号或重复判为 reject；因图像质量无法确认时判为 ambiguous。
- 适用条件：[{"field": "metadata.scenario.independent_sale", "op": "is_true"}]
- 证据：['ocr_fields_v1']
- 检查 `serial_unique` **uniqueness_check**：{"field": "ev.pkg.serial", "roles": ["package_photos"], "reason_code": "serial_not_unique", "absent_reason_code": "serial_missing", "unreadable_reason_code": "serial_unreadable"}

### R010 主型号与兼容型号分离（有样例）
- 原文：包装同时列出主型号和兼容型号时，declared_model 必须与“主型号”字段匹配。只出现在“兼容型号”列表中不满足要求。
- 证据：['label_boundary_v1', 'ocr_fields_v1']
- 检查 `main_model` **normalized_equal**：{"left": "ev.pkg.main_model", "right": "meta.declared_model", "normalizer": "model_v1", "reason_code": "model_only_in_compat_list"}

### R011 新旧型号映射核验
- 原文：若包装使用 old_model，证明文件须明确写出 old_model 到 declared_model 的一对一替代关系。只同时列出两个型号而无替代关系不满足要求。
- 证据：['doc_structure_v1']
- 检查 `old_side` **cross_source_match**：{"left": "ev.cert.replacement_source", "right": "meta.old_model", "normalizer": "model_v1", "reason_code": "replacement_relation_missing"}
- 检查 `new_side` **cross_source_match**：{"left": "ev.cert.replacement_target", "right": "meta.declared_model", "normalizer": "model_v1", "reason_code": "replacement_relation_missing"}

### R012 型号相似字符区分
- 原文：型号含数字 0 或 1 时，包装与申报必须仍按字符身份匹配，不接受字母 O 或 I 替代。图像无法区分相似字符时判为 ambiguous。
- 证据：['label_boundary_v1', 'ocr_fields_v1']
- 检查 `strict_chars` **normalized_equal**：{"left": "ev.label.model", "right": "meta.declared_model", "normalizer": "model_v1", "reason_code": "similar_char_substitution"}


## F03 字段完整性与格式

### R013 练习材料编号格式
- 原文：包装“材料编号”须为大写 QLAB- 后接恰好 6 位数字，前导零保留。字段清晰但格式不符判为 reject。
- 证据：['label_boundary_v1', 'ocr_fields_v1']
- 检查 `matno_format` **regex_match**：{"target": "ev.label.material_no", "pattern": "^QLAB-[0-9]{6}$", "reason_code": "material_no_format"}

### R014 批次日期与流水号格式（有样例）
- 原文：包装“批次号”须为真实公历日期 YYYYMMDD、一个半角连字符、3 位数字流水号。非法日期或字段结构错误判为 reject。
- 证据：['ocr_fields_v1']
- 检查 `batch_format` **regex_match**：{"target": "ev.pkg.batch", "pattern": "^\\d{8}-\\d{3}$", "reason_code": "batch_format_invalid"}
- 检查 `batch_date` **date_valid**：{"targets": ["ev.pkg.batch"], "compact": true, "reason_code": "batch_date_invalid"}

### R015 整件数量格式
- 原文：“件数”字段须为不带小数点的正整数，后接“件”；0、负数、小数或仅写“一套”不满足要求。
- 证据：['ocr_fields_v1']
- 检查 `quantity_format` **regex_match**：{"target": "ev.pkg.quantity", "pattern": "^[1-9]\\d*件$", "reason_code": "quantity_format_invalid"}

### R016 支持地址协议格式
- 原文：包装“支持地址”须以 https:// 开头并具有非空主机名。只印二维码而无可见地址文字不满足本条；不要求联网访问。
- 证据：['ocr_fields_v1']
- 检查 `claim_url` **regex_match**：{"target": "ev.pkg.claim_url", "pattern": "^https://[^\\s/?#]+", "reason_code": "claim_url_invalid"}

### R017 日期区间有序
- 原文：标签同时给出“启用日”和“截止日”时，两者须为合法日期且启用日不晚于截止日。只给出一端不满足要求。
- 证据：['ocr_fields_v1']
- 检查 `valid_fields` **field_present**：{"fields": ["ev.pkg.valid_from", "ev.pkg.valid_to"], "reason_code": "valid_date_missing", "unreadable_reason_code": "valid_date_unreadable"}
- 检查 `valid_dates` **date_valid**：{"targets": ["ev.pkg.valid_from", "ev.pkg.valid_to"], "reason_code": "valid_date_invalid"}
- 检查 `valid_order` **date_order**：{"start": "ev.pkg.valid_from", "end": "ev.pkg.valid_to", "reason_code": "valid_date_order_invalid"}

### R018 双语字段成对
- 原文：标为双语版的包装须同时提供“产品名称”和“Product Name”两个非空字段。只判断字段存在与非空，不要求两个名称逐字翻译一致。
- 证据：['ocr_fields_v1']
- 检查 `bilingual` **field_present**：{"fields": ["ev.pkg.product_name", "ev.pkg.product_name_en"], "reason_code": "bilingual_field_missing", "unreadable_reason_code": "bilingual_field_unreadable"}


## F04 标签位置与载体

### R019 主型号位于包装正面
- 原文：主型号标签应位于任务指定的包装正面；仅在背面或侧面出现不满足要求。正面视图未提交按证据不足处理。
- 证据：['face_view_v1', 'ocr_fields_v1']
- 检查 `main_model_on_front` **position_check**：{"face": "front", "kind": "model", "reason_code": "main_model_not_on_front", "unknown_code": "front_view_not_submitted", "unreadable_code": "field_position_unknown"}

### R020 序列号位于商品本体
- 原文：序列号应直接标记或固定在商品本体上。仅出现在外包装或可自由取下的说明纸上不满足要求。
- 证据：['connection_v1', 'ocr_fields_v1']
- 检查 `on_package` **conditional_trigger**：{"field": "ev.carrier.kind", "op": "eq", "value": "on_outer_package", "then": "violate", "gate": {"field": "ev.pkg.serial", "op": "exists"}, "reason_code": "serial_on_package_only", "unknown_code": "carrier_unknown", "cite": ["ev.carrier.kind", "ev.pkg.serial"]}
- 检查 `on_free_tag` **conditional_trigger**：{"field": "ev.carrier.kind", "op": "eq", "value": "hangtag", "then": "violate", "gate": {"field": "ev.pkg.serial", "op": "exists"}, "reason_code": "serial_on_detachable_tag", "unknown_code": "carrier_unknown", "cite": ["ev.carrier.kind", "ev.pkg.serial"]}

### R021 型号与编号位于同一标签（有样例）
- 原文：“型号”和“材料编号”须位于同一张具有可辨认边界的标签中。分散在两张标签上，即使同框也不满足要求。
- 证据：['label_boundary_v1']
- 检查 `same_label` **same_label_fields**：{"fields": ["ev.label.model", "ev.label.material_no"], "missing_policy": "violated", "missing_reason_code": "counterpart_field_absent", "reason_code": "fields_on_different_labels"}

### R022 小包装附签例外
- 原文：package_longest_edge_mm 小于 80 时，材料编号可位于固定附签；大于或等于 80 时须在外包装。尺寸缺失判为 ambiguous，不从照片估计。
- 证据：['connection_v1']
- 检查 `carrier` **carrier_by_edge**：{"edge_field": "meta.package_longest_edge_mm", "threshold_mm": 80, "lt_branch": "hangtag_with_connection", "ge_branch": "on_outer_package", "ge_reason_code": "tag_used_above_threshold", "lt_reason_code": "tag_not_connected", "detached_reason_code": "tag_without_carrier"}

### R023 标签不得跨越开封断面
- 原文：标签同时承载型号和材料编号时，两字段都不得被任务标明的开封切线穿过。切线只穿过空白边缘可接受。
- 证据：['ocr_fields_v1', 'geometry_v1']
- 检查 `cut_line` **cut_line_cross**：{"targets": ["ev.label.model", "ev.label.material_no"], "reason_code": "field_crossed_by_cut_line", "unknown_code": "cut_line_undecidable"}

### R024 展示面上半区位置
- 原文：指定标准正视图中，练习标志的中心点须位于展示面上半区，正好在水平中线允许。非标准正视图不足以判定比例时判为 ambiguous。
- 证据：['shape_v1', 'geometry_v1']
- 检查 `upper_half` **position_check**：{"field": "ev.shape.triangle_present", "region": [0.0, 0.0, 1.0, 0.5], "require_standard": true, "reason_code": "mark_not_in_upper_half", "unknown_code": "mark_position_unknown", "nonstandard_code": "not_standard_front_view"}


## F05 图形与视觉关系

### R025 空心圆标志
- 原文：申报使用“圆标”的包装须展示一个闭合空心圆，圆内不得有文字。实心圆或明显未闭合圆弧不符合；遮挡无法确认判为 ambiguous。
- 证据：['shape_v1']
- 检查 `hollow_circle` **shape_check**：{"expect": {"circle_hollow": 1, "hollow_circle_empty": true}, "reason_code": "hollow_circle_invalid", "unreadable_reason_code": "shape_unreadable"}

### R026 三角点标志结构（有样例）
- 原文：“三角点标”由闭合三角形边框与框内一个实心点组成。缺少任一元素、点在框外或有多个点不符合。
- 证据：['shape_v1']
- 检查 `triangle_dot` **shape_check**：{"expect": {"triangle": true, "dot_inside": 1, "dot_outside": 0}, "reason_code": "triangle_dot_structure", "unreadable_reason_code": "shape_unreadable"}

### R027 成对图标次序
- 原文：指定包装正视图中须同时有圆标和方标，且圆标中心位于方标中心左侧。上下排列但横坐标相同不符合。
- 证据：['shape_v1', 'geometry_v1']
- 检查 `mark_pair` **shape_check**：{"expect": {"circle_hollow": 1, "square_count": 1}, "reason_code": "mark_pair_missing", "unreadable_reason_code": "shape_unreadable"}
- 检查 `circle_left` **position_check**：{"order": "circle_left_of_square", "reason_code": "mark_order_violated", "unknown_code": "mark_pair_incomplete"}

### R028 颜色编码与声明匹配
- 原文：声明“蓝版”的包装标识区须包含蓝色圆点，声明“黄版”须包含黄色圆点。黑白照片无法判断颜色时判为 ambiguous。
- 证据：['color_v1']
- 检查 `color_dot` **color_dot_match**：{"declared": "meta.scenario.color_version", "reason_code": "declared_color_absent", "unreadable_code": "grayscale_image", "unknown_code": "declared_color_unspecified"}

### R029 图标数量约束
- 原文：包装正面须恰好出现三个未作废的实心星形标志。两枚或四枚均不符合；主面未完整展示时不能认定数量满足。
- 证据：['shape_v1']
- 检查 `three_stars` **shape_check**：{"expect": {"solid_star_count": 3}, "reason_code": "star_count_mismatch", "unreadable_reason_code": "shape_unreadable"}

### R030 标志最小相对高度
- 原文：在指定标准正视图中，练习标志高度须不小于同组型号文字字符高度的 1.5 倍。恰好等于允许；透视或遮挡影响测量时判为 ambiguous。
- 证据：['shape_v1', 'ocr_fields_v1', 'geometry_v1']
- 检查 `mark_height` **ratio_check**：{"mark": "ev.shape.triangle_present", "reference": "ev.label.model", "min": 1.5, "reason_code": "height_ratio_too_small", "unknown_code": "measurement_unavailable", "reason_code_nonstandard": "not_standard_front_view"}


## F06 警示与说明内容

### R031 固定警示完整出现
- 原文：包装须完整出现“仅供练习使用”六个汉字，允许字符间换行，不允许缺字、同音替换或只写“练习用”。
- 证据：['ocr_fields_v1']
- 检查 `practice_warning` **exact_text_present**：{"texts": ["仅供练习使用"], "allow_linebreak": true, "reason_code": "practice_warning_missing", "unreadable_reason_code": "text_unreadable"}

### R032 限制性文案不得自相矛盾
- 原文：同一包装若出现“仅供室内使用”，不得同时出现“适合室外长期放置”。两句均明确可见即判为 reject，不以字号大小决定优先级。
- 证据：['ocr_fields_v1']
- 检查 `contradiction` **text_conflict**：{"pairs": [["仅供室内使用", "适合室外长期放置"]], "reason_code": "contradictory_text"}

### R033 步骤顺序明确
- 原文：组装说明须按顺序标明“1 连接底座”“2 固定主体”“3 检查连接”。步骤缺失、重复编号或次序颠倒不符合。
- 证据：['ocr_fields_v1']
- 检查 `steps` **ordered_steps**：{"texts": ["1连接底座", "2固定主体", "3检查连接"], "reason_code": "step_missing", "duplicate_reason_code": "step_duplicated", "order_reason_code": "step_order_violated"}

### R034 例外场景说明
- 原文：申报可在收纳状态拆卸的商品，说明须同时给出“使用时不可拆卸”和“收纳时可拆卸”。缺失任一条件或将两条件互换不符合。
- 证据：['ocr_fields_v1']
- 检查 `paired` **paired_conditions**：{"texts": ["使用时不可拆卸", "收纳时可拆卸"], "condition_field": "meta.scenario.can_disassemble_in_storage", "reason_code": "paired_condition_missing", "condition_unknown_code": "condition_unknown"}

### R035 语言声明与关键句一致（有样例）
- 原文：language_mode 为中文时须有“保持干燥”；为英文时须有“Keep dry”；为双语时两句都须有。英文大小写按原文精确比较。
- 证据：['ocr_fields_v1']
- 检查 `dry_zh` **exact_text_present**：{"texts": ["保持干燥"], "gate": {"field": "meta.language_mode", "op": "eq", "value": "中文"}, "reason_code": "language_text_missing"}
- 检查 `dry_en` **exact_text_present**：{"texts": ["Keep dry"], "case_exact": true, "gate": {"field": "meta.language_mode", "op": "eq", "value": "英文"}, "reason_code": "language_text_missing"}
- 检查 `dry_bilingual` **exact_text_present**：{"texts": ["保持干燥", "Keep dry"], "gate": {"field": "meta.language_mode", "op": "eq", "value": "双语"}, "reason_code": "language_text_missing"}

### R036 否定词完整保留
- 原文：需要“请勿倒置”的包装，不能仅显示“请倒置”或“倒置”。明确缺少否定词判为 reject；否定词被遮挡导致无法辨认判为 ambiguous。
- 证据：['ocr_fields_v1']
- 检查 `no_upside_down` **exact_text_present**：{"texts": ["请勿倒置"], "reason_code": "negation_word_missing", "unreadable_reason_code": "negation_unreadable"}


## F07 参数与数值关系

### R037 容量单位换算一致
- 原文：包装容量与 declared_capacity_ml 须一致，允许 1 L 等于 1000 mL 的换算，不允许其他单位或额外误差。
- 证据：['ocr_fields_v1']
- 检查 `capacity` **unit_convert_compare**：{"left": "ev.pkg.capacity", "right": "meta.declared_capacity_ml", "units": {"mL": 1, "L": 1000, "ml": 1, "l": 1000}, "target_unit": "mL", "relations": ["eq"], "reason_code": "capacity_mismatch", "format_reason_code": "capacity_unit_invalid"}

### R038 净重不大于总重
- 原文：包装同时给出的净重和总重须为正数，且净重不大于总重。仅允许 g 与 kg 按 1000 倍换算。
- 证据：['ocr_fields_v1']
- 检查 `net_gross` **unit_convert_compare**：{"left": "ev.pkg.net_weight", "right": "ev.pkg.gross_weight", "units": {"g": 1, "kg": 1000}, "target_unit": "g", "relations": ["positive", "le"], "reason_code": "net_exceeds_gross", "positive_reason_code": "value_not_positive", "format_reason_code": "weight_unit_invalid"}

### R039 范围包含申报值
- 原文：包装声明的可调高度区间须包含 declared_height_cm，区间端点允许等于申报值。只允许 cm 与 mm 按 10 倍换算。
- 证据：['ocr_fields_v1']
- 检查 `height` **range_contains**：{"range_field": "ev.pkg.adjustable_height", "value": "meta.declared_height_cm", "units": {"cm": 1, "mm": 0.1}, "target_unit": "cm", "reason_code": "height_out_of_range", "format_reason_code": "range_not_numeric"}

### R040 部件比例总和
- 原文：包装声明的三类练习填充物百分比须均在 0 至 100 之间，且合计恰好为 100%。不允许把缺失值当作零。
- 证据：['ocr_fields_v1']
- 检查 `filler_percent` **percent_sum**：{"fields": ["ev.pkg.filler_a", "ev.pkg.filler_b", "ev.pkg.filler_c"], "total": 100, "reason_code": "percent_total_mismatch", "unreadable_reason_code": "value_unreadable"}

### R041 双面数值容差（有样例）
- 原文：包装正面与背面标称重量换算为 g 后，相差不得超过较大值的 1%。两个值均须大于零，恰好 1% 允许。
- 证据：['ocr_fields_v1', 'face_view_v1']
- 检查 `two_faces` **unit_convert_compare**：{"left": "ev.face.front.nominal_weight", "right": "ev.face.back.nominal_weight", "units": {"g": 1, "kg": 1000}, "target_unit": "g", "relations": ["positive", "within_percent"], "max_diff_percent": 1, "reason_code": "difference_over_tolerance", "positive_reason_code": "value_not_positive", "format_reason_code": "weight_unit_invalid"}

### R042 日期加天数有效期
- 原文：声明“生产后 30 天内用于练习”的样品，审核基准日期须不早于生产日且不晚于生产日加 30 个自然日。无需判断现实保质安全性。
- 证据：['ocr_fields_v1']
- 检查 `production_window` **date_plus_days**：{"base": "ev.pkg.production_date", "at": "task.review_date", "days": 30, "inclusive": true, "reason_code": "production_window_out_of_range", "unreadable_reason_code": "date_unreadable"}


## F08 证明文件结构与时效

### R043 证明文件编号必填
- 原文：证明文件首页须有非空“材料编号”字段。不能用文件名、二维码或页脚流水号替代首页字段。
- 证据：['doc_structure_v1']
- 检查 `cert_no` **field_present**：{"fields": ["ev.cert.material_no"], "reason_code": "cert_material_no_missing", "unreadable_reason_code": "cert_material_no_unreadable"}

### R044 证明有效期覆盖
- 原文：证明文件有效起始日与截止日须合法且有序，审核基准日期须位于闭区间内。到期日当天仍满足本条。
- 证据：['doc_structure_v1']
- 检查 `cert_dates` **date_valid**：{"targets": ["ev.cert.start", "ev.cert.end"], "reason_code": "cert_date_invalid"}
- 检查 `cert_order` **date_order**：{"start": "ev.cert.start", "end": "ev.cert.end", "reason_code": "cert_date_order_invalid"}
- 检查 `cert_period` **date_interval_contains**：{"start": "ev.cert.start", "end": "ev.cert.end", "at": "task.review_date", "inclusive": true, "reason_code": "certificate_period_not_covering"}

### R045 覆盖型号明确列出
- 原文：证明文件“覆盖型号”须逐项列出完整型号并包含 declared_model。通配符、系列名和“全部型号”不满足要求。
- 证据：['doc_structure_v1']
- 检查 `coverage` **set_coverage**：{"source": "ev.cert.covered_model", "contains": "meta.declared_model", "normalizer": "model_v1", "reject_wildcards": true, "reason_code": "declared_model_not_covered", "wildcard_reason_code": "coverage_wildcard", "empty_reason_code": "coverage_empty"}

### R046 作废状态优先
- 原文：证明文件出现清晰“作废”标记时，不论有效期是否覆盖审核日，均判为 reject。模糊到无法确认是否为作废标记时判为 ambiguous。
- 证据：['doc_structure_v1', 'label_boundary_v1']
- 检查 `void_gate` **void_status_gate**：{"scope": "label+cert", "reason_code": "material_void"}

### R047 文件版本与申报一致
- 原文：证明文件“版本”须与 required_document_version 完全一致。版本高低不自动代表可替代，不允许用更新版本自行覆盖指定版本。
- 证据：['doc_structure_v1']
- 检查 `version` **normalized_equal**：{"left": "ev.cert.version", "right": "meta.required_document_version", "normalizer": "exact_v1", "reason_code": "document_version_mismatch"}

### R048 撤回日期边界（有样例）
- 原文：任务提供撤回日期的证明文件，在审核基准日期早于撤回日时可继续按有效期判断；在撤回日当天及之后判为 reject。撤回日合法但早于签发日则判为 ambiguous。
- 适用条件：[{"field": "metadata.withdrawal_date", "op": "exists"}]
- 证据：['doc_structure_v1']
- 检查 `withdraw_before_issue` **conditional_trigger**：{"field": "meta.withdrawal_date", "op": "date_lt", "value": "ev.cert.start", "then": "unknown", "reason_code": "withdrawal_before_issue", "unknown_code": "date_unreadable", "cite": ["ev.cert.start", "ev.cert.end"]}
- 检查 `withdrawn` **conditional_trigger**：{"field": "meta.withdrawal_date", "op": "date_le", "value": "task.review_date", "then": "violate", "gate": {"field": "ev.cert.start", "op": "date_le", "value": "meta.withdrawal_date"}, "reason_code": "file_withdrawn", "unknown_code": "date_unreadable", "cite": ["ev.cert.start", "ev.cert.end"]}
- 检查 `period` **date_interval_contains**：{"start": "ev.cert.start", "end": "ev.cert.end", "at": "task.review_date", "reason_code": "certificate_period_not_covering"}


## F09 跨材料关系核验

### R049 材料编号跨源一致
- 原文：包装、证明首页和商品申报的材料编号须三方一致。仅任意两方一致不能满足本条。
- 证据：['doc_structure_v1', 'ocr_fields_v1']
- 检查 `label_vs_cert` **cross_source_match**：{"left": "ev.label.material_no", "right": "ev.cert.material_no", "normalizer": "nfkc_strip_v1", "reason_code": "material_no_mismatch"}
- 检查 `label_vs_declared` **cross_source_match**：{"left": "ev.label.material_no", "right": "meta.declared_material_number", "normalizer": "nfkc_strip_v1", "reason_code": "material_no_mismatch"}

### R050 套装组件逐项对应（有样例）
- 原文：证明文件组件表中的 component_id 与型号配对须和申报清单逐项一致。型号集合相同但对应到不同组件 ID 仍不符合。
- 证据：['doc_structure_v1', 'matrix_v1']
- 检查 `component_table` **mapping_table_match**：{"table": "ev.cert.component_table", "declared": "meta.declared_components", "unreadable_field": "ev.cert.component_table_unreadable", "reason_code": "component_mapping_mismatch", "unreadable_reason_code": "component_cell_unreadable"}

### R051 批次号在允许区间内
- 原文：包装数字批次号须位于证明给出的数字闭区间内。批次号仅允许非负整数，前导零不影响本条数值比较。
- 证据：['doc_structure_v1', 'ocr_fields_v1']
- 检查 `batch_range` **range_contains**：{"min_field": "ev.cert.batch_min", "max_field": "ev.cert.batch_max", "value": "ev.pkg.batch", "integer": true, "non_negative": true, "reason_code": "batch_out_of_range", "format_reason_code": "batch_not_integer"}

### R052 包装规格与证明规格对应
- 原文：证明文件每个型号对应一个规格。declared_model 对应规格须等于包装规格，不得借用同文件另一型号的规格。
- 证据：['doc_structure_v1', 'ocr_fields_v1']
- 检查 `declared_spec` **cross_source_match**：{"left": "ev.cert.spec_for_declared", "right": "ev.pkg.specification", "normalizer": "nfkc_strip_v1", "reason_code": "specification_mismatch"}

### R053 证明附图文字锚点匹配
- 原文：包装实拍图上的主型号和材料编号须同时与证明附图中的可见字段匹配。只有图案、颜色或版式相似不满足要求。
- 证据：['doc_structure_v1', 'ocr_fields_v1']
- 检查 `model_anchor` **cross_source_match**：{"left": "ev.label.model", "right": "ev.cert.covered_model", "normalizer": "model_v1", "reason_code": "appendix_model_mismatch"}
- 检查 `no_anchor` **cross_source_match**：{"left": "ev.label.material_no", "right": "ev.cert.material_no", "normalizer": "nfkc_strip_v1", "reason_code": "appendix_no_mismatch"}

### R054 共同编号不同主体冲突
- 原文：两份均未作废且材料编号相同的证明文件，如果联系方名称不同，应判为 ambiguous 并指出冲突，不自行选择最新上传文件。
- 证据：['doc_structure_v1']
- 检查 `party_conflict` **conflict_priority**：{"mode": "same_no_party_conflict", "reason_code": "same_no_different_party", "unknown_code": "party_unreadable"}


## F10 适用条件与规则边界

### R055 充电品类条件触发
- 原文：仅当 category 为“桌面灯”且 power_mode 为“可充电”时，包装须包含“充电前阅读说明”。其他明确类别或供电方式不适用（label=pass，applicability=not_applicable）。
- 适用条件：[{"field": "metadata.category", "op": "eq", "value": "桌面灯"}, {"field": "metadata.power_mode", "op": "eq", "value": "可充电"}]
- 证据：['ocr_fields_v1']
- 检查 `charging_warning` **exact_text_present**：{"texts": ["充电前阅读说明"], "reason_code": "charging_warning_missing", "unreadable_reason_code": "text_unreadable"}

### R056 多件装数量条件触发
- 原文：declared_quantity 大于 1 时包装须有“内含物”清单；等于 1 时不适用（label=pass，applicability=not_applicable）。数量缺失或不是正整数时判为 ambiguous。
- 适用条件：[{"field": "metadata.declared_quantity", "op": "gt", "value": 1}]
- 证据：['ocr_fields_v1']
- 检查 `contents` **field_present**：{"fields": ["ev.pkg.contents"], "reason_code": "contents_list_missing", "unreadable_reason_code": "contents_unreadable"}

### R057 两种方案择一完整满足
- 原文：材料编号可选择“包装上可见”或“固定附签上可见且连接关系明确”两种方案。任一方案完整满足即可，不得拼接两个不完整方案。
- 证据：['ocr_fields_v1', 'connection_v1']
- 检查 `plan` **either_or_plan**：{"plans": [{"kind": ["on_outer_package"]}, {"kind": ["hangtag"], "connection": true}], "reason_code": "no_complete_plan", "unknown_code": "plan_not_decidable"}

### R058 生产日期决定版本
- 原文：生产日期早于 2026-01-01 时型号前缀要求 OLD-，当天及之后要求 NEW-。前缀大小写精确比较，不按审核日期选版本。
- 证据：['ocr_fields_v1']
- 检查 `new_prefix` **regex_match**：{"target": "ev.label.model", "pattern": "^NEW-", "gate": {"field": "ev.pkg.production_date", "op": "date_ge", "value": "2026-01-01"}, "reason_code": "version_prefix_mismatch"}
- 检查 `old_prefix` **regex_match**：{"target": "ev.label.model", "pattern": "^OLD-", "gate": {"field": "ev.pkg.production_date", "op": "date_lt", "value": "2026-01-01"}, "reason_code": "version_prefix_mismatch"}

### R059 同级冲突条款处理
- 原文：本条要求所有练习盒都在正面展示空心圆；本条另规定蓝色练习盒正面不得出现空心圆。两项为同级要求，未指定例外或优先级。
- 证据：['shape_v1', 'color_v1']
- 检查 `same_level_gap` **clarification_gap**：{"gap_type": "same_level_conflict", "decisive_when": [{"field": "meta.scenario.color_version", "op": "contains", "value": "蓝"}], "cite_texts": ["所有练习盒正面须空心圆", "蓝色练习盒正面不得空心圆"], "reason_code": "rule_semantic_gap"}
- 检查 `hollow_circle` **shape_check**：{"expect": {"circle_hollow": 1}, "gate": {"field": "meta.scenario.color_version", "op": "not_contains", "value": "蓝"}, "reason_code": "hollow_circle_invalid", "unreadable_reason_code": "shape_unreadable"}

### R060 未定义阈值处理（有样例）
- 原文：较小的练习盒可以把型号放在附签上，其他练习盒须把型号放在外包装。本规则及任务附件未定义“较小”的尺寸范围或判别方法。
- 适用条件：[{"field": "metadata.scenario.is_practice_box", "op": "is_true"}]
- 证据：['connection_v1']
- 检查 `gap` **clarification_gap**：{"gap_type": "undefined_threshold", "decisive_when": [{"field": "ev.carrier.kind", "op": "ne", "value": "on_outer_package"}], "decisive_when_unknown": true, "cite": ["ev.carrier.kind"], "cite_texts": [], "reason_code": "rule_semantic_gap"}
