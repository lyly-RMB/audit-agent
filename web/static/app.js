/* O2 本地工作台前端：只做展示与调用，不做任何判定或修复。 */
const state = { lastBuild: null, lastAudit: null, selectedUnit: null };

function show(payload) {
  const panel = document.getElementById('error-panel');
  const title = document.getElementById('error-title');
  const detail = document.getElementById('error-detail');
  if (!payload) { panel.style.display = 'none'; return; }
  panel.style.display = 'block';
  title.textContent = '操作失败：' + (payload.error_code || 'unknown');
  detail.textContent = (payload.detail || '') +
    '\n可以继续：换一个参数重试，或先完成上一步（导入规则 → 构建 → 审核 → 插件）。';
}

async function api(method, path, body) {
  const options = { method, headers: { 'Content-Type': 'application/json' } };
  if (body !== undefined) options.body = JSON.stringify(body);
  const response = await fetch(path, options);
  let payload = {};
  try { payload = await response.json(); } catch (e) { payload = { error_code: 'bad_response' }; }
  if (!response.ok || payload.error_code) { show(payload); } else { show(null); }
  return payload;
}

function table(rows, columns) {
  if (!rows || !rows.length) return '<div class="muted">（空）</div>';
  const head = columns.map(c => `<th>${c.title}</th>`).join('');
  const body = rows.map(row => '<tr>' + columns.map(c => {
    const value = c.render ? c.render(row) : (row[c.key] ?? '');
    return `<td>${value}</td>`;
  }).join('') + '</tr>').join('');
  return `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

/* ---------------- 视图切换 ---------------- */
document.querySelectorAll('.tab').forEach(tab => {
  tab.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('section').forEach(s => s.classList.remove('active'));
    tab.classList.add('active');
    document.getElementById(tab.dataset.tab).classList.add('active');
  });
});

function focusTab(name) {
  const tab = document.querySelector(`.tab[data-tab="${name}"]`);
  if (tab) tab.click();
}

/* ---------------- 规则 ---------------- */
async function refreshRules() {
  const payload = await api('GET', '/api/rules');
  document.getElementById('rules-summary').textContent =
    `共 ${payload.count} 条记录（进阶 ${payload.advanced} 条 / B001 ${payload.base} 条）`;
  document.getElementById('rules-table').innerHTML = table(payload.rules, [
    { title: '规则', key: 'rule_id' }, { title: '版本', key: 'rule_version' },
    { title: '来源行', key: 'source_line' },
    { title: '正文摘要', render: r => `<code>${(r.text_sha256 || '').slice(0, 12)}…</code>` }
  ]);
}

document.getElementById('btn-import').onclick = async () => {
  const payload = await api('POST', '/api/rules/import', {});
  if (payload.error_code) return;
  const errors = payload.errors || [];
  document.getElementById('rules-summary').textContent =
    `导入 ${payload.imported} 条 · 忽略重复 ${payload.duplicates_ignored} 条 · 记录 ${payload.unique_records} 条 · 唯一 ID ${payload.unique_rule_ids} 个`;
  if (errors.length) {
    show({ error_code: errors[0].code, detail: `第 ${errors[0].line} 行：${errors[0].detail}` });
  }
  refreshRules();
};

document.getElementById('btn-import-again').onclick = async () => {
  const payload = await api('POST', '/api/rules/import', {});
  if (payload.error_code) return;
  document.getElementById('rules-summary').textContent =
    `重复导入后：记录仍为 ${payload.unique_records} 条，唯一 ID ${payload.unique_rule_ids} 个，新增 ${payload.imported} 条`;
  refreshRules();
};

document.getElementById('btn-import-bad').onclick = async () => {
  const content = document.getElementById('bad-rules').value ||
    '{"rule_id":"R900","version":"3.0","rule_text":""}';
  const payload = await api('POST', '/api/rules/import', { content });
  document.getElementById('rules-summary').textContent =
    `坏行导入：新增 ${payload.imported} 条，报错 ${(payload.errors || []).length} 条`;
  if ((payload.errors || []).length) {
    const e = payload.errors[0];
    show({ error_code: e.code, detail: `来源 ${e.source} 第 ${e.line} 行：${e.detail}` });
  }
  refreshRules();
};

document.getElementById('btn-trace').onclick = async () => {
  const rule = document.getElementById('trace-rule').value;
  const version = document.getElementById('trace-version').value;
  const match = document.getElementById('trace-match').value;
  const payload = await api('GET', `/api/rules/${rule}/${version}/text?match=${encodeURIComponent(match)}`);
  if (payload.error_code) return;
  document.getElementById('trace-out').innerHTML =
    `<div><b>${payload.rule_id}@${payload.rule_version}</b> · sha <code>${payload.text_sha256.slice(0, 12)}…</code></div>
     <div class="muted">命中片段：</div><div>${payload.quote || '（未命中，展示全文）'}</div>
     <details><summary>规则全文</summary><div>${payload.rule_text.replace(/\n/g, '<br/>')}</div></details>`;
};

/* ---------------- 构建 ---------------- */
async function refreshBuild(id) {
  if (!id) return;
  const payload = await api('GET', `/api/builds/${id}`);
  if (payload.error_code) return;
  state.lastBuild = id;
  document.getElementById('build-summary').innerHTML =
    `任务 <code>${id}</code> · 状态 ${payload.status} · pid ${payload.pid || '—'} ·
     构建 ${payload.counts.built} / 失败 ${payload.counts.error} / 待跑 ${payload.counts.pending}（共 ${payload.counts.total}）`;
  document.getElementById('build-items').innerHTML = table(payload.items, [
    { title: '规则', key: 'rule_id' }, { title: '版本', key: 'rule_version' },
    { title: '状态', render: r => `<span class="pill ${r.status === 'built' ? 'pass' : r.status === 'error' ? 'reject' : 'error'}">${r.status}</span>` },
    { title: 'pid', key: 'pid' },
    { title: '产物版本', key: 'artifact_version' },
    { title: '错误码', key: 'error_code' }
  ]);
}

document.getElementById('btn-single').onclick = async () => {
  const payload = await api('POST', '/api/builds', {
    kind: 'single',
    rule_id: document.getElementById('single-rule').value,
    rule_version: document.getElementById('single-version').value
  });
  if (payload.error_code) return;
  document.getElementById('build-summary').innerHTML =
    `任务 <code>${payload.task_id}</code> · 真实进程 pid ${payload.pid} · 产物 ${payload.artifacts}`;
  refreshBuild(payload.task_id);
};

document.getElementById('btn-bundle').onclick = async () => {
  const payload = await api('POST', '/api/builds', { kind: 'bundle' });
  if (payload.error_code) return;
  document.getElementById('build-summary').innerHTML =
    `整包构建 <code>${payload.task_id}</code> · 状态 ${payload.status} · 规则 ${payload.rules} 条 · 成功 ${payload.counts.built} 条 · 产物 ${payload.artifacts}`;
  document.getElementById('activate-build').value = payload.task_id;
  refreshBuild(payload.task_id);
};

document.getElementById('btn-batch').onclick = async () => {
  const limitRaw = document.getElementById('batch-limit').value;
  const payload = await api('POST', '/api/builds', { kind: 'batch', limit: limitRaw ? Number(limitRaw) : null });
  if (payload.error_code) return;
  document.getElementById('build-summary').innerHTML =
    `批量任务 <code>${payload.task_id}</code> · 状态 ${payload.status} · 剩余 ${payload.remaining} 条`;
  refreshBuild(payload.task_id);
};

document.getElementById('btn-resume').onclick = async () => {
  if (!state.lastBuild) { show({ error_code: 'no_build_selected', detail: '先跑一次构建' }); return; }
  const payload = await api('POST', `/api/builds/${state.lastBuild}/resume`);
  if (payload.error_code) return;
  document.getElementById('build-summary').innerHTML =
    `续跑完成：本次处理 ${payload.processed} 条，已完成保留 ${payload.preserved} 条，剩余 ${payload.remaining} 条`;
  refreshBuild(state.lastBuild);
};

document.getElementById('btn-retry').onclick = async () => {
  if (!state.lastBuild) { show({ error_code: 'no_build_selected', detail: '先跑一次构建' }); return; }
  const payload = await api('POST', `/api/builds/${state.lastBuild}/retry`);
  if (payload.error_code) return;
  document.getElementById('build-summary').innerHTML =
    `重试任务 <code>${payload.task_id}</code> · 状态 ${payload.status} · 去重 ${payload.deduplicated ? '是' : '否'}`;
  refreshBuild(payload.task_id);
};

/* ---------------- 审核与证据 ---------------- */
async function refreshUnits(auditId) {
  const payload = await api('GET', `/api/audits/${auditId}/units`);
  document.getElementById('audit-units').innerHTML = table(payload.units, [
    { title: '单元', render: r => `<code>${r.audit_unit_id}</code>` },
    { title: '规则', render: r => `${r.rule_id}@${r.rule_version}` },
    { title: '结论', render: r => `<span class="pill ${r.label || 'error'}">${r.label || r.execution_status}</span>` },
    { title: '理由码', key: 'reason_code' },
    { title: '产物版本', key: 'artifact_version' },
    { title: '定位', render: r => `<button data-unit="${r.audit_unit_id}">看证据</button>` }
  ]);
  document.querySelectorAll('button[data-unit]').forEach(btn => {
    btn.onclick = () => unitDetail(auditId, btn.dataset.unit);
  });
}

async function unitDetail(auditId, unitId) {
  const payload = await api('GET', `/api/audits/${auditId}/units/${unitId}`);
  if (payload.error_code) return;
  state.selectedUnit = unitId;
  const rule = payload.rule;
  const explanations = payload.explanations;
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  // one figure per cited material; every bbox drawn on top of the page it names
  const materials = payload.materials || [];
  const figures = materials.map(m => {
    const boxes = payload.evidence.filter(e => e.material_id === m.material_id && e.bbox_ready && e.page_matches);
    const rects = boxes.map((e, i) => {
      const [x1, y1, x2, y2] = e.bbox;
      return `<div class="bbox" style="left:${x1 * 100}%;top:${y1 * 100}%;width:${(x2 - x1) * 100}%;height:${(y2 - y1) * 100}%" title="${esc(e.fact)}"></div>`;
    }).join('');
    const src = `/api/audits/${auditId}/units/${unitId}/materials/${m.material_id}`;
    const caption = boxes.map((e, i) => `<div class="mono">[${i + 1}] ${esc(e.fact)} · 页 ${e.page_index}</div>`).join('');
    return `<div class="figure"><div class="page"><img src="${src}" alt="${esc(m.relative_path)}" />${rects}</div>
      <div class="muted">${esc(m.relative_path)} · ${m.role} · 页 ${m.page_index}</div>${caption}</div>`;
  }).join('');
  document.getElementById('unit-detail').innerHTML = `
    <div class="card">
      <div><b>${payload.audit_unit_id}</b> · ${payload.conclusion.label || payload.conclusion.execution_status}
        <span class="muted">（理由码 ${payload.conclusion.reason_code}）</span></div>
      <ol>
        <li>规则 ${rule.rule_id}@${rule.rule_version}（正文 sha <code>${(rule.text_sha256 || '').slice(0, 12)}…</code>）</li>
        <li>规则原文片段：${esc((rule.rule_text || '').slice(0, 160))}…</li>
        <li>结论与理由：${esc(payload.conclusion.reason)}</li>
        <li>材料 / 页 / 区域：
          ${payload.evidence.map(e =>
          `<div class="mono">${e.material_id} → ${e.material_relative_path || '（缺材料）'} · 页 ${e.page_index}·${e.page_matches ? '匹配' : '不匹配'} · bbox ${JSON.stringify(e.bbox)}</div>`).join('') || '（无证据）'}</li>
        <li>产物 ${payload.artifact.artifact_version} · 构建 ${payload.artifact.build_id} · pid ${payload.artifact.build_pid}</li>
      </ol>
      <div class="figures">${figures || '<div class="muted">该单元无可展示的材料图像</div>'}</div>
      <div class="muted">五项解释齐全：${Object.entries(explanations).map(([k, v]) => `${k}=${v}`).join(' · ')}</div>
    </div>`;
  document.getElementById('unit-detail').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

document.getElementById('btn-audit').onclick = async () => {
  const payload = await api('POST', '/api/audits', {});
  if (payload.error_code) return;
  state.lastAudit = payload.audit_id;
  document.getElementById('audit-id').value = payload.audit_id;
  document.getElementById('audit-summary').innerHTML =
    `审核 <code>${payload.audit_id}</code> · ${payload.units} 单元 · pass ${payload.labels.pass} / reject ${payload.labels.reject} / ambiguous ${payload.labels.ambiguous} · error ${payload.errors}
     ${payload.metrics && payload.metrics.accuracy !== undefined ? `· accuracy ${payload.metrics.accuracy}` : ''}`;
  refreshUnits(payload.audit_id);
};

document.getElementById('btn-audit-units').onclick = async () => {
  const id = document.getElementById('audit-id').value || state.lastAudit;
  if (!id) { show({ error_code: 'no_audit_selected', detail: '先跑一次审核' }); return; }
  refreshUnits(id);
};

document.getElementById('btn-unit').onclick = async () => {
  const id = document.getElementById('audit-id').value || state.lastAudit;
  const unit = document.getElementById('unit-id').value;
  if (!id || !unit) { show({ error_code: 'missing_arguments', detail: '需要审核 ID 与 audit_unit_id' }); return; }
  unitDetail(id, unit);
};

document.getElementById('btn-export').onclick = async () => {
  const id = document.getElementById('audit-id').value || state.lastAudit;
  if (!id) { show({ error_code: 'no_audit_selected', detail: '先跑一次审核' }); return; }
  const payload = await api('GET', `/api/audits/${id}/export?format=jsonl`);
  if (payload.error_code) return;
  document.getElementById('audit-summary').innerHTML =
    `已导出 ${payload.rows} 行（唯一 ID ${payload.unique_ids} 个，版本 ${payload.versions.length} 个）→ <code>${payload.path}</code>`;
};

/* ---------------- 版本比较 ---------------- */
document.getElementById('btn-compare').onclick = async () => {
  const payload = await api('POST', '/api/compare', {
    baseline_audit_id: document.getElementById('audit-base').value,
    candidate_audit_id: document.getElementById('audit-cand').value
  });
  if (payload.error_code) return;
  document.getElementById('compare-out').innerHTML = `
    <div>修复 ${payload.counts.fixed} · 新增错误 ${payload.counts.new_error} ·
         未变化 ${payload.counts.unchanged} · 仍错 ${payload.counts.still_wrong}</div>
    <div class="muted">新增执行失败：${payload.new_execution_failure_ids.join(', ') || '无'}</div>
    <div class="muted">基线 accuracy ${payload.baseline.accuracy} → 候选 ${payload.candidate.accuracy}</div>`;
};

document.getElementById('btn-versions').onclick = async () => {
  const payload = await api('GET', '/api/versions');
  document.getElementById('compare-out').innerHTML = table(payload.history, [
    { title: '版本指针', render: r => `<code>${r.id}</code>` },
    { title: '构建', render: r => `<code>${r.build_id}</code>` },
    { title: '指针 hash', render: r => `<code>${r.pointer_sha256.slice(0, 16)}…</code>` },
    { title: '活动', render: r => (r.active ? '是' : '') }
  ]);
};

/* ---------------- 插件 ---------------- */
async function refreshPlugins() {
  const payload = await api('GET', '/api/plugins');
  document.getElementById('plugins-table').innerHTML = table(payload.plugins, [
    { title: '插件', key: 'plugin_id' },
    { title: '版本', key: 'plugin_version' },
    { title: '用途', key: 'purpose' },
    { title: '启用', render: r => `<button data-toggle="${r.plugin_id}" data-enabled="${r.enabled}">${r.enabled ? '已启用（点击禁用）' : '已禁用（点击启用）'}</button>` }
  ]);
  document.querySelectorAll('button[data-toggle]').forEach(btn => {
    btn.onclick = async () => {
      await api('POST', `/api/plugins/${btn.dataset.toggle}/toggle`, { enabled: btn.dataset.enabled !== '1' });
      refreshPlugins();
    };
  });
}

document.getElementById('btn-plugin-run').onclick = async () => {
  const id = document.getElementById('plugin-audit').value || state.lastAudit;
  if (!id) { show({ error_code: 'no_audit_selected', detail: '先跑一次审核' }); return; }
  const payload = await api('POST', '/api/plugins/run', { audit_id: id });
  if (payload.error_code) return;
  document.getElementById('plugins-out').innerHTML =
    `本次实际调用：${payload.called.join(', ') || '无'}；
     跳过（禁用）：${(payload.skipped || []).map(s => s.plugin_id).join(', ') || '无'}；
     失败：${(payload.failures || []).map(f => f.plugin_id + ':' + f.code).join(', ') || '无'}
     <pre class="mono">${JSON.stringify(payload.reports.map(r => ({ plugin: r.plugin_id, metrics: r.metrics })), null, 1)}</pre>`;
};

document.getElementById('btn-rollback').onclick = async () => {
  const payload = await api('POST', '/api/versions/rollback', {});
  if (payload.error_code) return;
  document.getElementById('compare-out').innerHTML =
    `已回滚到 <code>${payload.version_id}</code> · 指针 hash <code>${payload.pointer_sha256.slice(0, 16)}…</code>
     · 是否回到首版 ${payload.matches_first_version ? '是' : '否'}`;
};

async function activateVersion(force) {
  const path = document.getElementById('activate-path').value.trim();
  const buildId = document.getElementById('activate-build').value || state.lastBuild;
  if (!path && !buildId) {
    show({ error_code: 'no_build_selected', detail: '先构建出候选，或填写 iterate 的 candidate 目录' });
    return;
  }
  const payload = await api('POST', '/api/versions/activate',
                            path ? { path, force } : { build_id: buildId, force });
  const out = document.getElementById('compare-out');
  if (payload.error_code === 'promotion_gate_failed') {
    const g = payload.gate;
    out.innerHTML = `<div class="warn">门槛未通过，保留当前活动版本：反馈集 ${g.feedback_set_accuracy} · 保护集 ${g.protected_set_accuracy}
      · 新增执行失败 ${g.new_execution_failures} · 报告 <code>${g.report}</code>
      <button id="btn-force-activate">仍要强制激活（会留痕）</button></div>`;
    document.getElementById('btn-force-activate').onclick = () => activateVersion(true);
    return;
  }
  if (payload.error_code) return;
  out.innerHTML =
    `已激活版本 <code>${payload.version_id}</code> · 指针 hash <code>${payload.pointer_sha256.slice(0, 16)}…</code> · 条目 ${payload.entries}
     ${payload.gate ? `· 门槛 反馈集 ${payload.gate.feedback_set_accuracy} / 保护集 ${payload.gate.protected_set_accuracy} / 可晋升 ${payload.gate.promotion_eligible}` : ''}
     ${payload.forced ? ' · <b>强制激活</b>' : ''}`;
}

document.getElementById('btn-activate').onclick = () => activateVersion(false);

/* ---------------- 五个固定入口 ---------------- */
document.querySelectorAll('.entry').forEach(entry => {
  entry.onclick = () => {
    const kind = entry.dataset.entry;
    if (kind === 'import') { focusTab('rules'); document.getElementById('btn-import').click(); }
    if (kind === 'single') { focusTab('builds'); document.getElementById('btn-single').click(); }
    if (kind === 'evidence') {
      focusTab('audits');
      const unit = document.getElementById('unit-id').value || state.selectedUnit;
      if (unit) document.getElementById('btn-unit').click();
      else document.getElementById('btn-audit-units').click();
    }
    if (kind === 'activate') { focusTab('compare'); document.getElementById('btn-activate').click(); }
    if (kind === 'rollback') { focusTab('compare'); document.getElementById('btn-rollback').click(); }
  };
});

refreshRules();
refreshPlugins();
api('GET', '/api/versions').then(payload => { if (!payload.error_code) state.versions = payload; });
