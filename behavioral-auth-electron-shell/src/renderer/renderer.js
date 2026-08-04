'use strict';

const setupPanel = document.getElementById('setup-panel');
const dashboardPanel = document.getElementById('dashboard-panel');
const enrollmentSection = document.getElementById('enrollment-section');
const modalityBars = document.getElementById('modality-bars');
const gauge = document.getElementById('confidence-gauge');
const gaugeValue = document.getElementById('gauge-value');
const riskPill = document.getElementById('risk-pill');
const phaseLabel = document.getElementById('phase-label');
const logTicker = document.getElementById('log-ticker');

// ---- Setup panel wiring ----
document.getElementById('btn-save-connection').addEventListener('click', async () => {
  const apiBaseUrl = document.getElementById('input-base-url').value.trim();
  const apiKey = document.getElementById('input-api-key').value;
  const result = document.getElementById('connection-result');
  result.textContent = 'Testing…';
  const res = await window.sensorShell.saveConnection(apiBaseUrl, apiKey);
  result.textContent = res.ok ? 'Connected.' : `Failed: ${res.error}`;
  result.style.color = res.ok ? 'var(--accent)' : 'var(--danger)';
});

document.getElementById('btn-setup-user').addEventListener('click', async () => {
  const username = document.getElementById('input-username').value.trim();
  const result = document.getElementById('setup-result');
  if (!username) {
    result.textContent = 'Enter a username first.';
    return;
  }
  result.textContent = 'Setting up…';
  const res = await window.sensorShell.setupUser(username);
  if (res.ok) {
    setupPanel.classList.add('hidden');
    dashboardPanel.classList.remove('hidden');
  } else {
    result.textContent = `Failed: ${res.error}`;
    result.style.color = 'var(--danger)';
  }
});

// ---- Practice GUI-interaction widgets (feed the gui_interaction modality) ----
document.querySelectorAll('[data-gui]').forEach((el) => {
  const kind = el.dataset.gui;
  const widgetId = el.dataset.widgetId || `practice.${kind}`;
  const send = () => window.sensorShell.sendGuiInteraction({ event_type: kind, widget_id: widgetId });

  if (kind === 'tab_switch') {
    el.addEventListener('click', () => {
      document.querySelectorAll('.tab').forEach((t) => t.classList.remove('active'));
      el.classList.add('active');
      send();
    });
  } else if (el.tagName === 'INPUT' && el.type === 'checkbox') {
    el.addEventListener('change', () => send());
  } else if (el.tagName === 'SELECT') {
    el.addEventListener('change', () => send());
  } else if (el.tagName === 'BUTTON') {
    el.addEventListener('click', () => send());
  }
});

// ---- State rendering ----
function renderState(state) {
  if (!state) return;
  if (state.phase === 'unconfigured') {
    setupPanel.classList.remove('hidden');
    dashboardPanel.classList.add('hidden');
    return;
  }
  setupPanel.classList.add('hidden');
  dashboardPanel.classList.remove('hidden');

  phaseLabel.textContent =
    state.phase === 'enrolling' ? 'Enrolling — collecting your baseline behavior…' : 'Continuous authentication active';
  enrollmentSection.classList.toggle('hidden', state.phase !== 'enrolling');

  if (state.enrollmentStatus) renderEnrollmentStatus(state.enrollmentStatus);
  if (state.lastAuthTick) renderAuthTick(state.lastAuthTick);
  if (state.recentLog) {
    logTicker.innerHTML = '';
    state.recentLog.forEach((line) => appendLog(line));
  }
}

function renderEnrollmentStatus(status) {
  modalityBars.innerHTML = '';
  for (const [modality, info] of Object.entries(status.modalities || {})) {
    const pct = info.target_sample_count
      ? Math.min(100, Math.round((info.total_samples_collected / info.target_sample_count) * 100))
      : 0;
    const row = document.createElement('div');
    row.className = 'modality-row';
    const activeTag = info.has_active_model ? ' ✓' : '';
    row.innerHTML = `
      <span class="name">${modality.replace('_', ' ')}${activeTag}</span>
      <span class="track"><span class="fill" style="width:${pct}%"></span></span>
      <span class="count">${info.total_samples_collected}/${info.target_sample_count}</span>
    `;
    modalityBars.appendChild(row);
  }
}

const RISK_CLASS = { LOW: 'ok', MEDIUM: 'warn', HIGH: 'danger', CRITICAL: 'danger' };

function renderAuthTick(result) {
  const pct = Math.round((result.fused_confidence ?? 0) * 100);
  gaugeValue.textContent = `${pct}%`;
  const cls = RISK_CLASS[result.risk_level] || 'ok';
  gauge.className = `gauge ${cls}`;
  riskPill.textContent = `${result.risk_level || 'UNKNOWN'} · ${result.policy_action || ''}`.trim();
  riskPill.className = `pill pill-${cls === 'ok' ? 'ok' : cls === 'warn' ? 'warn' : 'danger'}`;

  const reasonEl = document.getElementById('reason-text');
  if (reasonEl) {
    reasonEl.textContent = result.reason || '';
    reasonEl.className = `reason-text ${cls}`;
  }
}

function appendLog(line) {
  const div = document.createElement('div');
  div.textContent = line;
  logTicker.appendChild(div);
  logTicker.scrollTop = logTicker.scrollHeight;
}

// ---- Wire up live updates from main process ----
window.sensorShell.onStateUpdate(renderState);
window.sensorShell.onEnrollmentProgress(renderEnrollmentStatus);
window.sensorShell.onAuthTick(renderAuthTick);
window.sensorShell.onLog(appendLog);

window.sensorShell.getState().then(renderState);
