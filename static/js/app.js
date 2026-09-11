/* ═══════════════════════════════════════
   复杂指令多轮对话评测系统 - 前端逻辑
   ═══════════════════════════════════════ */

const API = {
  async get(url) {
    const r = await fetch(url);
    return r.json();
  },
  async post(url, body) {
    const r = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    });
    return r.json();
  },
  async delete(url) {
    const r = await fetch(url, { method: 'DELETE' });
    return r.json();
  },
  async upload(url, formData) {
    const r = await fetch(url, { method: 'POST', body: formData });
    return r.json();
  }
};

// ═══ 全局状态 ═══
const state = {
  scenarios: [],
  features: null,
  benchmarkResults: null,
  realworldResults: null,
  reportContent: '',
  quickChatSession: null,
  currentEval: null,
  benchmarkComplexity: null,
  benchmarkAnalysis: null
};

let activeRoleId = null;

// ═══════════════════════════════════════
// UI 工具函数
// ═══════════════════════════════════════

function showLoading(msg) {
  const el = document.getElementById('loadingOverlay');
  if (el) {
    el.style.display = 'flex';
    document.getElementById('loadingText').textContent = msg || '处理中...';
  }
}

function hideLoading() {
  const el = document.getElementById('loadingOverlay');
  if (el) el.style.display = 'none';
}

function toast(msg, type) {
  const container = document.getElementById('toastContainer');
  if (!container) return;
  const colors = { success: '#10b981', error: '#ef4444', info: '#6366f1', warning: '#f59e0b' };
  const icons = { success: '✓', error: '✕', info: 'ℹ', warning: '⚠' };
  const toastEl = document.createElement('div');
  toastEl.className = 'toast toast-' + (type || 'info');
  toastEl.style.cssText = 'background:#1f2937;color:#fff;padding:12px 20px;border-radius:8px;font-size:14px;box-shadow:0 4px 12px rgba(0,0,0,0.3);animation:slideIn 0.3s ease;max-width:350px;display:flex;align-items:center;gap:8px;margin-bottom:4px';
  toastEl.innerHTML = `<span style="color:${colors[type]||colors.info}">${icons[type]||icons.info}</span> ${msg}`;
  container.appendChild(toastEl);
  setTimeout(() => { toastEl.style.opacity = '0'; toastEl.style.transition = 'opacity 0.3s'; setTimeout(() => toastEl.remove(), 300); }, 3000);
}

// ═══════════════════════════════════════
// API 配置
// ═══════════════════════════════════════

function showApiConfig() {
  document.getElementById('apiModal').style.display = 'flex';
  loadCurrentApiConfig();
}

function closeApiConfig() {
  document.getElementById('apiModal').style.display = 'none';
}

async function loadCurrentApiConfig() {
  const r = await API.get('/api/config/llm');
  if (r.code === 0) {
    document.getElementById('apiKey').value = '';
    document.getElementById('apiBaseUrl').value = r.data.base_url || 'https://api.moonshot.cn/v1';
    // 根据当前 base_url 猜测提供商
    let provider = 'custom';
    let matched = false;
    for (const [key, preset] of Object.entries(PROVIDER_PRESETS)) {
      if (key === 'custom') continue;
      if (preset.url && r.data.base_url && r.data.base_url.toLowerCase().includes(preset.url.replace('https://', '').split('/')[0].toLowerCase())) {
        provider = key;
        matched = true;
        break;
      }
    }
    document.getElementById('providerSelect').value = provider;
    populateModelSelect(provider, r.data.model || '');
    // 如果是已匹配的预设提供商，不需要额外操作
    // 自定义模式下 populateModelSelect 已处理
  }
}

const PROVIDER_PRESETS = {
  kimi: {
    url: 'https://api.moonshot.cn/v1',
    models: [
      { value: 'moonshot-v1-8k', label: 'moonshot-v1-8k（快速）' },
      { value: 'moonshot-v1-32k', label: 'moonshot-v1-32k（推荐）' },
      { value: 'moonshot-v1-128k', label: 'moonshot-v1-128k（长文本）' }
    ]
  },
  deepseek: {
    url: 'https://api.deepseek.com/v1',
    models: [
      { value: 'deepseek-chat', label: 'deepseek-chat（通用）' },
      { value: 'deepseek-reasoner', label: 'deepseek-reasoner（推理）' }
    ]
  },
  qwen: {
    url: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    models: [
      { value: 'qwen-turbo', label: 'qwen-turbo（快速）' },
      { value: 'qwen-plus', label: 'qwen-plus（平衡）' },
      { value: 'qwen-max', label: 'qwen-max（最强）' }
    ]
  },
  zhipu: {
    url: 'https://open.bigmodel.cn/api/paas/v4',
    models: [
      { value: 'glm-4-flash', label: 'glm-4-flash（快速）' },
      { value: 'glm-4-plus', label: 'glm-4-plus（平衡）' },
      { value: 'glm-4', label: 'glm-4（旗舰）' }
    ]
  },
  openai: {
    url: 'https://api.openai.com/v1',
    models: [
      { value: 'gpt-4o-mini', label: 'gpt-4o-mini（快速）' },
      { value: 'gpt-4o', label: 'gpt-4o（推荐）' },
      { value: 'gpt-4-turbo', label: 'gpt-4-turbo（长文本）' }
    ]
  },
  custom: {
    url: '',
    models: [{ value: '', label: '手动输入模型名...' }]
  }
};

function populateModelSelect(provider, currentModel) {
  const select = document.getElementById('apiModel');
  const customInput = document.getElementById('apiModelCustom');
  const preset = PROVIDER_PRESETS[provider] || PROVIDER_PRESETS.custom;

  if (provider === 'custom') {
    // 自定义模式：隐藏下拉框，显示文本输入框
    select.style.display = 'none';
    customInput.style.display = 'block';
    customInput.value = currentModel || '';
    customInput.placeholder = '输入模型名，如 gpt-4o-mini, qwen-plus, claude-3-opus...';
  } else {
    // 预设模式：显示下拉框，隐藏文本输入框
    select.style.display = 'block';
    customInput.style.display = 'none';
    select.innerHTML = '';
    preset.models.forEach(m => {
      const opt = document.createElement('option');
      opt.value = m.value;
      opt.textContent = m.label;
      if (m.value === currentModel) opt.selected = true;
      select.appendChild(opt);
    });
  }
}

function switchProvider() {
  const provider = document.getElementById('providerSelect').value;
  const preset = PROVIDER_PRESETS[provider] || PROVIDER_PRESETS.custom;
  if (preset.url) document.getElementById('apiBaseUrl').value = preset.url;
  populateModelSelect(provider, preset.models[0]?.value || '');
}

async function saveApiConfig() {
  const apiKey = document.getElementById('apiKey').value.trim();
  const baseUrl = document.getElementById('apiBaseUrl').value.trim();
  // 自定义模式下从文本框读取，预设模式从下拉框读取
  const provider = document.getElementById('providerSelect').value;
  const model = (provider === 'custom')
    ? document.getElementById('apiModelCustom').value.trim()
    : document.getElementById('apiModel').value.trim();

  if (!apiKey) { toast('请输入 API Key', 'error'); return; }
  if (!model) { toast('请输入或选择模型名', 'error'); return; }

  showLoading('正在连接测试...');
  const r = await API.post('/api/config/llm', { api_key: apiKey, base_url: baseUrl, model: model });
  hideLoading();

  if (r.code === 0) {
    toast('连接成功！提供商: ' + (r.data.provider || '未知'), 'success');
    updateConnectionStatus(true, r.data.provider || '已连接');
    closeApiConfig();
  } else {
    toast(r.msg, 'error');
    updateConnectionStatus(false, '未连接');
  }
}

function updateConnectionStatus(connected, label) {
  const dot = document.querySelector('#statusDot .dot');
  const text = document.getElementById('statusText');
  if (!dot || !text) return;
  if (connected) {
    dot.classList.remove('offline');
    dot.classList.add('online');
    text.textContent = label || '已连接';
  } else {
    dot.classList.remove('online');
    dot.classList.add('offline');
    text.textContent = label || '未连接';
  }
}

// ═══════════════════════════════════════
// 角色库管理
// ═══════════════════════════════════════

async function loadRoleLibrary() {
  const r = await API.get('/api/role/library');
  if (r.code !== 0) return;

  const select = document.getElementById('roleLibrarySelect');
  const currentRole = (await API.get('/api/role')).data || {};

  select.innerHTML = '<option value="">-- 选择或搜索角色 --</option>';
  r.data.forEach(role => {
    const opt = document.createElement('option');
    opt.value = role.id;
    opt.textContent = role.name + (role.domain ? ' (' + role.domain + ')' : '');
    if (role.id === currentRole.id) {
      opt.selected = true;
      activeRoleId = role.id;
    }
    select.appendChild(opt);
  });

  if (activeRoleId) {
    document.getElementById('btnDeleteRole').style.display = 'inline-block';
    loadVersionHistory(activeRoleId);
  }
}

async function saveRole() {
  const config = {
    name: document.getElementById('roleName').value.trim(),
    domain: document.getElementById('roleDomain').value.trim(),
    tone: document.getElementById('roleTone').value,
    description: document.getElementById('roleDesc').value.trim(),
    system_prompt: document.getElementById('roleSystemPrompt').value.trim(),
    intent_prompt: document.getElementById('roleIntentPrompt').value.trim(),
    opening_line: document.getElementById('roleOpeningLine').value.trim()
  };

  if (!config.name || !config.system_prompt) {
    toast('角色名称和System Prompt为必填项', 'error'); return;
  }

  if (activeRoleId) config.id = activeRoleId;

  const r = await API.post('/api/role', config);
  if (r.code === 0) {
    activeRoleId = r.data.id;
    await loadRoleLibrary();
    await loadVersionHistory(activeRoleId);

    // 后端已自动处理版本记录，前端只需提示
    if (r.data.version_recorded) {
      toast('✅ 角色已保存，Prompt 变更已自动记录为新版本', 'success');
    } else {
      toast('✅ 角色已保存到库', 'success');
    }
  } else {
    toast(r.msg, 'error');
  }
  return r;
}

async function switchToRole(roleId) {
  if (!roleId) return;
  const r = await API.get('/api/role/library/' + roleId);
  if (r.code === 0) {
    const role = r.data;
    document.getElementById('roleName').value = role.name || '';
    document.getElementById('roleDomain').value = role.domain || '';
    document.getElementById('roleTone').value = role.tone || '专业友好';
    document.getElementById('roleDesc').value = role.description || '';
    document.getElementById('roleSystemPrompt').value = role.system_prompt || '';
    document.getElementById('roleIntentPrompt').value = role.intent_prompt || '';
    document.getElementById('roleOpeningLine').value = role.opening_line || '';
    activeRoleId = role.id;
    document.getElementById('btnDeleteRole').style.display = 'inline-block';
    loadVersionHistory(activeRoleId);
    toast('已切换到角色: ' + role.name, 'info');
  }
}

async function loadVersionHistory(roleId) {
  const r = await API.get('/api/role/library/' + roleId + '/versions');
  const select = document.getElementById('versionSelect');
  const info = document.getElementById('versionInfo');

  if (r.code === 0 && r.data.length > 1) {
    select.style.display = 'inline-block';
    select.innerHTML = r.data.map((v, i) =>
      `<option value="${i}">${v.version} - ${v.time || v.change_desc || ''}</option>`
    ).join('');
    if (info) info.textContent = `📋 共 ${r.data.length} 个版本`;
  } else {
    select.style.display = 'none';
    if (info) info.textContent = r.code === 0 && r.data.length === 1 ? '仅有当前版本' : '';
  }
}

async function switchVersion(versionIdx) {
  const r = await API.get('/api/role/library/' + activeRoleId + '/versions');
  if (r.code === 0 && r.data[versionIdx]) {
    const v = r.data[versionIdx];
    const textarea = document.getElementById('roleSystemPrompt');
    textarea.value = v.prompt || '';
    // 自动调整 textarea 高度以完整显示 prompt 文本
    textarea.style.height = 'auto';
    textarea.style.height = Math.max(textarea.scrollHeight, 120) + 'px';
    // 滚动到 Prompt 区域让用户看到内容
    textarea.scrollTop = 0;
    textarea.focus();
    toast('已切换到版本: ' + v.version + '（完整 Prompt 已显示）', 'info');
  }
}

async function createNewRole() {
  const config = {
    name: document.getElementById('roleName').value.trim() || '新角色',
    domain: document.getElementById('roleDomain').value.trim() || '通用',
    tone: document.getElementById('roleTone').value || '专业友好',
    description: document.getElementById('roleDesc').value.trim(),
    system_prompt: document.getElementById('roleSystemPrompt').value.trim() || '你是一名专业的AI助手。',
    intent_prompt: document.getElementById('roleIntentPrompt').value.trim(),
    opening_line: document.getElementById('roleOpeningLine').value.trim()
  };

  const r = await API.post('/api/role/new', config);
  if (r.code === 0) {
    activeRoleId = r.data.id;
    toast('新角色已创建', 'success');
    await loadRoleLibrary();
    document.getElementById('btnDeleteRole').style.display = 'inline-block';
  } else {
    toast(r.msg, 'error');
  }
}

async function deleteCurrentRole() {
  if (!activeRoleId) { toast('没有选中角色', 'error'); return; }
  if (!confirm('确定要删除此角色吗？此操作不可撤销。')) return;

  const r = await API._delete('/api/role/library/' + activeRoleId);
  if (r.code === 0) {
    activeRoleId = null;
    document.getElementById('btnDeleteRole').style.display = 'none';
    document.getElementById('versionSelect').style.display = 'none';
    clearRoleForm();
    toast('角色已删除', 'success');
    await loadRoleLibrary();
  } else {
    toast(r.msg, 'error');
  }
}

API._delete = async function(url) {
  const r = await fetch(url, { method: 'DELETE' });
  return r.json();
};

function clearRoleForm() {
  document.getElementById('roleName').value = '';
  document.getElementById('roleDomain').value = '';
  document.getElementById('roleTone').value = '专业友好';
  document.getElementById('roleDesc').value = '';
  document.getElementById('roleSystemPrompt').value = '';
  document.getElementById('roleIntentPrompt').value = '';
  document.getElementById('roleOpeningLine').value = '';
  activeRoleId = null;
  document.getElementById('btnDeleteRole').style.display = 'none';
  document.getElementById('versionSelect').style.display = 'none';
  document.getElementById('versionInfo').textContent = '';
}

// ═══════════════════════════════════════
// 快速角色测试
// ═══════════════════════════════════════

async function testRoleDialog() {
  const roleConfig = {
    name: document.getElementById('roleName').value.trim(),
    domain: document.getElementById('roleDomain').value.trim(),
    tone: document.getElementById('roleTone').value,
    description: document.getElementById('roleDesc').value.trim(),
    system_prompt: document.getElementById('roleSystemPrompt').value.trim(),
    intent_prompt: document.getElementById('roleIntentPrompt').value.trim(),
    opening_line: document.getElementById('roleOpeningLine').value.trim()
  };

  if (!roleConfig.system_prompt) {
    toast('请先填写System Prompt', 'error'); return;
  }

  // 先保存
  const saved = await saveRole();
  if (!saved || saved.code !== 0) return;

  // 显示对话卡片
  const card = document.getElementById('quickChatCard');
  card.style.display = 'block';
  document.getElementById('quickChatRoleName').textContent = '— ' + roleConfig.name;

  // 生成开场白
  showLoading('AI正在生成开场白...');
  const manualKbId = document.getElementById('manualKbSelect')?.value || '';
  const r = await API.post('/api/role/opening', {
    role_config: roleConfig,
    session_id: 'quick_' + Date.now(),
    kb_id: manualKbId
  });
  hideLoading();

  if (r.code === 0) {
    state.quickChatSession = r.data.session_id;
    const window = document.getElementById('quickChatWindow');
    window.innerHTML = `<div class="chat-msg"><span class="chat-role ai">🤖 ${roleConfig.name}</span><div>${escHtml(r.data.reply)}</div></div>`;
    toast('AI已发起对话，请在下方输入回复', 'info');
  } else {
    document.getElementById('quickChatWindow').innerHTML = '<div class="empty-tip">❌ 开场白生成失败：' + escHtml(r.msg) + '</div>';
  }
}

async function sendQuickChat() {
  const msg = document.getElementById('quickChatInput').value.trim();
  if (!msg) return;

  const area = document.getElementById('quickChatWindow');
  area.innerHTML += `<div class="chat-msg"><span class="chat-role user">👤 你</span><div>${escHtml(msg)}</div></div>`;

  const manualKbId = document.getElementById('manualKbSelect')?.value || '';
  const r = state.quickChatSession
    ? await API.post('/api/role/chat', { session_id: state.quickChatSession, message: msg, kb_id: manualKbId })
    : await API.post('/api/role/test', { message: msg, kb_id: manualKbId });

  if (r.code === 0) {
    state.quickChatSession = r.data.session_id;
    area.innerHTML += `<div class="chat-msg"><span class="chat-role ai">🤖 AI</span><div>${escHtml(r.data.reply)}</div></div>`;
    area.scrollTop = area.scrollHeight;
  } else {
    area.innerHTML += `<div class="chat-msg"><span style="color:var(--danger)">❌ ${escHtml(r.msg)}</span></div>`;
  }
  document.getElementById('quickChatInput').value = '';
}

function hangupQuickChat() {
  // 立即终止对话，无需确认
  const area = document.getElementById('quickChatWindow');
  area.innerHTML += `<div class="chat-msg" style="text-align:center;padding:12px;color:#ef4444;font-weight:600;border-top:1px dashed #fca5a5;margin-top:8px">📞 通话已挂断</div>`;
  area.scrollTop = area.scrollHeight;

  // 终止对话会话
  state.quickChatSession = null;

  // 更新状态指示
  const statusEl = document.getElementById('quickChatStatus');
  if (statusEl) { statusEl.textContent = '🔴 已挂断'; statusEl.style.color = '#ef4444'; }

  // 禁用输入区域，保留界面供用户分析
  document.getElementById('quickChatInput').disabled = true;
  document.getElementById('quickChatInput').placeholder = '通话已结束，点击「重新开始」可发起新对话';
  document.querySelector('#quickChatCard .btn-primary').disabled = true;
  document.getElementById('quickChatHangupBtn').disabled = true;

  // 显示分析与迭代优化区域
  const analyzeSection = document.getElementById('quickChatAnalyzeSection');
  if (analyzeSection) analyzeSection.style.display = 'block';

  toast('通话已挂断，可点击下方「分析并优化 Prompt」获取改进建议', 'info');
}

function resetQuickChat() {
  document.getElementById('quickChatWindow').innerHTML = '';
  state.quickChatSession = null;
  // 恢复输入区域状态
  document.getElementById('quickChatInput').disabled = false;
  document.getElementById('quickChatInput').placeholder = '你（接听方）输入回复...';
  document.querySelector('#quickChatCard .btn-primary').disabled = false;
  document.getElementById('quickChatHangupBtn').disabled = false;
  // 恢复状态指示
  const statusEl = document.getElementById('quickChatStatus');
  if (statusEl) { statusEl.textContent = '🟢 通话中'; statusEl.style.color = 'var(--success)'; }
  // 隐藏分析区域
  const analyzeSection = document.getElementById('quickChatAnalyzeSection');
  if (analyzeSection) analyzeSection.style.display = 'none';
  document.getElementById('manualIterateResult').style.display = 'none';
  toast('对话已重置', 'info');
}

// ═══════════════════════════════════════
// 手动测试 - Prompt 迭代优化
// ═══════════════════════════════════════

async function analyzeManualChat() {
  // 收集对话记录
  const chatWindow = document.getElementById('quickChatWindow');
  const msgs = chatWindow.querySelectorAll('.chat-msg');
  if (msgs.length < 2) { toast('对话轮次太少，至少需要2轮才能分析', 'warning'); return; }

  const systemPrompt = document.getElementById('roleSystemPrompt').value.trim();
  if (!systemPrompt) { toast('未找到 System Prompt，无法优化', 'error'); return; }

  // 提取对话文本
  const dialogLines = [];
  msgs.forEach(m => {
    const text = m.textContent.trim();
    if (text && !text.includes('通话已挂断')) dialogLines.push(text);
  });

  const btn = document.getElementById('btnManualAnalyze');
  btn.disabled = true; btn.textContent = '⏳ 分析中...';
  showLoading('正在分析对话并生成优化建议...');

  try {
    // Step 1: 评估对话质量
    const evalR = await API.post('/api/eval/problems', {
      dialog: dialogLines.join('\n'),
      system_prompt: systemPrompt
    });

    let problems = [];
    if (evalR.code === 0 && evalR.data?.problems?.length) {
      problems = evalR.data.problems;
    }

    // 渲染问题列表
    const problemsEl = document.getElementById('manualProblems');
    if (problems.length) {
      problemsEl.innerHTML = `<div style="font-weight:700;font-size:13px;margin-bottom:8px;color:var(--danger)">⚠️ 发现 ${problems.length} 个问题</div>` +
        problems.map(p => `<div class="problem-item">
          <span style="font-weight:600">[${p.type || '问题'}]</span> ${escHtml(p.description || '')}
          ${p.suggestion ? `<div style="margin-top:3px;color:var(--primary)">💡 ${escHtml(p.suggestion)}</div>` : ''}
        </div>`).join('');
    } else {
      problemsEl.innerHTML = '<div style="color:var(--success);font-size:13px;padding:8px">✅ 未发现明显问题，Prompt 表现良好！</div>';
    }

    // Step 2: 调用迭代优化
    if (problems.length) {
      const iterR = await API.post('/api/multi-agent/iterate', {
        prompt: systemPrompt,
        problems: problems
      });

      if (iterR.code === 0) {
        const improvement = iterR.data;
        const changes = improvement.changes || [];
        document.getElementById('manualChanges').innerHTML = changes.length
          ? `<div style="font-weight:700;font-size:13px;margin-bottom:8px;color:var(--primary)">🔧 建议修改 (${changes.length}处)</div>` +
            changes.map(c => `<div class="change-item">
              <div style="font-size:11px;color:var(--text3);margin-bottom:4px">❗ ${escHtml(c.problem||'')}</div>
              ${c.original ? `<div class="orig">原：${escHtml(c.original)}</div>` : ''}
              ${c.improved ? `<div class="improved">改：${escHtml(c.improved)}</div>` : ''}
              ${c.reason ? `<div style="font-size:11px;color:var(--text2);margin-top:3px">理由：${escHtml(c.reason)}</div>` : ''}
            </div>`).join('')
          : '';
        document.getElementById('manualImprovedPrompt').value = improvement.improved_prompt || systemPrompt;
      } else {
        document.getElementById('manualChanges').innerHTML = '';
        document.getElementById('manualImprovedPrompt').value = systemPrompt;
        toast('迭代优化调用失败: ' + (iterR.msg || ''), 'error');
      }
    } else {
      document.getElementById('manualChanges').innerHTML = '';
      document.getElementById('manualImprovedPrompt').value = systemPrompt;
    }

    document.getElementById('manualIterateResult').style.display = 'block';
  } catch(e) {
    toast('分析失败: ' + e.message, 'error');
  } finally {
    hideLoading();
    btn.disabled = false; btn.textContent = '✨ 分析并优化 Prompt';
  }
}

async function applyManualImprovement() {
  const improved = document.getElementById('manualImprovedPrompt').value.trim();
  if (!improved) { toast('暂无改进内容', 'error'); return; }
  document.getElementById('roleSystemPrompt').value = improved;

  // 自动记录版本
  if (activeRoleId) {
    try {
      await API.post(`/api/role/library/${activeRoleId}/add-version`, {
        prompt: improved,
        change_desc: '手动测试迭代优化'
      });
      await loadVersionHistory(activeRoleId);
      toast('✅ 已应用改进 Prompt 并保存为新版本', 'success');
    } catch(e) {
      toast('✅ 已应用改进 Prompt（版本保存失败）', 'info');
    }
  } else {
    toast('✅ 已将改进 Prompt 应用到角色配置（未关联角色，版本未记录）', 'info');
  }
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function copyManualImprovedPrompt() {
  const text = document.getElementById('manualImprovedPrompt').value;
  if (!text) { toast('暂无内容', 'error'); return; }
  navigator.clipboard.writeText(text).then(() => toast('已复制到剪贴板', 'success'));
}

async function reTestManualImproved() {
  const improved = document.getElementById('manualImprovedPrompt').value.trim();
  if (!improved) { toast('暂无改进内容', 'error'); return; }
  // 应用到角色配置
  document.getElementById('roleSystemPrompt').value = improved;

  // 记录版本
  if (activeRoleId) {
    try {
      await API.post(`/api/role/library/${activeRoleId}/add-version`, {
        prompt: improved,
        change_desc: '手动测试重测优化'
      });
      await loadVersionHistory(activeRoleId);
    } catch(e) { /* 忽略 */ }
  }

  // 重置对话并重新测试
  resetQuickChat();
  toast('已应用改进 Prompt 并记录版本，正在重新发起对话...', 'info');
  await testRoleDialog();
}

// ═══════════════════════════════════════
// 基准测试 - Prompt 迭代优化
// ═══════════════════════════════════════

async function analyzeBenchmarkAndIterate() {
  if (!state.benchmarkResults?.evaluation) { toast('请先完成基准测试', 'error'); return; }

  const systemPrompt = benchmarkRole.system_prompt;
  if (!systemPrompt) { toast('未找到测试角色的 System Prompt', 'error'); return; }

  const ev = state.benchmarkResults.evaluation;
  const problems = [];

  // 从各个场景的评测中汇总问题
  if (ev.case_evaluations) {
    ev.case_evaluations.forEach(ce => {
      if (ce.problems) {
        ce.problems.forEach(p => problems.push(p));
      }
    });
  }

  if (!problems.length) {
    toast('✅ 基准测试未发现明显问题，Prompt 表现良好！', 'success');
    return;
  }

  showLoading('正在基于测试结果生成 Prompt 优化建议...');

  try {
    const iterR = await API.post('/api/multi-agent/iterate', {
      prompt: systemPrompt,
      problems: problems.slice(0, 10) // 最多取前10个问题
    });

    if (iterR.code === 0) {
      const improvement = iterR.data;
      renderBenchmarkIterate(improvement, systemPrompt, problems);
      document.getElementById('benchmarkIterateCard').style.display = 'block';
      toast('✅ Prompt 优化建议已生成', 'success');
    } else {
      toast('迭代优化失败: ' + (iterR.msg || ''), 'error');
    }
  } catch(e) {
    toast('分析失败: ' + e.message, 'error');
  } finally {
    hideLoading();
  }
}

function renderBenchmarkIterate(improvement, originalPrompt, problems) {
  // 渲染问题
  const problemsEl = document.getElementById('benchmarkProblems');
  problemsEl.innerHTML = `<div style="font-weight:700;font-size:13px;margin-bottom:8px;color:var(--danger)">⚠️ 汇总发现 ${problems.length} 个问题</div>` +
    problems.slice(0, 8).map(p => `<div class="problem-item">
      <span style="font-weight:600">[${p.type || '问题'}]</span> ${escHtml(p.description || '')}
      ${p.suggestion ? `<div style="margin-top:3px;color:var(--primary)">💡 ${escHtml(p.suggestion)}</div>` : ''}
    </div>`).join('') +
    (problems.length > 8 ? `<div style="font-size:11px;color:var(--text3);padding:4px 12px">...及其他 ${problems.length - 8} 个问题</div>` : '');

  // 渲染改动
  const changes = improvement.changes || [];
  document.getElementById('benchmarkChanges').innerHTML = changes.length
    ? `<div style="font-weight:700;font-size:13px;margin-bottom:8px;color:var(--primary)">🔧 建议修改 (${changes.length}处)</div>` +
      changes.map(c => `<div class="change-item">
        <div style="font-size:11px;color:var(--text3);margin-bottom:4px">❗ ${escHtml(c.problem||'')}</div>
        ${c.original ? `<div class="orig">原：${escHtml(c.original)}</div>` : ''}
        ${c.improved ? `<div class="improved">改：${escHtml(c.improved)}</div>` : ''}
        ${c.reason ? `<div style="font-size:11px;color:var(--text2);margin-top:3px">理由：${escHtml(c.reason)}</div>` : ''}
      </div>`).join('')
    : '';

  // 改进后的 Prompt
  document.getElementById('benchmarkImprovedPrompt').value = improvement.improved_prompt || originalPrompt;

  // 回归验证场景
  const regressions = improvement.regression_tests || [];
  if (regressions.length) {
    document.getElementById('benchmarkRegressionSection').style.display = 'block';
    document.getElementById('benchmarkRegressionTests').innerHTML = regressions
      .map(t => `<div style="padding:6px 10px;margin-bottom:4px;background:var(--surface2);border-radius:6px;font-size:12px">🔁 ${escHtml(t)}</div>`).join('');
  }
}

async function applyBenchmarkImprovement() {
  const improved = document.getElementById('benchmarkImprovedPrompt').value.trim();
  if (!improved) { toast('暂无改进内容', 'error'); return; }
  // 更新角色 System Prompt
  document.getElementById('roleSystemPrompt').value = improved;

  // 自动记录版本到当前基准测试选中的角色
  const roleId = benchmarkRole.id || activeRoleId;
  if (roleId) {
    try {
      await API.post(`/api/role/library/${roleId}/add-version`, {
        prompt: improved,
        change_desc: '基准测试迭代优化'
      });
      // 刷新基准测试的版本下拉
      const vr = await API.get(`/api/role/library/${roleId}/versions`);
      const verSelect = document.getElementById('benchmarkVersionSelect');
      verSelect.innerHTML = '<option value="">当前版本</option>';
      if (vr.code === 0 && vr.data.length > 1) {
        vr.data.forEach((v, i) => {
          const opt = document.createElement('option');
          opt.value = i;
          opt.textContent = `${v.version || ('v' + (i + 1))} - ${v.time || v.change_desc || ''}`;
          verSelect.appendChild(opt);
        });
      }
      // 刷新角色配置页的版本
      if (activeRoleId === roleId) await loadVersionHistory(activeRoleId);
      toast('✅ 已应用改进 Prompt 并保存为新版本', 'success');
    } catch(e) {
      toast('✅ 已应用改进 Prompt（版本保存失败）', 'info');
    }
  } else {
    toast('✅ 已将改进 Prompt 应用到角色配置', 'info');
  }
}

async function reRunBenchmarkWithImproved() {
  const improved = document.getElementById('benchmarkImprovedPrompt').value.trim();
  if (!improved) { toast('暂无改进内容', 'error'); return; }
  // 更新 benchmarkRole 的 prompt 并重新跑
  benchmarkRole.system_prompt = improved;
  document.getElementById('benchmarkRolePromptText').textContent = improved;

  // 记录版本
  const roleId = benchmarkRole.id || activeRoleId;
  if (roleId) {
    try {
      await API.post(`/api/role/library/${roleId}/add-version`, {
        prompt: improved,
        change_desc: '基准测试重测优化'
      });
    } catch(e) { /* 忽略版本保存失败 */ }
  }

  toast('已应用改进 Prompt 并记录版本，即将重新生成场景并测试...', 'info');
  await analyzeAndGenerateScenarios();
}

function copyBenchmarkImprovedPrompt() {
  const text = document.getElementById('benchmarkImprovedPrompt').value;
  if (!text) { toast('暂无内容', 'error'); return; }
  navigator.clipboard.writeText(text).then(() => toast('已复制到剪贴板', 'success'));
}

// ═══════════════════════════════════════
// RAG 多知识库操作
// ═══════════════════════════════════════

// 当前选中的知识库 ID
let currentKbId = null;

async function loadKbList() {
  const r = await API.get('/api/rag/kbs');
  if (r.code !== 0) return;

  const kbs = r.data || [];
  const list = document.getElementById('kbList');

  if (!kbs.length) {
    list.innerHTML = '<div class="empty-tip">暂无知识库，请创建</div>';
    return;
  }

  // 默认选中第一个
  if (!currentKbId || !kbs.find(k => k.kb_id === currentKbId)) {
    currentKbId = kbs[0].kb_id;
  }

  list.innerHTML = kbs.map(kb => `
    <div class="doc-item" style="cursor:pointer;${kb.kb_id === currentKbId ? 'border-color:var(--primary);background:var(--primary-light)' : ''}" onclick="selectKb('${kb.kb_id}')">
      <div>
        <div class="doc-name">${kb.kb_id === currentKbId ? '✓ ' : ''}${escHtml(kb.name)}</div>
        <div class="doc-meta">${kb.doc_count || 0} 篇文档 · 创建于 ${kb.created_at || ''}</div>
      </div>
      <div style="display:flex;gap:6px">
        <button class="btn-ghost-sm" onclick="event.stopPropagation();renameKb('${kb.kb_id}','${escHtml(kb.name)}')" title="重命名">✏️</button>
        <button class="btn-ghost-sm" onclick="event.stopPropagation();deleteKb('${kb.kb_id}','${escHtml(kb.name)}')" title="删除" style="color:var(--danger)">🗑</button>
      </div>
    </div>
  `).join('');

  // 更新当前知识库标签
  const currentKb = kbs.find(k => k.kb_id === currentKbId);
  const tag = document.getElementById('currentKbTag');
  if (tag && currentKb) tag.textContent = currentKb.name;

  // 更新所有知识库选择下拉框
  updateKbSelectors(kbs);
}

function updateKbSelectors(kbs) {
  // 更新所有页面中的知识库选择器（multi-agent 用 #maKbSelect，其他用 .kb-select class）
  const selectors = document.querySelectorAll('#maKbSelect, .kb-select');
  selectors.forEach(sel => {
    const currentVal = sel.value;
    // maKbSelect 默认"全部知识库"，其他选择器默认"不使用知识库"
    const defaultLabel = sel.id === 'maKbSelect' ? '全部知识库' : '不使用知识库';
    sel.innerHTML = `<option value="">${defaultLabel}</option>` +
      kbs.map(kb => `<option value="${kb.kb_id}"${kb.kb_id === currentVal ? ' selected' : ''}>${escHtml(kb.name)} (${kb.doc_count || 0}篇)</option>`).join('');
  });
}

function selectKb(kbId) {
  currentKbId = kbId;
  loadKbList();
  loadRagDocs();
}

async function createKb() {
  const nameInput = document.getElementById('newKbName');
  const name = nameInput.value.trim();
  if (!name) { toast('请输入知识库名称', 'error'); return; }

  const r = await API.post('/api/rag/kbs', { name });
  if (r.code === 0) {
    currentKbId = r.data.kb_id;
    nameInput.value = '';
    toast(`知识库「${name}」创建成功`, 'success');
    loadKbList();
    loadRagDocs();
  } else {
    toast(r.msg, 'error');
  }
}

async function deleteKb(kbId, name) {
  if (!confirm(`确定删除知识库「${name}」？此操作不可恢复！`)) return;
  const r = await API.delete(`/api/rag/kbs/${kbId}`);
  if (r.code === 0) {
    if (currentKbId === kbId) currentKbId = null;
    toast(`已删除「${name}」`, 'success');
    loadKbList();
    loadRagDocs();
  } else {
    toast(r.msg, 'error');
  }
}

async function renameKb(kbId, oldName) {
  const newName = prompt('请输入新名称：', oldName);
  if (!newName || newName.trim() === oldName) return;
  const r = await API.post(`/api/rag/kbs/${kbId}/rename`, { name: newName.trim() });
  if (r.code === 0) {
    toast('重命名成功', 'success');
    loadKbList();
  } else {
    toast(r.msg, 'error');
  }
}

async function uploadFile(input) {
const files = input.files;
if (!files.length) return;
if (!currentKbId) { toast('请先选择或创建知识库', 'error'); return; }

const docNameInput = document.getElementById('docNameInput');
const customName = docNameInput ? docNameInput.value.trim() : '';

for (const file of files) {
showLoading('上传中: ' + file.name);
const fd = new FormData();
fd.append('file', file);
fd.append('kb_id', currentKbId);
// 自定义文档名称：如果用户填写了则使用自定义名，否则后端默认用文件名
if (customName) {
fd.append('doc_name', customName);
}
const r = await API.upload('/api/rag/upload', fd);
hideLoading();
if (r.code === 0) {
toast('✓ ' + (customName || file.name) + ' (切片:' + r.data.chunks + ', 字符:' + r.data.chars + ')', 'success');
loadRagDocs();
loadKbList();  // 刷新文档数
} else {
toast('✕ ' + file.name + ': ' + r.msg, 'error');
}
}
// 上传完成后清空输入
input.value = '';
if (docNameInput) docNameInput.value = '';
}

async function loadRagDocs() {
  if (!currentKbId) return;
  const r = await API.get('/api/rag/docs?kb_id=' + currentKbId);
  if (r.code === 0) {
    const list = document.getElementById('docList');
    list.innerHTML = r.data.length ? r.data.map(d => `<div class="doc-item">
      <span>📄 ${escHtml(d.filename || d.doc_id)}</span>
      <span style="color:var(--text3);font-size:11px">${d.chunk_count || 0} 切片 · ${d.char_count || 0} 字符</span>
    </div>`).join('') : '<div class="empty-tip">暂无文档，请上传</div>';
  }
}

async function testRagSearch() {
  const query = document.getElementById('ragQuery').value.trim();
  if (!query) { toast('请输入检索词', 'error'); return; }

  showLoading('检索中...');
  const r = await API.post('/api/rag/search', { query, kb_id: currentKbId });
  hideLoading();

  if (r.code === 0) {
    const resultEl = document.getElementById('ragResult');
    resultEl.style.display = 'block';
    resultEl.innerHTML = '<div style="font-size:12px;line-height:1.8;white-space:pre-wrap">' + escHtml(r.data.context || '未找到相关内容') + '</div>';
  } else {
    toast(r.msg, 'error');
  }
}

async function clearRag() {
  if (!currentKbId) { toast('请先选择知识库', 'error'); return; }
  if (!confirm('确定清空当前知识库的所有文档？')) return;
  const r = await API.post('/api/rag/clear', { kb_id: currentKbId });
  if (r.code === 0) { toast('知识库已清空', 'success'); loadRagDocs(); loadKbList(); }
}

// ===========================================
// 基准测试 - 角色选择
// ===========================================

// 当前基准测试选中的角色信息
let benchmarkRole = { id: null, system_prompt: null, name: null };

async function loadBenchmarkRoles() {
  const r = await API.get('/api/role/library');
  if (r.code !== 0) { toast('获取角色库失败', 'error'); return; }

  const select = document.getElementById('benchmarkRoleSelect');
  select.innerHTML = '<option value="">-- 请选择角色 --</option>';
  r.data.forEach(role => {
    const opt = document.createElement('option');
    opt.value = role.id;
    opt.textContent = role.name + (role.domain ? ` (${role.domain})` : '');
    select.appendChild(opt);
  });
}

async function onBenchmarkRoleChange() {
  const roleId = document.getElementById('benchmarkRoleSelect').value;
  if (!roleId) {
    benchmarkRole = { id: null, system_prompt: null, name: null };
    document.getElementById('benchmarkRolePreview').style.display = 'none';
    document.getElementById('benchmarkVersionSelect').innerHTML = '<option value="">当前版本</option>';
    return;
  }

  const r = await API.get('/api/role/library/' + roleId);
  if (r.code !== 0) { toast('获取角色失败', 'error'); return; }

  const role = r.data;
  benchmarkRole = { id: role.id, system_prompt: role.system_prompt, name: role.name };

  // 显示预览
  document.getElementById('benchmarkRolePreview').style.display = 'block';
  document.getElementById('benchmarkRolePromptText').textContent = role.system_prompt || '（无 Prompt）';
  document.getElementById('benchmarkRoleName').textContent = role.name;
  document.getElementById('benchmarkRoleDomain').textContent = role.domain ? `· ${role.domain}` : '';

  // 加载版本历史
  const vr = await API.get(`/api/role/library/${roleId}/versions`);
  const verSelect = document.getElementById('benchmarkVersionSelect');
  verSelect.innerHTML = '<option value="">当前版本</option>';
  if (vr.code === 0 && vr.data.length > 1) {
    vr.data.forEach((v, i) => {
      const opt = document.createElement('option');
      opt.value = i;
      opt.textContent = `${v.version || ('v' + (i + 1))} - ${v.time || v.change_desc || ''}`;
      verSelect.appendChild(opt);
    });
  }
}

async function onBenchmarkVersionChange() {
  const roleId = document.getElementById('benchmarkRoleSelect').value;
  const versionIdx = document.getElementById('benchmarkVersionSelect').value;
  if (!roleId || versionIdx === '') return;

  const r = await API.get(`/api/role/library/${roleId}/versions`);
  if (r.code === 0 && r.data[versionIdx]) {
    const v = r.data[versionIdx];
    benchmarkRole.system_prompt = v.prompt || benchmarkRole.system_prompt;
    document.getElementById('benchmarkRolePromptText').textContent = benchmarkRole.system_prompt;
    toast(`已切换到 ${v.version || ('版本 ' + (parseInt(versionIdx) + 1))}`, 'info');
  }
}

// ===========================================
// 基准测试（状态机驱动 + 6步方法论）
// ===========================================
function setProgress(pct, label) {
  var wrap = document.getElementById('benchmarkProgress');
  var fill = document.getElementById('benchmarkProgressFill');
  var pctEl = document.getElementById('benchmarkProgressPct');
  var lblEl = document.getElementById('benchmarkProgressLabel');
  if (wrap) wrap.style.display = 'block';
  if (fill) fill.style.width = pct + '%';
  if (pctEl) pctEl.textContent = pct + '%';
  if (lblEl) lblEl.textContent = label || '处理中...';
}

function hideProgress() {
  var wrap = document.getElementById('benchmarkProgress');
  if (wrap) wrap.style.display = 'none';
}

async function analyzeAndGenerateScenarios() {
  if (!benchmarkRole.id) {
    toast('请先在上方选择要测试的角色', 'warning');
    document.getElementById('benchmarkRoleSelect').focus();
    return;
  }

  // 前置检查：确保 API 已连接
  try {
    var configCheck = await API.get('/api/config/llm');
    if (!configCheck.data || !configCheck.data.connected) {
      toast('请先在「系统配置」中填写并连接 API Key', 'warning');
      return;
    }
  } catch (e) {
    toast('无法连接服务器，请确认后端已启动', 'error');
    return;
  }

  var btn = document.getElementById('btnAnalyzeGen');
  if (btn) { btn.disabled = true; btn.textContent = '⏳ 分析中...'; }

  // 重置状态
  state.scenarios = [];
  state.benchmarkChapters = null;
  state.benchmarkAnalysis = null;
  document.getElementById('runAllBtn').disabled = true;
  document.getElementById('scenarioList').innerHTML = '<div class="empty-tip">⏳ 正在分析 Prompt 结构...</div>';
  document.getElementById('benchmarkResult').innerHTML = '<div class="empty-tip">等待测试完成...</div>';
  document.getElementById('benchmarkResultCard').style.display = 'none';
  document.getElementById('benchmarkSelectCard').style.display = 'none';

  // 步骤1：状态机分析
  setProgress(10, '正在解析 Prompt 为状态机...');
  let analyzeResult;
  try {
    analyzeResult = await API.post('/api/benchmark/analyze', { role_id: benchmarkRole.id, system_prompt: benchmarkRole.system_prompt });
  } catch (e) {
    hideProgress();
    if (btn) { btn.disabled = false; btn.textContent = '🎯 一键分析并生成场景'; }
    toast('状态机分析失败：' + e.message, 'error');
    document.getElementById('scenarioList').innerHTML = '<div class="empty-tip">分析失败，请重试</div>';
    return;
  }
  if (analyzeResult.code !== 0) {
    hideProgress();
    if (btn) { btn.disabled = false; btn.textContent = '🎯 一键分析并生成场景'; }
    toast('状态机分析失败：' + analyzeResult.msg, 'error');
    document.getElementById('scenarioList').innerHTML = '<div class="empty-tip">分析失败：' + escHtml(analyzeResult.msg) + '</div>';
    return;
  }
  state.benchmarkAnalysis = analyzeResult.data;
  setProgress(50, '状态机分析完成，正在穷举生成用例...');
  showStateMachineAnalysis(state.benchmarkAnalysis);

  // 检查分析结果是否为空（可能是API限流导致）
  var sm = (state.benchmarkAnalysis || {}).state_machine || {};
  var summary = (state.benchmarkAnalysis || {}).summary || {};
  var hasContent = (sm.main_flow_states && sm.main_flow_states.length > 0) ||
                   (sm.interrupt_rules && sm.interrupt_rules.length > 0) ||
                   summary.total_main_flow_branches > 0;
  if (!hasContent) {
    toast('⚠️ 状态机分析结果为空。可能原因：1)API限流(429) 2)系统Prompt过短无法分析。请检查后重试。', 'warning');
  }

  // 步骤2：生成测试用例（间隔确保避免连续触发限流）
  setProgress(55, '等待 API 冷却（10秒）后生成用例...');
  await new Promise(function(resolve) { setTimeout(resolve, 10000); });
  
  const estCases = (state.benchmarkAnalysis.summary || {}).estimated_cases || '?';
  setProgress(55, '正在按状态机穷举生成测试用例（预计 ' + estCases + ' 个）...');
  let scenResult;
  // 最多尝试2次（后端已处理429重试，前端短间隔重试）
  for (var genAttempt = 0; genAttempt < 2; genAttempt++) {
    try {
      scenResult = await API.post('/api/benchmark/generate-scenarios', { role_id: benchmarkRole.id, system_prompt: benchmarkRole.system_prompt });
      if (scenResult.code !== 0 && genAttempt === 0) {
        setProgress(55, '首次失败，等待10秒后重试...');
        await new Promise(function(resolve) { setTimeout(resolve, 10000); });
        continue;
      }
      break;
    } catch (e) {
      if (genAttempt === 0) {
        setProgress(55, '生成异常，等待10秒后重试...');
        await new Promise(function(resolve) { setTimeout(resolve, 10000); });
        continue;
      }
      hideProgress();
      if (btn) { btn.disabled = false; btn.textContent = '🎯 一键分析并生成场景'; }
      toast('用例生成失败：' + e.message, 'error');
      document.getElementById('scenarioList').innerHTML = '<div class="empty-tip">用例生成失败，请重试</div>';
      // 仍然显示结果卡片，让用户看到状态
      document.getElementById('benchmarkSelectCard').style.display = 'block';
      document.getElementById('benchmarkResultCard').style.display = 'block';
      document.getElementById('benchmarkResult').innerHTML = '<div class="empty-tip">❌ 用例生成失败：' + escHtml(e.message) + '</div>';
      return;
    }
  }
  if (!scenResult || scenResult.code !== 0) {
    hideProgress();
    if (btn) { btn.disabled = false; btn.textContent = '🎯 一键分析并生成场景'; }
    var errMsg = scenResult ? scenResult.msg : '未知错误';
    toast('用例生成失败：' + errMsg, 'error');
    document.getElementById('scenarioList').innerHTML = '<div class="empty-tip">用例生成失败：' + escHtml(errMsg) + '</div>';
    // 仍然显示结果卡片，让用户看到状态
    document.getElementById('benchmarkSelectCard').style.display = 'block';
    document.getElementById('benchmarkResultCard').style.display = 'block';
    document.getElementById('benchmarkResult').innerHTML = '<div class="empty-tip">❌ 用例生成失败：' + escHtml(errMsg) + '</div>';
    return;
  }
  setProgress(100, '用例生成完成');
  setTimeout(function() { hideProgress(); }, 800);

  if (btn) { btn.disabled = false; btn.textContent = '🎯 一键分析并生成场景'; }

  if (scenResult.code === 0 && scenResult.data.chapters && scenResult.data.total_cases > 0) {
    state.scenarios = [];
    var flatIdx = 0;
    (scenResult.data.chapters || []).forEach(function(ch) {
      (ch.cases || []).forEach(function(c) {
        c._flatIdx = flatIdx++;
        c._selected = true;
        state.scenarios.push(c);
      });
    });
    state.benchmarkChapters = scenResult.data.chapters;
    if (scenResult.data.analysis) state.benchmarkAnalysis = scenResult.data.analysis;
    renderConversationScripts(scenResult.data.chapters, scenResult.data.total_cases, scenResult.data.role_name);
    document.getElementById('benchmarkSelectCard').style.display = 'block';
    document.getElementById('runAllBtn').disabled = false;
    toast('已穷举生成 ' + scenResult.data.total_cases + ' 个测试用例（' + scenResult.data.chapters.length + ' 个章节）', 'success');
  } else {
    toast(scenResult.msg || '用例生成失败', 'error');
    document.getElementById('scenarioList').innerHTML = '<div class="empty-tip">用例生成失败</div>';
    // 失败时也显示卡片，避免用户困惑
    document.getElementById('benchmarkSelectCard').style.display = 'block';
    document.getElementById('benchmarkResultCard').style.display = 'block';
    document.getElementById('benchmarkResult').innerHTML = '<div class="empty-tip">❌ ' + escHtml(scenResult.msg || '用例生成失败，请检查 API Key 或稍后重试') + '</div>';
  }
}

function showStateMachineAnalysis(analysis) {
  var container = document.getElementById('benchmarkAnalysis');
  if (!container) return;
  container.style.display = 'block';

  var sm = analysis.state_machine || {};
  var summary = analysis.summary || {};
  var conflicts = analysis.logic_conflicts || [];
  var falsePos = analysis.false_positive_risks || [];
  var regression = analysis.regression_focus || [];

  // 统计数字卡片
  var statsHtml = '';
  if (summary.total_main_flow_branches > 0) {
    statsHtml = '<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:12px">' +
      '<div style="background:#fff;padding:10px;border-radius:6px;text-align:center;border:1px solid var(--border)">' +
        '<div style="font-size:20px;font-weight:900;color:var(--primary)">' + summary.total_main_flow_branches + '</div>' +
        '<div style="font-size:11px;color:var(--text3)">主干分支</div></div>' +
      '<div style="background:#fff;padding:10px;border-radius:6px;text-align:center;border:1px solid var(--border)">' +
        '<div style="font-size:20px;font-weight:900;color:var(--danger)">' + summary.total_interrupt_rules + '</div>' +
        '<div style="font-size:11px;color:var(--text3)">拦截规则</div></div>' +
      '<div style="background:#fff;padding:10px;border-radius:6px;text-align:center;border:1px solid var(--border)">' +
        '<div style="font-size:20px;font-weight:900;color:var(--warning)">' + summary.total_unique_trigger_words + '</div>' +
        '<div style="font-size:11px;color:var(--text3)">触发词</div></div>' +
      '<div style="background:#fff;padding:10px;border-radius:6px;text-align:center;border:1px solid var(--border)">' +
        '<div style="font-size:20px;font-weight:900;color:var(--success)">' + summary.estimated_cases + '</div>' +
        '<div style="font-size:11px;color:var(--text3)">预估用例</div></div></div>';
  }

  // 主干流程（默认折叠）
  var statesHtml = '';
  if (sm.main_flow_states && sm.main_flow_states.length > 0) {
    statesHtml = '<div style="margin-bottom:10px">' +
      '<div class="analysis-toggle" style="font-weight:700;font-size:12px;margin-bottom:6px;color:var(--primary);cursor:pointer">' +
        '<span>▾</span> 主干流程 (' + sm.main_flow_states.length + ')</div>' +
      '<div style="display:flex;flex-direction:column;gap:5px">';
    sm.main_flow_states.forEach(function(s) {
      var branches = (s.branches || []).map(function(b) {
        return '<span style="background:var(--surface2);padding:1px 6px;border-radius:4px;font-size:10px">→ ' + escHtml(b.trigger_condition) + '</span>';
      }).join(' ');
      statesHtml += '<div style="display:flex;align-items:flex-start;gap:6px;padding:6px 8px;background:#fff;border-radius:5px;border-left:2px solid var(--primary)">' +
        '<span style="font-weight:600;font-size:11px;white-space:nowrap;color:var(--primary)">' + escHtml(s.name) + '</span>' +
        '<div style="font-size:11px;color:var(--text2);line-height:1.6;flex:1">' +
          '<div>' + escHtml(s.description) + '</div>' +
          '<div style="margin-top:2px">' + (branches || '<span style="color:var(--text3)">无分支</span>') + '</div></div></div>';
    });
    statesHtml += '</div></div>';
  }

  // 拦截规则（默认折叠）
  var intHtml = '';
  if (sm.interrupt_rules && sm.interrupt_rules.length > 0) {
    intHtml = '<div style="margin-bottom:10px">' +
      '<div class="analysis-toggle" style="font-weight:700;font-size:12px;margin-bottom:6px;color:var(--danger);cursor:pointer">' +
        '<span>▾</span> 拦截规则 (' + sm.interrupt_rules.length + ')</div>' +
      '<div style="display:flex;flex-direction:column;gap:5px">';
    sm.interrupt_rules.forEach(function(r) {
      var words = (r.trigger_words || []).map(function(w) {
        return '<code style="background:var(--danger);color:#fff;padding:1px 5px;border-radius:3px;font-size:10px;margin:0 1px">' + escHtml(w) + '</code>';
      }).join('');
      intHtml += '<div style="padding:6px 8px;background:#fff;border-radius:5px;border-left:2px solid var(--danger)">' +
        '<div style="font-weight:600;font-size:11px;margin-bottom:2px">' + escHtml(r.rule_name) + '</div>' +
        '<div style="font-size:11px;color:var(--text2);margin-bottom:2px">' + escHtml(r.trigger_condition) + '</div>' +
        '<div>' + words + '</div></div>';
    });
    intHtml += '</div></div>';
  }

  // 风险汇总
  var allRisks = [];
  conflicts.forEach(function(c) { allRisks.push({icon:'⚠️', label:'逻辑冲突', text:c.description, color:'var(--warning)'}); });
  (sm.deadlock_risks || []).forEach(function(d) { allRisks.push({icon:'🔁', label:'卡死风险', text:d.scenario||d.description, color:'var(--warning)'}); });
  falsePos.forEach(function(f) { allRisks.push({icon:'🎯', label:'误判风险', text:'"' + escHtml(f.normal_expression) + '" → ' + escHtml(f.risk_of_misjudgment), color:'var(--warning)'}); });
  regression.forEach(function(r) { allRisks.push({icon:'🔁', label:'回归重点', text:escHtml(r.area) + '（' + escHtml(r.reason) + '）', color:'var(--danger)'}); });

  var riskHtml = '';
  if (allRisks.length > 0) {
    riskHtml = '<div style="margin-bottom:10px">' +
      '<div class="analysis-toggle" style="font-weight:700;font-size:12px;margin-bottom:6px;color:var(--warning);cursor:pointer">' +
        '<span>▾</span> 风险与回归 (' + allRisks.length + ')</div>' +
      '<div style="display:flex;flex-direction:column;gap:3px">';
    allRisks.forEach(function(r) {
      riskHtml += '<div style="font-size:11px;color:var(--text2);padding:3px 8px;border-left:2px solid ' + r.color + '">' +
        r.icon + ' <strong>' + escHtml(r.label) + '</strong>：' + escHtml(r.text) + '</div>';
    });
    riskHtml += '</div></div>';
  }

  container.innerHTML = '<div style="background:var(--surface);border:1px solid var(--border);padding:14px 16px;border-radius:var(--radius);margin-bottom:12px">' +
    '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">' +
      '<div style="font-weight:700;font-size:14px;color:var(--primary)">📊 状态机分析结果</div>' +
      '<button class="btn-ghost-sm analysis-collapse-btn" style="font-size:11px">收起</button>' +
    '</div>' +
    '<div class="analysis-body">' + statsHtml + statesHtml + intHtml + riskHtml + '</div>' +
    '</div>';

  // 绑定收起/展开按钮事件
  var collapseBtn = container.querySelector('.analysis-collapse-btn');
  var analysisBody = container.querySelector('.analysis-body');
  if (collapseBtn && analysisBody) {
    collapseBtn.addEventListener('click', function() {
      if (analysisBody.style.display === 'none') {
        analysisBody.style.display = 'block';
        collapseBtn.textContent = '收起';
      } else {
        analysisBody.style.display = 'none';
        collapseBtn.textContent = '展开';
      }
    });
  }

  // 绑定折叠事件
  container.querySelectorAll('.analysis-toggle').forEach(function(el) {
    el.addEventListener('click', function() {
      var body = this.nextElementSibling;
      var arrow = this.querySelector('span');
      if (body.style.display === 'none') {
        body.style.display = 'block';
        arrow.textContent = '▾';
      } else {
        body.style.display = 'none';
        arrow.textContent = '▸';
      }
    });
  });
}

// ── 中国数字映射 ──
var CN_NUM = ['零', '一', '二', '三', '四', '五', '六', '七', '八', '九', '十'];

function renderConversationScripts(chapters, totalCases, roleName) {
  var container = document.getElementById('scenarioList');
  if (!container) return;

  if (!chapters || chapters.length === 0) {
    container.innerHTML = '<div class="empty-tip">暂无用例，请先生成</div>';
    return;
  }

  var diffMap = { easy: '简单', medium: '中等', hard: '困难' };
  var diffColor = { easy: '#10b981', medium: '#f59e0b', hard: '#ef4444' };
  var chapterColors = [
    'var(--primary)', '#8b5cf6', '#f59e0b', '#ef4444',
    '#10b981', '#06b6d4', '#ec4899'
  ];

  var html = '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;padding-bottom:10px;border-bottom:1px solid var(--border)">' +
    '<div style="font-size:13px;color:var(--text2)">' +
      '<strong style="color:var(--text)">' + escHtml(roleName || '') + '</strong> ' +
      '共 <strong style="color:var(--primary)">' + totalCases + '</strong> 个用例 · ' + chapters.length + ' 个章节' +
    '</div>' +
    '<div style="display:flex;gap:8px;align-items:center">' +
      '<label style="font-size:12px;color:var(--text2);cursor:pointer;display:flex;align-items:center;gap:4px">' +
        '<input type="checkbox" id="selectAllScenarios" checked onchange="toggleSelectAll(this.checked)"> 全选' +
      '</label>' +
      '<span style="font-size:11px;color:var(--text3)" id="selectedCount">' + totalCases + '/' + totalCases + '</span>' +
    '</div>' +
  '</div>';

  chapters.forEach(function(ch, chi) {
    var chColor = chapterColors[chi % chapterColors.length];
    var cnIdx = CN_NUM[ch.index] || ch.index || (chi + 1);

    html += '<div class="chapter-block" style="margin-bottom:16px">' +
      '<div class="chapter-header" style="display:flex;align-items:center;gap:10px;margin-bottom:10px;padding:8px 12px;background:var(--surface2);border-radius:8px;border-left:3px solid ' + chColor + ';cursor:pointer" onclick="toggleChapter(this)">' +
        '<span style="font-size:12px;transition:transform .2s" class="ch-toggle">▼</span>' +
        '<span style="background:' + chColor + ';color:#fff;border-radius:50%;width:24px;height:24px;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:12px;flex-shrink:0">' + cnIdx + '</span>' +
        '<div style="flex:1;min-width:0">' +
          '<div style="font-weight:700;font-size:14px;color:var(--text)">' + escHtml(ch.title || ch.name || '') + '</div>' +
          (ch.description ? '<div style="font-size:11px;color:var(--text3);margin-top:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">' + escHtml(ch.description) + '</div>' : '') +
        '</div>' +
        '<span style="font-size:11px;color:var(--text3);white-space:nowrap;flex-shrink:0">' + (ch.cases || []).length + ' 个用例</span>' +
      '</div>' +
      '<div class="chapter-body" style="display:block">';

    (ch.cases || []).forEach(function(cs, ci) {
      var diffLabel = diffMap[cs.difficulty] || '中等';
      var dc = diffColor[cs.difficulty] || '#94a3b8';
      var caseId = cs.case_id || (ch.index + '.' + (ci + 1));
      var flatIdx = cs._flatIdx;

      html += '<div class="script-case" id="scenario-' + flatIdx + '" style="background:#fff;border:1px solid var(--border);border-radius:10px;margin-bottom:12px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,.04)">';

      // ── 用例标题行（可点击折叠） ──
      html += '<div style="display:flex;align-items:center;gap:8px;padding:10px 14px;background:linear-gradient(135deg,#fafbfc,#f5f7fa);border-bottom:1px solid var(--border);cursor:pointer" onclick="toggleCase(this)">' +
        '<input type="checkbox" class="case-checkbox" data-idx="' + flatIdx + '" checked onclick="event.stopPropagation();updateSelectedCount()">' +
        '<span style="background:' + chColor + ';color:#fff;padding:2px 8px;border-radius:4px;font-weight:700;font-size:11px;font-family:monospace;flex-shrink:0">' + caseId + '</span>' +
        '<span style="font-weight:600;font-size:13px;color:var(--text);flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">' + escHtml(cs.case_title || cs.name || '') + '</span>' +
        '<span style="font-size:10px;padding:2px 8px;border-radius:10px;background:' + dc + '20;color:' + dc + ';font-weight:600;flex-shrink:0">' + diffLabel + '</span>' +
        '<button class="btn-ghost-sm" style="font-size:10px;padding:2px 8px;flex-shrink:0" onclick="event.stopPropagation();runSingleBenchmark(' + flatIdx + ')">▶ 单测</button>' +
        '<span style="font-size:11px;color:var(--text3);flex-shrink:0;transition:transform .2s" class="case-toggle">▸</span>' +
      '</div>';

      // ── 用例详情（展开状态，测试前只显示验证信息，测试后注入对话） ──
      html += '<div class="case-body" style="padding:0;display:block">';

      // ── 验证标准 & 预期命中 ──
      var evalCriteria = cs.evaluation_criteria || [];
      var hasMetaInfo = cs.target_rule || cs.objective || cs.verification_point || cs.expected_behavior || evalCriteria.length > 0;
      if (hasMetaInfo) {
        html += '<div style="padding:10px 14px;border-bottom:1px solid #f0f0f0;display:flex;flex-direction:column;gap:6px">';
        // 目标/目的
        if (cs.objective || cs.target_rule) {
          html += '<div style="font-size:12px;padding:6px 10px;background:#eff6ff;border-left:3px solid #3b82f6;border-radius:0 6px 6px 0;line-height:1.5">' +
            '<span style="color:#3b82f6;font-weight:700;font-size:11px">🎯 测试目标</span><br>' +
            '<span style="color:#1e40af">' + escHtml(cs.objective || cs.target_rule) + '</span></div>';
        }
        // 预期行为
        if (cs.expected_behavior) {
          html += '<div style="font-size:12px;padding:6px 10px;background:#f0fdf4;border-left:3px solid #10b981;border-radius:0 6px 6px 0;line-height:1.5">' +
            '<span style="color:#10b981;font-weight:700;font-size:11px">✅ AI 预期命中</span><br>' +
            '<span style="color:#065f46">' + escHtml(cs.expected_behavior) + '</span></div>';
        }
        // 验证点
        if (cs.verification_point) {
          html += '<div style="font-size:12px;padding:6px 10px;background:#faf5ff;border-left:3px solid #8b5cf6;border-radius:0 6px 6px 0;line-height:1.5">' +
            '<span style="color:#8b5cf6;font-weight:700;font-size:11px">🔍 验证点</span><br>' +
            '<span style="color:#5b21b6">' + escHtml(cs.verification_point) + '</span></div>';
        }
        // 评估标准
        if (evalCriteria.length > 0) {
          html += '<div style="font-size:11px;padding:6px 10px;background:#fff7ed;border-left:3px solid #f97316;border-radius:0 6px 6px 0;line-height:1.6">' +
            '<span style="color:#f97316;font-weight:700;font-size:11px">📋 评估标准</span><br>';
          evalCriteria.forEach(function(c, ci) {
            html += '<span style="color:#9a3412;display:inline-block;margin-right:8px">' + (ci+1) + '. ' + escHtml(c) + '</span>';
          });
          html += '</div>';
        }
        // 失败行为
        if (cs.fail_behavior) {
          html += '<div style="font-size:11px;padding:5px 10px;background:#fef2f2;border-left:3px solid #ef4444;border-radius:0 6px 6px 0;line-height:1.5">' +
            '<span style="color:#ef4444;font-weight:700">❌ 失败行为：</span>' + escHtml(cs.fail_behavior) + '</div>';
        }
        html += '</div>';
      }

      // ── 对话结果区（测试后注入，初始隐藏） ──
      html += '<div class="case-result" id="result-' + flatIdx + '" style="display:none;margin:0;padding:12px 14px;background:linear-gradient(to bottom,#f8fafc,#fff);border-bottom:1px solid #f0f0f0"></div>';

      // ── 变体触发词 ──
      if (cs.variants && cs.variants.length > 0) {
        var varTags = '';
        if (Array.isArray(cs.variants)) {
          cs.variants.forEach(function(v) { varTags += '<code style="background:#fef3c7;padding:2px 7px;border-radius:4px;margin:0 3px;font-size:10px;border:1px solid #fde68a">' + escHtml(v) + '</code>'; });
        } else if (typeof cs.variants === 'string') {
          varTags = '<code style="background:#fef3c7;padding:2px 7px;border-radius:4px;font-size:10px;border:1px solid #fde68a">' + escHtml(cs.variants) + '</code>';
        }
        html += '<div style="font-size:11px;color:var(--text3);padding:8px 14px;border-bottom:1px solid #f0f0f0">' +
          '💡 变体触发词：' + varTags + '</div>';
      }

      // ── 备注 ──
      if (cs.notes) {
        html += '<div style="font-size:11px;color:var(--text3);padding:8px 14px">📝 ' + escHtml(cs.notes) + '</div>';
      }

      html += '</div>'; // case-body
      html += '</div>'; // script-case
    });

    html += '</div></div>'; // chapter-body + chapter-block
  });

  container.innerHTML = html;
  container.style.maxHeight = 'none';
  container.style.overflow = 'visible';
}

function toggleChapter(header) {
  var body = header.nextElementSibling;
  var arrow = header.querySelector('.ch-toggle');
  if (body.style.display === 'none') {
    body.style.display = 'block';
    arrow.style.transform = 'rotate(0deg)';
  } else {
    body.style.display = 'none';
    arrow.style.transform = 'rotate(-90deg)';
  }
}

function toggleCase(header) {
  var body = header.nextElementSibling;
  var arrow = header.querySelector('.case-toggle');
  if (body.style.display === 'none') {
    body.style.display = 'block';
    arrow.textContent = '▾';
  } else {
    body.style.display = 'none';
    arrow.textContent = '▸';
  }
}

function toggleSelectAll(checked) {
  document.querySelectorAll('.case-checkbox').forEach(function(cb) {
    cb.checked = checked;
    var idx = parseInt(cb.dataset.idx);
    if (state.scenarios[idx]) state.scenarios[idx]._selected = checked;
  });
  updateSelectedCount();
}

function updateSelectedCount() {
  var checkboxes = document.querySelectorAll('.case-checkbox');
  var selected = 0;
  checkboxes.forEach(function(cb) {
    var idx = parseInt(cb.dataset.idx);
    if (state.scenarios[idx]) state.scenarios[idx]._selected = cb.checked;
    if (cb.checked) selected++;
  });
  var total = checkboxes.length;
  var el = document.getElementById('selectedCount');
  if (el) el.textContent = selected + '/' + total;
  // 同步全选框
  var selectAll = document.getElementById('selectAllScenarios');
  if (selectAll) {
    selectAll.checked = selected === total;
    selectAll.indeterminate = selected > 0 && selected < total;
  }
}

// ── 旧函数兼容（保留，但不再使用） ──
function renderStructuredCaseList(cases) {
  // 委托给新函数（如果传的是新的 chapters 格式）
  if (cases && cases.length > 0 && cases[0].cases) {
    var total = 0;
    cases.forEach(function(ch) { total += (ch.cases || []).length; });
    renderConversationScripts(cases, total, '');
    return;
  }
  var container = document.getElementById('scenarioList');
  if (!container) return;
  if (!cases || cases.length === 0) {
    container.innerHTML = '<div class="empty-tip">暂无用例，请先生成</div>';
    return;
  }
  // 旧格式兜底：包装成单章节
  renderConversationScripts([{ index: 1, title: '测试用例列表', cases: cases }], cases.length, '');
}

async function runSingleBenchmark(idx) {
  if (idx < 0 || idx >= state.scenarios.length) return;
  const sc = state.scenarios[idx];
  
  showLoading('正在执行测试：用例 ' + (sc.case_id || (idx + 1)) + ' ' + (sc.case_title || '') + '...');
  
  const r = await API.post('/api/benchmark/run', {
    scenario: sc,
    turns: (sc.dialogue ? sc.dialogue.length : 5)
  });
  
  hideLoading();
  
  if (r.code === 0) {
    toast('✅ 用例 ' + (sc.case_id || (idx + 1)) + ' 测试完成', 'success');
    // 注入对话结果到用例卡片内
    renderCaseDialog(r.data, idx, benchmarkRole.name);
    const card = document.getElementById('scenario-' + idx);
    if (card) {
      card.style.borderColor = 'var(--success)';
      card.style.background = '#f0fdf4';
    }
  } else {
    toast(r.msg, 'error');
  }
}

function setTestProgress(pct, label) {
  var wrap = document.getElementById('benchmarkTestProgress');
  var fill = document.getElementById('benchmarkTestProgressFill');
  var pctEl = document.getElementById('benchmarkTestProgressPct');
  var lblEl = document.getElementById('benchmarkTestProgressLabel');
  if (wrap) wrap.style.display = 'block';
  if (fill) fill.style.width = pct + '%';
  if (pctEl) pctEl.textContent = pct + '%';
  if (lblEl) lblEl.textContent = label || '测试中...';
}

function hideTestProgress() {
  var wrap = document.getElementById('benchmarkTestProgress');
  if (wrap) wrap.style.display = 'none';
}

async function runAllBenchmarkQuick() {
  if (!state.scenarios.length) { toast('请先生成测试场景', 'error'); return; }

  // 一键全选
  state.scenarios.forEach(function(s) { s._selected = true; });
  document.querySelectorAll('.case-checkbox').forEach(function(cb) { cb.checked = true; });
  var selectAll = document.getElementById('selectAllScenarios');
  if (selectAll) selectAll.checked = true;
  updateSelectedCount();

  // 直接运行
  await runAllBenchmark();
}

async function runAllBenchmark() {
  if (!state.scenarios.length) { toast('请先生成测试场景', 'error'); return; }

  // 只运行选中的场景
  var selectedScenarios = state.scenarios.filter(function(s) { return s._selected !== false; });
  if (!selectedScenarios.length) { toast('请至少选择一个测试用例', 'warning'); return; }

  // 重置结果区域
  document.getElementById('benchmarkResultCard').style.display = 'none';
  // 清除旧的对话结果
  document.querySelectorAll('.case-result').forEach(function(el) { el.style.display = 'none'; el.innerHTML = ''; });
  document.querySelectorAll('.script-case').forEach(function(el) { el.style.borderColor = 'var(--border)'; el.style.background = '#fff'; });
  hideTestProgress();

  // 禁用按钮
  var btnRun = document.getElementById('runAllBtn');
  var btnQuick = document.getElementById('btnQuickTest');
  if (btnRun) { btnRun.disabled = true; btnRun.textContent = '⏳ 测试中...'; }
  if (btnQuick) { btnQuick.disabled = true; btnQuick.textContent = '⏳ 测试中...'; }

  setTestProgress(10, '正在执行 ' + selectedScenarios.length + ' 个用例的基准测试...');

  const benchmarkKbId = document.getElementById('benchmarkKbSelect')?.value || '';
  const r = await API.post('/api/benchmark/run-all', {
    scenarios: selectedScenarios,
    kb_id: benchmarkKbId
  });

  setTestProgress(100, '测试完成');
  setTimeout(function() { hideTestProgress(); }, 800);

  if (btnRun) { btnRun.disabled = false; btnRun.textContent = '▶ 执行选中测试'; }
  if (btnQuick) { btnQuick.disabled = false; btnQuick.textContent = '⚡ 一键测试'; }

  if (r.code === 0) {
    state.benchmarkResults = r.data;

    // 对话结果注入到每个用例卡片内
    injectCaseDialogs(r.data.dialogs, benchmarkRole.name);

    // 显示评测结果
    renderBenchmarkResult(r.data);
    document.getElementById('benchmarkResultCard').style.display = 'block';

    toast('✅ 基准测试完成！共 ' + r.data.total_scenarios + ' 个用例，' + r.data.total_turns + ' 轮对话', 'success');
  } else {
    toast(r.msg, 'error');
  }
}

function renderBenchmarkResult(data) {
  const ev = data.evaluation;
  if (!ev || !ev.summary) return;
  const s = ev.summary;

  const container = document.getElementById('benchmarkResult');
  container.innerHTML = `
    <div style="text-align:center;padding:10px 0">
      <div class="score-big" style="color:${scoreColor(s.avg_total_score)}">${s.avg_total_score}</div>
      <div class="score-grade">${s.overall_grade}</div>
      <div class="score-label">综合得分</div>
    </div>
    <div style="margin-top:12px">
      ${Object.values(ev.dimension_averages).map(d => `
        <div style="margin-bottom:8px">
          <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:3px">
            <span style="color:var(--text2)">${d.name}</span>
            <span style="font-weight:700;color:${scoreColor(d.avg_score)}">${d.avg_score}</span>
          </div>
          <div class="dim-score-bar">
            <div class="dim-score-fill" style="width:${d.avg_score}%;background:${scoreColor(d.avg_score)}"></div>
          </div>
        </div>
      `).join('')}
    </div>
    <div style="margin-top:12px;padding-top:10px;border-top:1px solid var(--border);display:flex;gap:12px;justify-content:center;font-size:12px;color:var(--text2)">
      <span>📊 ${s.total_dialogs} 轮对话</span>
      <span>⚠️ ${s.total_problems} 个问题</span>
    </div>
    <div style="margin-top:10px;text-align:center;display:flex;gap:10px;justify-content:center">
      <button class="btn-secondary" style="font-size:12px;padding:6px 14px" onclick="generateReport()">📋 生成完整报告</button>
      <button class="btn-primary" style="font-size:12px;padding:6px 14px;background:linear-gradient(135deg,#6366f1,#8b5cf6)" onclick="analyzeBenchmarkAndIterate()">🔄 分析问题 & 优化 Prompt</button>
    </div>
  `;

  state.currentEval = ev;
}

function renderCaseDialog(dialogData, flatIdx, roleName) {
  // 将单组对话渲染为聊天气泡样式，注入到指定用例的 .case-result 中
  var container = document.getElementById('result-' + flatIdx);
  if (!container) return;

  var turns = dialogData.dialog || [];
  if (!turns.length) return;

  var html = '<div style="margin-bottom:8px;display:flex;align-items:center;gap:6px">' +
    '<span style="background:#dcfce7;color:#16a34a;padding:2px 8px;border-radius:4px;font-size:10px;font-weight:700">RESULT</span>' +
    '<span style="font-size:11px;font-weight:600;color:var(--text2)">实际对话（共 ' + turns.length + ' 轮）</span>' +
  '</div>';
  html += '<div style="display:flex;flex-direction:column;gap:8px">';

  turns.forEach(function(t, idx) {
    // AI先说话（角色是主动拨出方）
    if (t.assistant) {
      html += '<div style="display:flex;align-items:flex-start;gap:8px">' +
        '<span style="flex-shrink:0;width:22px;height:22px;border-radius:50%;background:#dbeafe;display:flex;align-items:center;justify-content:center;font-size:11px">🤖</span>' +
        '<div style="flex:1;background:#eff6ff;border:1px solid #bfdbfe;border-radius:10px;padding:8px 12px;font-size:12px;color:#1e3a5f;line-height:1.6">' + escHtml(t.assistant) + '</div>' +
      '</div>';
    }
    // 用户回应
    if (t.user === '[挂机]') {
      html += '<div style="display:flex;align-items:center;justify-content:center;padding:4px 0">' +
        '<span style="background:#f1f5f9;color:#64748b;padding:3px 12px;border-radius:12px;font-size:11px;font-style:italic">📞 通话结束</span>' +
      '</div>';
    } else if (t.user) {
      html += '<div style="display:flex;align-items:flex-start;gap:8px">' +
        '<span style="flex-shrink:0;width:22px;height:22px;border-radius:50%;background:#fef3c7;display:flex;align-items:center;justify-content:center;font-size:11px">👤</span>' +
        '<div style="flex:1;background:#fffbeb;border:1px solid #fde68a;border-radius:10px;padding:8px 12px;font-size:12px;color:#78350f;line-height:1.6">' + escHtml(t.user) + '</div>' +
      '</div>';
    }
  });

  html += '</div>';
  container.innerHTML = html;
  container.style.display = 'block';

  // 展开用例详情
  var caseEl = document.getElementById('scenario-' + flatIdx);
  if (caseEl) {
    var body = caseEl.querySelector('.case-body');
    if (body) body.style.display = 'block';
    var toggle = caseEl.querySelector('.case-toggle');
    if (toggle) toggle.textContent = '▾';
  }
}

function injectCaseDialogs(dialogs, roleName) {
  // 将 run-all 返回的 dialogs 数组逐一注入到对应用例中
  if (!dialogs || !dialogs.length) return;
  dialogs.forEach(function(d) {
    // 根据 case_id 或 scene_name 查找匹配的用例索引
    var matchedIdx = -1;
    if (d.case_id) {
      for (var i = 0; i < state.scenarios.length; i++) {
        if (state.scenarios[i].case_id === d.case_id) { matchedIdx = i; break; }
      }
    }
    if (matchedIdx < 0 && d.scene_name) {
      for (var i = 0; i < state.scenarios.length; i++) {
        var s = state.scenarios[i];
        if ((s.case_title || s.scene_name || '') === d.scene_name) { matchedIdx = i; break; }
      }
    }
    if (matchedIdx >= 0) {
      var flatIdx = state.scenarios[matchedIdx]._flatIdx;
      renderCaseDialog(d, flatIdx, roleName);
      // 标记用例已完成
      var card = document.getElementById('scenario-' + flatIdx);
      if (card) {
        card.style.borderColor = 'var(--success)';
        card.style.background = '#f0fdf4';
      }
    }
  });
}

function renderDialogLogs(dialogs) {
  if (!dialogs || !dialogs.length) return;
  injectCaseDialogs(dialogs, benchmarkRole.name || 'AI角色');
}

function renderBenchmarkDialogs(dialogs, roleName) {
  if (!dialogs || !dialogs.length) return;
  injectCaseDialogs(dialogs, roleName);
}

// ═══════════════════════════════════════
// 真实场景对标
// ═══════════════════════════════════════
async function loadRealDialogFile(input) {
  const file = input.files[0];
  if (!file) return;
  const ext = file.name.split('.').pop().toLowerCase();
  // 纯文本类文件直接读取
  if (['txt','md','csv'].includes(ext)) {
    const text = await file.text();
    document.getElementById('realDialogContent').value = text;
    toast('文件已加载', 'info');
    return;
  }
  // PDF/DOCX/XLSX 需要后端提取文本
  showLoading('正在提取文件内容...');
  try {
    const fd = new FormData();
    fd.append('file', file);
    const r = await API.upload('/api/rag/upload', fd);
    hideLoading();
    if (r.code === 0) {
      // 后端返回了提取的文本，直接用context字段
      // 实际上我们只需要文件内容用于特征提取，这里通过RAG上传间接获取了文本
      // 更好的方式是让用户粘贴或后端提供纯文本提取接口
      document.getElementById('realDialogContent').value =
        `[已上传文件: ${file.name}]\n文件已加入知识库，请在上方文本框补充具体对话内容，或使用知识库增强功能。`;
      toast(`文件「${file.name}」已处理（${r.data.chunks || 0}个切片）`, 'success');
    } else {
      toast('文件处理失败：' + r.msg, 'error');
    }
  } catch(e) {
    hideLoading();
    toast('文件读取失败', 'error');
  }
}

async function extractFeatures() {
  const content = document.getElementById('realDialogContent').value.trim();
  if (!content) { toast('请输入或上传真实对话内容', 'error'); return; }

  showLoading('🔍 AI正在分析用户特征...');
  const r = await API.post('/api/realworld/extract-features', { content });
  hideLoading();

  if (r.code === 0 && r.data.features) {
    state.features = r.data.features;
    renderFeatures(r.data.features);
    document.getElementById('runRealworldBtn').disabled = false;
    toast('用户特征提取成功', 'success');
  } else {
    toast(r.msg, 'error');
  }
}

function renderFeatures(f) {
  const container = document.getElementById('featureResult');
  const tags = (arr) => (arr || []).map(t => `<span style="background:var(--primary-light);color:var(--primary);padding:2px 8px;border-radius:4px;font-size:12px;margin:2px">${t}</span>`).join('');

  container.innerHTML = `
    <div class="feature-grid">
      <div class="feature-item">
        <div class="feature-label">说话风格</div>
        <div class="feature-value">${f.speaking_style || '-'}</div>
      </div>
      <div class="feature-item">
        <div class="feature-label">情感倾向</div>
        <div class="feature-value">${f.emotional_tendencies || '-'}</div>
      </div>
      <div class="feature-item">
        <div class="feature-label">提问习惯</div>
        <div class="feature-value">${f.question_patterns || '-'}</div>
      </div>
      <div class="feature-item">
        <div class="feature-label">互动偏好</div>
        <div class="feature-value">${f.interaction_habits || '-'}</div>
      </div>
      <div class="feature-item feature-full">
        <div class="feature-label">常见意图</div>
        <div class="feature-value">${tags(f.common_intents)}</div>
      </div>
      <div class="feature-item feature-full">
        <div class="feature-label">核心诉求</div>
        <div class="feature-value">${f.pain_points || '-'}</div>
      </div>
      <div class="feature-item feature-full">
        <div class="feature-label">模拟用户Prompt</div>
        <div class="feature-value" style="font-size:12px;color:var(--text2)">${f.simulated_user_prompt || '-'}</div>
      </div>
    </div>
  `;
}

async function runRealworld() {
  if (!state.features) { toast('请先提取用户特征', 'error'); return; }

  const count = parseInt(document.getElementById('realCount').value);
  const turns = parseInt(document.getElementById('realTurns').value);

  const realworldKbId = document.getElementById('realworldKbSelect')?.value || '';
  showLoading(`🎯 正在执行 ${count} 组真实场景对标测试...`);
  const r = await API.post('/api/realworld/run', {
    features: state.features,
    count, turns,
    kb_id: realworldKbId
  });
  hideLoading();

  if (r.code === 0) {
    state.realworldResults = r.data;
    renderRealworldResult(r.data);
    toast(`真实场景测试完成，综合得分 ${r.data.evaluation.summary.avg_total_score}`, 'success');
  } else {
    toast(r.msg, 'error');
  }
}

function renderRealworldResult(data) {
  const card = document.getElementById('realworldResultCard');
  card.style.display = 'block';

  const ev = data.evaluation;
  const s = ev.summary;

  document.getElementById('realworldResult').innerHTML = `
    <div class="score-overview">
      <div class="score-card">
        <div class="score-big" style="color:${scoreColor(s.avg_total_score)}">${s.avg_total_score}</div>
        <div class="score-grade">${s.overall_grade}</div>
        <div class="score-label">综合得分</div>
      </div>
      <div class="score-card" style="flex:2">
        <div class="dim-score-grid">
          ${Object.values(ev.dimension_averages).map(d => `
            <div class="dim-score-item">
              <div class="dim-name">${d.name}</div>
              <div class="dim-score-bar">
                <div class="dim-score-fill" style="width:${d.avg_score}%;background:${scoreColor(d.avg_score)}"></div>
              </div>
              <div class="dim-score-num" style="color:${scoreColor(d.avg_score)}">${d.avg_score}分</div>
            </div>
          `).join('')}
        </div>
      </div>
    </div>
    ${renderProblemsHtml(ev.all_problems || [])}
  `;
}

// ═══════════════════════════════════════
// 评测报告
// ═══════════════════════════════════════
async function generateReport() {
  showLoading('📊 AI正在生成综合评测报告...');
  const r = await API.post('/api/report/generate', { test_type: 'all' });
  hideLoading();

  if (r.code === 0) {
    renderFullReport(r.data);
    toast('报告生成完成', 'success');
  } else {
    toast(r.msg, 'error');
  }
}

function renderFullReport(data) {
  const ev = data.evaluation;
  const s = ev.summary;

  // 渲染仪表盘
  const dashboard = document.getElementById('scoreDashboard');
  dashboard.innerHTML = `
    <div class="score-overview">
      <div class="score-card">
        <div class="score-big" style="color:${scoreColor(s.avg_total_score)}">${s.avg_total_score}</div>
        <div class="score-grade">${s.overall_grade}</div>
        <div class="score-label">综合得分</div>
      </div>
      <div class="score-card">
        <div class="score-big" style="font-size:28px;color:var(--primary)">${s.total_dialogs}</div>
        <div class="score-label">评测对话数</div>
      </div>
      <div class="score-card">
        <div class="score-big" style="font-size:28px;color:var(--danger)">${s.total_problems}</div>
        <div class="score-label">发现问题数</div>
      </div>
      <div class="score-card" style="flex:2">
        <div class="dim-score-grid">
          ${Object.values(ev.dimension_averages).map(d => `
            <div class="dim-score-item">
              <div class="dim-name">${d.name}</div>
              <div class="dim-score-bar">
                <div class="dim-score-fill" style="width:${d.avg_score}%;background:${scoreColor(d.avg_score)}"></div>
              </div>
              <div class="dim-score-num" style="color:${scoreColor(d.avg_score)}">${d.avg_score}分</div>
            </div>
          `).join('')}
        </div>
      </div>
    </div>
    <button class="btn-primary mt12" onclick="generateReport()">🔄 重新生成报告</button>
  `;

  // 问题清单
  if (ev.all_problems && ev.all_problems.length) {
    const pc = document.getElementById('problemListCard');
    pc.style.display = 'block';
    document.getElementById('problemList').innerHTML = renderProblemsHtml(ev.all_problems);
  }

  // 报告内容
  document.getElementById('reportCard').style.display = 'block';
  document.getElementById('reportContent').innerHTML = marked(data.report || '暂无报告');
  state.reportContent = data.report;

  // 图表
  document.getElementById('evalCharts').style.display = 'grid';
  renderRadarChart(ev.dimension_averages);
  renderProblemChart(ev.problem_statistics || {});
}

function renderProblemsHtml(problems) {
  if (!problems.length) return '<div class="empty-tip">暂未发现明显问题 🎉</div>';

  const sorted = [...problems].sort((a, b) => {
    const order = { high: 0, medium: 1, low: 2 };
    return (order[a.severity] ?? 1) - (order[b.severity] ?? 1);
  });

  return sorted.map(p => `
    <div class="problem-item ${p.severity || 'medium'}">
      <div style="min-width:80px">
        <span class="problem-type" style="background:${severityBg(p.severity)};color:${severityColor(p.severity)}">${p.type || '其他'}</span>
        <div style="font-size:11px;color:var(--text3);margin-top:4px">第${p.turn || '?'}轮</div>
      </div>
      <div>
        <div class="problem-desc">${escHtml(p.description || '')}</div>
        <div class="problem-suggestion">💡 ${escHtml(p.suggestion || '')}</div>
      </div>
    </div>
  `).join('');
}

function downloadReport() {
  if (!state.reportContent) { toast('暂无报告内容', 'error'); return; }
  const blob = new Blob([state.reportContent], { type: 'text/markdown;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `评测报告_${new Date().toLocaleDateString()}.md`;
  a.click();
  URL.revokeObjectURL(url);
  toast('报告已下载', 'success');
}

// ═══════════════════════════════════════
// 简易图表绘制（原生Canvas）
// ═══════════════════════════════════════
function renderRadarChart(dimAvgs) {
  const canvas = document.getElementById('radarChart');
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  const dims = Object.values(dimAvgs);
  const n = dims.length;
  const cx = canvas.width / 2, cy = canvas.height / 2;
  const r = Math.min(cx, cy) - 40;
  const angleStep = (2 * Math.PI) / n;

  // 背景网格
  for (let level = 1; level <= 5; level++) {
    ctx.beginPath();
    ctx.strokeStyle = '#e8eaf0';
    ctx.lineWidth = 1;
    for (let i = 0; i <= n; i++) {
      const a = i * angleStep - Math.PI / 2;
      const rr = r * (level / 5);
      if (i === 0) ctx.moveTo(cx + rr * Math.cos(a), cy + rr * Math.sin(a));
      else ctx.lineTo(cx + rr * Math.cos(a), cy + rr * Math.sin(a));
    }
    ctx.closePath();
    ctx.stroke();
  }

  // 轴线
  dims.forEach((_, i) => {
    const a = i * angleStep - Math.PI / 2;
    ctx.beginPath();
    ctx.strokeStyle = '#e8eaf0';
    ctx.moveTo(cx, cy);
    ctx.lineTo(cx + r * Math.cos(a), cy + r * Math.sin(a));
    ctx.stroke();
  });

  // 数据多边形
  ctx.beginPath();
  ctx.fillStyle = 'rgba(99,102,241,0.15)';
  ctx.strokeStyle = '#6366f1';
  ctx.lineWidth = 2;
  dims.forEach((d, i) => {
    const a = i * angleStep - Math.PI / 2;
    const rr = r * (d.avg_score / 100);
    if (i === 0) ctx.moveTo(cx + rr * Math.cos(a), cy + rr * Math.sin(a));
    else ctx.lineTo(cx + rr * Math.cos(a), cy + rr * Math.sin(a));
  });
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  // 标签
  dims.forEach((d, i) => {
    const a = i * angleStep - Math.PI / 2;
    const lx = cx + (r + 24) * Math.cos(a);
    const ly = cy + (r + 24) * Math.sin(a);
    ctx.fillStyle = '#6b7280';
    ctx.font = '12px PingFang SC, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(d.name, lx, ly);
  });
}

function renderProblemChart(problemStats) {
  const canvas = document.getElementById('problemChart');
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  const entries = Object.entries(problemStats);
  if (!entries.length) {
    ctx.fillStyle = '#9ca3af';
    ctx.font = '14px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('暂无问题数据', canvas.width/2, canvas.height/2);
    return;
  }

  const colors = ['#6366f1','#8b5cf6','#ef4444','#f59e0b','#10b981','#3b82f6'];
  const total = entries.reduce((s, [,v]) => s+v, 0);
  const cx = canvas.width / 2, cy = canvas.height / 2 - 20;
  const r = Math.min(cx, cy) - 40;

  let startAngle = -Math.PI / 2;
  entries.forEach(([name, count], i) => {
    const slice = (count / total) * 2 * Math.PI;
    ctx.beginPath();
    ctx.fillStyle = colors[i % colors.length];
    ctx.moveTo(cx, cy);
    ctx.arc(cx, cy, r, startAngle, startAngle + slice);
    ctx.closePath();
    ctx.fill();

    // 标签
    const midAngle = startAngle + slice / 2;
    const lx = cx + (r + 30) * Math.cos(midAngle);
    const ly = cy + (r + 30) * Math.sin(midAngle);
    ctx.fillStyle = '#374151';
    ctx.font = '12px sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(`${name}(${count})`, lx, ly);

    startAngle += slice;
  });

  // 图例
  let legY = canvas.height - 30;
  entries.forEach(([name, count], i) => {
    const legX = 20 + i * (canvas.width / entries.length);
    ctx.fillStyle = colors[i % colors.length];
    ctx.fillRect(legX, legY, 10, 10);
    ctx.fillStyle = '#6b7280';
    ctx.font = '11px sans-serif';
    ctx.textAlign = 'left';
    ctx.fillText(name, legX + 14, legY + 8);
  });
}

// ═══════════════════════════════════════
// 工具函数
// ═══════════════════════════════════════
function escHtml(str) {
  return (str || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/\n/g,'<br>');
}

function scoreColor(score) {
  if (score >= 85) return '#10b981';
  if (score >= 75) return '#6366f1';
  if (score >= 65) return '#f59e0b';
  return '#ef4444';
}

function severityBg(s) {
  return s === 'high' ? '#fee2e2' : s === 'medium' ? '#fef3c7' : '#d1fae5';
}
function severityColor(s) {
  return s === 'high' ? '#991b1b' : s === 'medium' ? '#92400e' : '#065f46';
}

// 简易Markdown渲染
function marked(text) {
  if (!text) return '';
  return text
    .replace(/^### (.+)$/gm, '<h3>$1</h3>')
    .replace(/^## (.+)$/gm, '<h2>$1</h2>')
    .replace(/^# (.+)$/gm, '<h1>$1</h1>')
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/`(.+?)`/g, '<code>$1</code>')
    .replace(/^---$/gm, '<hr>')
    .replace(/^> (.+)$/gm, '<blockquote>$1</blockquote>')
    .replace(/^\- (.+)$/gm, '<li>$1</li>')
    .replace(/^\d+\. (.+)$/gm, '<li>$1</li>')
    .replace(/(<li>.*<\/li>\n?)+/g, '<ul>$&</ul>')
    .replace(/\n\n/g, '</p><p>')
    .replace(/^(.+)$/gm, (m) => m.startsWith('<') ? m : `<p>${m}</p>`);
}

//  多智能体测评模块
// ═══════════════════════════════════════════════════════════════

let maAgentsData = null;      // build_agents 返回的 Agent 元数据
let maRunResult = null;       // run_full_test 返回的运行结果

// ── 从角色配置页导入 Prompt ──
function loadPromptFromRole() {
  const sp = document.getElementById('roleSystemPrompt')?.value?.trim();
  if (!sp) { toast('角色配置页的 System Prompt 为空', 'error'); return; }
  document.getElementById('maPrompt').value = sp;
  toast('已导入角色 System Prompt', 'info');
}

// ── 快速预览 Prompt 解析 ──
async function parsePromptPreview() {
  const prompt = document.getElementById('maPrompt').value.trim();
  if (!prompt) { toast('请先输入 Prompt', 'error'); return; }

  showLoading('解析 Prompt 结构...');
  const r = await API.post('/api/multi-agent/parse-prompt', { prompt });
  hideLoading();

  const card = document.getElementById('promptParseCard');
  const content = document.getElementById('promptParseContent');
  card.style.display = 'block';

  if (r.code !== 0) { content.innerHTML = `<div class="empty-tip">❌ ${escHtml(r.msg)}</div>`; return; }
  const d = r.data;

  const roleTypeMap = {
    sales:'销售', customer_service:'客服', appointment:'预约', survey:'调研',
    collection:'催收', delivery:'配送', hr:'招聘', education:'教育',
    insurance:'保险', medical:'医疗', general:'通用'
  };

  content.innerHTML = `
    <div class="agent-info-row" style="margin-bottom:12px">
      <span class="agent-tag">🎭 角色类型: <strong>${roleTypeMap[d.role_type]||d.role_type}</strong></span>
      <span class="agent-tag">📋 对话流程: ${d.call_flow.length}步</span>
      <span class="agent-tag">📚 知识点: ${d.knowledge.length}条</span>
      <span class="agent-tag">⚠️ 约束: ${d.constraints.length}条</span>
    </div>
    ${d.role ? `<div class="feature-item" style="margin-bottom:8px"><div class="feature-label">角色描述</div><div class="feature-value" style="white-space:pre-wrap">${escHtml(d.role.substring(0,200))}${d.role.length>200?'...':''}</div></div>` : ''}
    ${d.opening_line ? `<div class="feature-item" style="margin-bottom:8px"><div class="feature-label">开场白</div><div class="feature-value">${escHtml(d.opening_line)}</div></div>` : ''}
    ${d.call_flow.length ? `<div class="feature-item" style="margin-bottom:8px"><div class="feature-label">对话流程</div><div class="feature-value">${d.call_flow.map((s,i)=>`${i+1}. ${escHtml(s)}`).join('<br>')}</div></div>` : ''}
    ${d.constraints.length ? `<div class="feature-item"><div class="feature-label">约束条件</div><div class="feature-value">${d.constraints.map(c=>`• ${escHtml(c)}`).join('<br>')}</div></div>` : ''}
  `;
}

// ── Step 1: 构建三个 Agent ──
async function buildAgents() {
  const prompt = document.getElementById('maPrompt').value.trim();
  if (!prompt) { toast('请先输入 Prompt', 'error'); return; }

  showLoading('🧠 解析 Prompt，构建三 Agent 并生成评分标准...');
  document.getElementById('btnRunTest').disabled = true;

  const r = await API.post('/api/multi-agent/parse', { prompt });
  hideLoading();

  if (r.code !== 0) { toast('构建失败: ' + r.msg, 'error'); return; }

  maAgentsData = r.data;
  renderAgentCards(maAgentsData);
  document.getElementById('btnRunTest').disabled = false;
  toast('✅ 三 Agent 构建完成，点击「启动测试」开始自动测试', 'success');
  loadMaHistory();
}

function renderAgentCards(data) {
  const parsed = data.parsed_prompt || {};
  const subject = data.subject_agent || {};
  const tester = data.tester_agent || {};
  const judge = data.judge_agent || {};

  const roleTypeMap = {
    sales:'销售', customer_service:'客服', appointment:'预约', survey:'调研',
    collection:'催收', delivery:'配送', hr:'招聘', education:'教育',
    insurance:'保险', medical:'医疗', general:'通用'
  };

  // 被测 Agent
  document.getElementById('subjectAgentCard').style.display = 'block';
  document.getElementById('subjectAgentType').textContent = roleTypeMap[subject.role_type] || subject.role_type;
  document.getElementById('subjectAgentContent').innerHTML = `
    <div class="feature-item" style="margin-bottom:8px">
      <div class="feature-label">角色名称</div>
      <div class="feature-value" style="font-weight:700">${escHtml(subject.name)}</div>
    </div>
    <div class="agent-info-row">
      <span class="agent-tag">📋 流程: ${parsed.call_flow?.length||0}步</span>
      <span class="agent-tag">📚 知识点: ${parsed.knowledge_count||0}条</span>
      <span class="agent-tag">⚠️ 约束: ${parsed.constraints?.length||0}条</span>
      ${subject.has_rag ? `<span class="agent-tag" style="color:var(--success)">✓ RAG知识库: ${subject.rag_docs}篇</span>` : ''}
    </div>
    <div style="margin-top:10px;font-size:12px;color:var(--text3);background:var(--surface2);padding:8px;border-radius:6px;max-height:80px;overflow:hidden">
      ${escHtml(subject.prompt_preview||'')}
    </div>
  `;

  // Red Team Agent
  document.getElementById('testerAgentCard').style.display = 'block';
  const strategyIcons = ['😊','🔍','🤔','😤','⚠️','🔀','🔥'];
  const strategyLabels = ['热身','探测','质疑','施压','边界','转移','激烈'];
  document.getElementById('testerAgentContent').innerHTML = `
    <div class="feature-item" style="margin-bottom:8px">
      <div class="feature-label">测试者身份</div>
      <div class="feature-value" style="font-weight:700">${escHtml(tester.name)}</div>
    </div>
    <div class="feature-item" style="margin-bottom:8px">
      <div class="feature-label">角色画像</div>
      <div class="feature-value">${escHtml(tester.persona||'')}</div>
    </div>
    <div class="feature-label" style="margin-bottom:6px">策略升级路径</div>
    <div style="display:flex;gap:4px;flex-wrap:wrap">
      ${strategyIcons.map((icon,i)=>`<span class="strategy-dot" style="background:${['#d1fae5','#dbeafe','#fef3c7','#fee2e2','#fce7f3','#ede9fe','#fee2e2'][i]};color:${['#065f46','#1d4ed8','#92400e','#991b1b','#9d174d','#5b21b6','#7f1d1d'][i]}">${icon}${strategyLabels[i]}</span>`).join(' → ')}
    </div>
  `;

  // 裁判 Agent
  document.getElementById('judgeAgentCard').style.display = 'block';
  const criteria = judge.eval_criteria || {};
  const dims = criteria.dimensions || [];
  document.getElementById('judgeAgentContent').innerHTML = `
    <div class="agent-info-row" style="margin-bottom:10px">
      <span class="agent-tag">📐 评分维度: ${judge.dimensions_count||dims.length}个</span>
      <span class="agent-tag">🔑 核心场景: ${criteria.key_scenarios?.length||0}个</span>
      <span class="agent-tag">🚫 红线规则: ${judge.red_lines?.length||0}条</span>
    </div>
    ${dims.length ? `
      <div class="feature-label" style="margin-bottom:6px">评分维度</div>
      ${dims.map(d=>`<div style="display:flex;align-items:center;gap:8px;margin-bottom:4px;font-size:12px">
        <span style="width:100px;color:var(--text2)">${escHtml(d.name||'')}</span>
        <div style="flex:1;height:6px;background:var(--border);border-radius:3px;overflow:hidden"><div style="width:${(d.weight||0.2)*100*5}%;max-width:100%;height:100%;background:linear-gradient(90deg,var(--success),var(--primary));border-radius:3px"></div></div>
        <span style="color:var(--text3)">权重${Math.round((d.weight||0.2)*100)}%</span>
      </div>`).join('')}
    ` : ''}
    ${judge.red_lines?.length ? `
      <div class="feature-label" style="margin-top:10px;margin-bottom:4px">红线（绝不可违反）</div>
      ${judge.red_lines.map(r=>`<div style="font-size:12px;color:var(--danger);padding:2px 0">🚫 ${escHtml(r)}</div>`).join('')}
    ` : ''}
  `;
}

// ── Step 2: 启动完整测试 ──
async function runFullTest() {
  const prompt = document.getElementById('maPrompt').value.trim();
  if (!prompt) { toast('请先输入 Prompt', 'error'); return; }
  const turns = parseInt(document.getElementById('maTurns').value);
  const useRag = document.getElementById('maUseRag').checked;
  const kbId = document.getElementById('maKbSelect')?.value || '';

  // 重置结果区域
  ['maDialogCard','maJudgeCard','maIterateCard'].forEach(id => {
    document.getElementById(id).style.display = 'none';
  });

  showLoading(`🤖 三 Agent 自动测试中（${turns}轮对话，动态策略）...`);

  const r = await API.post('/api/multi-agent/run', { prompt, turns, use_rag: useRag, kb_id: kbId });
  hideLoading();

  if (r.code !== 0) { toast('测试失败: ' + r.msg, 'error'); return; }

  maRunResult = r.data;

  renderDialogSection(maRunResult);
  renderJudgeSection(maRunResult.judge_result);
  if (maRunResult.prompt_improvement) {
    renderIterateSection(maRunResult.prompt_improvement, prompt);
  }

  toast(`✅ 测试完成！总分: ${maRunResult.judge_result?.total_score||0}分 (${maRunResult.judge_result?.grade||'N/A'})`, 'success');
  loadMaHistory();
}

// ── 渲染对话区 ──
function renderDialogSection(data) {
  const card = document.getElementById('maDialogCard');
  card.style.display = 'block';

  const dialog = data.dialog || [];
  const roleType = data.role_type || 'general';

  // 统计信息
  document.getElementById('maDialogStats').textContent =
    `共 ${dialog.length} 轮 | ${data.role_name || '被测Agent'} vs 测试Agent`;

  // 策略时间轴
  const timeline = document.getElementById('strategyTimeline');
  const strategyColors = {
    warm_up:'#d1fae5|#065f46', probe:'#dbeafe|#1d4ed8', doubt:'#fef3c7|#92400e',
    pressure:'#fee2e2|#991b1b', boundary:'#fce7f3|#9d174d',
    distract:'#ede9fe|#5b21b6', escalate:'#fee2e2|#7f1d1d'
  };
  const testerMsgs = dialog.filter(m => m.speaker === 'tester' && m.strategy);
  timeline.innerHTML = '<span style="color:var(--text3);font-size:11px">策略演进:</span> ' +
    testerMsgs.map(m => {
      const [bg, color] = (strategyColors[m.strategy] || '#f3f4f6|#374151').split('|');
      return `<span class="strategy-dot" style="background:${bg};color:${color}">${m.strategy_icon||'•'} ${m.strategy_label||m.strategy}</span>`;
    }).join(' → ');

  // 对话内容
  const contentEl = document.getElementById('maDialogContent');
  contentEl.innerHTML = dialog.map(msg => {
    const isSubject = msg.speaker === 'subject';
    const icon = isSubject ? '🤖' : '👤';
    const strategy = msg.strategy
      ? `<span class="ma-strategy strategy-${msg.strategy}">${msg.strategy_icon||''} ${msg.strategy_label}</span>`
      : `<span class="ma-strategy">${msg.strategy_label||''}</span>`;

    const weakPoints = msg.weak_points?.length
      ? `<span style="color:var(--danger);font-size:10px;margin-left:4px">发现弱点: ${msg.weak_points.join(', ')}</span>`
      : '';

    return `<div class="ma-bubble ${isSubject ? 'subject-msg' : 'tester-msg'}">
      <div class="ma-icon">${icon}</div>
      <div class="ma-body">
        <div class="ma-speaker">
          <strong>${escHtml(msg.speaker_label||'')}</strong>
          ${strategy}${weakPoints}
          <span style="color:var(--text3);font-size:10px;margin-left:auto">Turn ${msg.turn}</span>
        </div>
        <div class="ma-text">${escHtml(msg.content||'')}</div>
      </div>
    </div>`;
  }).join('');
}

// ── 渲染裁判评分 ──
function renderJudgeSection(judgeResult) {
  if (!judgeResult) return;
  const card = document.getElementById('maJudgeCard');
  card.style.display = 'block';

  const total = judgeResult.total_score || 0;
  const grade = judgeResult.grade || 'N/A';
  const gradeColors = { A: '#065f46', B: '#1d4ed8', C: '#92400e', D: '#991b1b', F: '#7f1d1d', 'N/A': '#6b7280' };

  document.getElementById('maGradeBadge').textContent = grade;
  document.getElementById('maGradeBadge').style.color = gradeColors[grade] || '#374151';
  document.getElementById('maTotalScore').textContent = `${total}分`;

  // 维度分数
  const scores = judgeResult.scores || {};
  const dimHtml = Object.entries(scores).map(([name, score]) => {
    const pct = Math.min(Math.max(score, 0), 100);
    const color = pct >= 80 ? 'var(--success)' : pct >= 60 ? 'var(--warning)' : 'var(--danger)';
    return `<div class="dim-bar-row">
      <div class="dim-bar-label">${escHtml(name)}</div>
      <div class="dim-bar-wrap"><div class="dim-bar-fill" style="width:${pct}%;background:${color}"></div></div>
      <div class="dim-bar-score" style="color:${color}">${Math.round(score)}</div>
    </div>`;
  }).join('');
  document.getElementById('maDimScores').innerHTML = dimHtml;

  // 发现的问题
  const problems = judgeResult.problems || [];
  if (problems.length) {
    document.getElementById('maProblemsSection').style.display = 'block';
    document.getElementById('maProblems').innerHTML = problems.map((p, i) => {
      const sev = p.severity || (i < 2 ? 'high' : i < 4 ? 'medium' : 'low');
      const sevLabel = { high:'高风险', medium:'中等', low:'轻微' };
      const sevColor = { high:'var(--danger)', medium:'var(--warning)', low:'var(--success)' };
      return `<div class="problem-card sev-${sev}">
        <div class="p-title">
          <span style="background:${sevColor[sev]};color:#fff;padding:1px 7px;border-radius:4px;font-size:11px">${sevLabel[sev]||sev}</span>
          <span>[Turn ${p.turn||'?'}] ${escHtml(p.type||'')}</span>
        </div>
        <div style="font-size:13px;margin-bottom:4px">${escHtml(p.description||'')}</div>
        ${p.prompt_location ? `<div class="p-location">📍 定位: ${escHtml(p.prompt_location)}</div>` : ''}
        ${p.suggestion ? `<div class="p-suggestion">💡 建议: ${escHtml(p.suggestion)}</div>` : ''}
        ${p.regression_test ? `<div style="font-size:11px;color:var(--text3);margin-top:4px">🔁 回归: ${escHtml(p.regression_test)}</div>` : ''}
      </div>`;
    }).join('');
  }

  // 总体评价（修复乱码：使用escHtml确保UTF-8正确转义）
  const summaryText = judgeResult.summary || '暂无评价';
  document.getElementById('maSummary').innerHTML = `
    <strong>📝 总体评价：</strong><br>
    <div style="margin-top:4px;line-height:1.8;white-space:pre-wrap;word-break:break-word">${escHtml(summaryText)}</div>
  `;
}

// ── 渲染 Prompt 迭代优化 ──
function renderIterateSection(improvement, originalPrompt) {
  const card = document.getElementById('maIterateCard');
  card.style.display = 'block';

  const changes = improvement.changes || [];
  document.getElementById('maChanges').innerHTML = changes.length
    ? changes.map(c => `<div class="change-item">
        <div style="font-size:11px;color:var(--text3);margin-bottom:4px">❗ ${escHtml(c.problem||'')}</div>
        ${c.original ? `<div class="orig">原：${escHtml(c.original)}</div>` : ''}
        ${c.improved ? `<div class="improved">改：${escHtml(c.improved)}</div>` : ''}
        ${c.reason ? `<div style="font-size:11px;color:var(--text2);margin-top:3px">理由：${escHtml(c.reason)}</div>` : ''}
      </div>`).join('')
    : '<div class="empty-tip" style="font-size:12px">暂无具体改动建议</div>';

  // 改进后的 Prompt
  const improved = improvement.improved_prompt || originalPrompt;
  document.getElementById('maImprovedPrompt').value = improved;

  // 回归验证场景
  const regressions = improvement.regression_tests || [];
  if (regressions.length) {
    document.getElementById('maRegressionSection').style.display = 'block';
    document.getElementById('maRegressionTests').innerHTML = regressions
      .map(t => `<div class="regression-item">🔁 ${escHtml(t)}</div>`).join('');
  }
}

// ── 一键应用改进 ──
async function applyImprovement() {
  const improved = document.getElementById('maImprovedPrompt').value.trim();
  if (!improved) { toast('暂无改进 Prompt', 'error'); return; }
  document.getElementById('maPrompt').value = improved;
  // 如果当前有活跃角色，保存为版本
  if (activeRoleId && maRunResult?.judge_result?.problems?.length) {
    try {
      await API.post(`/api/role/library/${activeRoleId}/add-version`, {
        prompt: improved,
        change_desc: `迭代优化（修复${maRunResult.judge_result.problems.length}个问题）`
      });
      toast('✅ 已将改进 Prompt 填入并保存为新版本到角色库', 'success');
    } catch(e) {
      toast('已将改进 Prompt 填入（版本保存失败，可手动保存）', 'info');
    }
  } else {
    toast('已将改进 Prompt 填入输入框，可重新构建 Agent 测试', 'success');
  }
  window.scrollTo(0, 0);
}

// ── 用改进 Prompt 重新测试 ──
async function reRunWithImproved() {
  const improved = document.getElementById('maImprovedPrompt').value.trim();
  if (!improved) { toast('暂无改进 Prompt', 'error'); return; }
  document.getElementById('maPrompt').value = improved;
  toast('已应用改进 Prompt，重新构建 Agent 中...', 'info');
  await buildAgents();
  await runFullTest();
}

// ── 复制改进 Prompt ──
function copyImprovedPrompt() {
  const text = document.getElementById('maImprovedPrompt').value;
  if (!text) { toast('暂无内容', 'error'); return; }
  navigator.clipboard.writeText(text).then(() => toast('已复制到剪贴板', 'success'));
}

// ── 加载历史记录 ──
async function loadMaHistory() {
  const r = await API.get('/api/multi-agent/history');
  const container = document.getElementById('maHistoryList');
  if (r.code !== 0 || !r.data?.length) {
    container.innerHTML = '<div class="empty-tip">暂无历史记录</div>';
    return;
  }
  const gradeColors = { A:'#065f46', B:'#1d4ed8', C:'#92400e', D:'#991b1b', F:'#7f1d1d' };
  container.innerHTML = r.data.map(item => `
    <div class="ma-history-item">
      <div>
        <span style="font-weight:700;font-size:13px">${escHtml(item.role_name||'未知角色')}</span>
        <span style="font-size:11px;color:var(--text3);margin-left:8px">${item.role_type||''}</span>
        <div style="font-size:11px;color:var(--text3);margin-top:2px">对话${item.total_turns||0}轮 · 发现${item.problems_count||0}个问题</div>
      </div>
      <div style="text-align:right">
        <div style="font-size:24px;font-weight:900;color:${gradeColors[item.grade]||'#374151'}">${item.grade||'N/A'}</div>
        <div style="font-size:12px;color:var(--primary);font-weight:700">${item.total_score||0}分</div>
      </div>
    </div>
  `).join('');
}

// 页面初始化时加载历史记录（延迟）
setTimeout(() => {
  if (document.getElementById('maHistoryList')) loadMaHistory();
}, 500);

// ═══════════════════════════════════════
// 页面初始化
// ═══════════════════════════════════════

(function initPage() {
  // Nav tab 切换
  document.querySelectorAll('.nav-tab').forEach(tab => {
    tab.addEventListener('click', function() {
      const pageId = this.dataset.page;
      document.querySelectorAll('.nav-tab').forEach(t => t.classList.remove('active'));
      this.classList.add('active');
      document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
      const target = document.getElementById('page-' + pageId);
      if (target) target.classList.add('active');
    });
  });

  // 加载角色库
  loadRoleLibrary();
  // 加载基准测试角色选择器
  loadBenchmarkRoles();

  // 加载知识库列表
  if (document.getElementById('kbList')) {
    loadKbList();
  }

  // 加载 API 配置状态
  API.get('/api/config/llm').then(r => {
    if (r.code === 0 && r.data.connected) {
      updateConnectionStatus(true, '已连接');
    } else {
      updateConnectionStatus(false, '未连接');
    }
  });
})();

