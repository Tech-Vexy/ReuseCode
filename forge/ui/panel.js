import { invoke, view } from '@forge/bridge';

const statusEl = document.getElementById('status');
const resultEl = document.getElementById('result');
const keyInput = document.getElementById('issueKey');
const runBtn = document.getElementById('run');

const POLL_INTERVAL_MS = 5000;
const POLL_TIMEOUT_MS = 20 * 60 * 1000; // pipeline can take a while; UI keeps polling

let pollTimer = null;

function setStatus(text) {
  statusEl.textContent = text || '';
}

function esc(text) {
  const div = document.createElement('div');
  div.textContent = String(text ?? '');
  return div.innerHTML;
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

function renderContext(ctx) {
  const card = document.createElement('div');
  card.className = 'card';
  card.innerHTML =
    `<div class="verdict">${esc(ctx.summary)}</div>` +
    `<div class="muted">${esc(ctx.issueKey)} — ${esc(ctx.status || 'unknown status')}</div>` +
    (ctx.ideaPreview ? `<div style="margin-top:6px">${esc(ctx.ideaPreview)}</div>` : '');
  resultEl.innerHTML = '';
  resultEl.appendChild(card);
}

function renderResult(r) {
  const card = document.createElement('div');
  card.className = 'card';
  const evals = (r.evaluations || [])
    .map(
      (e) =>
        `<li><code>${esc(e.repo)}</code> — ${e.score} pts, ${esc(e.verdict)}, ${esc(e.license)}</li>`
    )
    .join('');
  card.innerHTML =
    `<div class="verdict">Verdict: ${esc(r.verdict || 'unknown')}</div>` +
    (r.recommended_repository
      ? `<div>Recommended foundation: <code>${esc(r.recommended_repository)}</code></div>`
      : '') +
    (r.summary ? `<div style="margin-top:6px">${esc(r.summary)}</div>` : '') +
    (evals ? `<ul>${evals}</ul>` : '') +
    `<div class="muted" style="margin-top:8px">${
      r.commentPosted
        ? `Verdict posted back to ${esc(r.issueKey)} as a comment.`
        : ''
    }</div>`;
  resultEl.innerHTML = '';
  resultEl.appendChild(card);
}

async function resolveIssueKey() {
  if (keyInput.value.trim()) return keyInput.value.trim();
  try {
    const ctx = await view.getContext();
    const issue =
      (ctx && ctx.extension && ctx.extension.issue) ||
      (ctx && ctx.issue) ||
      {};
    return issue.key || issue.issueKey || '';
  } catch {
    return '';
  }
}

async function pollUntilDone(jobId, issueKey, startedAt) {
  const deadline = startedAt + POLL_TIMEOUT_MS;
  for (;;) {
    if (Date.now() > deadline) {
      throw new Error('Timed out waiting for the ReuseCode pipeline.');
    }
    const status = await invoke('analysisStatus', { jobId });
    if (status.status === 'done') {
      const result = await invoke('postVerdict', { issueKey, jobId });
      renderResult(result);
      setStatus('');
      return;
    }
    if (status.status === 'error') {
      throw new Error(status.error || 'ReuseCode pipeline failed.');
    }
    setStatus(`Pipeline running in the Sprite… (${status.status})`);
    await new Promise((resolve) => {
      pollTimer = setTimeout(resolve, POLL_INTERVAL_MS);
    });
  }
}

runBtn.addEventListener('click', async () => {
  runBtn.disabled = true;
  stopPolling();
  try {
    const issueKey = await resolveIssueKey();
    if (!issueKey) {
      setStatus('Could not determine the issue key — type it above (e.g. PROJ-123).');
      return;
    }
    keyInput.value = issueKey;
    setStatus('Reading issue and starting the ReuseCode pipeline…');
    const started = await invoke('startAnalysis', { issueKey });
    renderContext(started);
    await pollUntilDone(started.jobId, issueKey, Date.now());
  } catch (err) {
    setStatus('');
    resultEl.innerHTML = `<div class="card err">${esc(err && err.message ? err.message : err)}</div>`;
  } finally {
    stopPolling();
    runBtn.disabled = false;
  }
});
