import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  ExternalLink,
  FlaskConical,
  GitFork,
  Layers,
  Play,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';

const EXAMPLE_IDEAS = [
  'Python + SQLite school management system with student registration, RBAC, and academic reporting.',
  'FastAPI + PostgreSQL REST API starter with JWT auth, Alembic migrations, and OpenAPI docs.',
  'Cross-platform CLI tool for syncing dotfiles with git profiles and dry-run previews.',
];

function verdictSlug(verdict = 'InsufficientEvidence') {
  return String(verdict).toLowerCase().replace(/[^a-z]/g, '') || 'insufficientevidence';
}

function evidenceBadgeClass(evidenceType = '') {
  const t = String(evidenceType).toUpperCase();
  if (t === 'EXECUTION') return 'ev-exec';
  if (t === 'TEST') return 'ev-test';
  if (t === 'SOURCE') return 'ev-source';
  return 'ev-readme';
}

export default function ResearchView({
  research,
  busy,
  onRunResearch,
  onImplementPlan,
  onDiscussCandidate,
  onNotify,
}) {
  const [ideaDraft, setIdeaDraft] = useState('');
  const [expandedRepo, setExpandedRepo] = useState(null);
  const [copiedRepo, setCopiedRepo] = useState('');
  const [showNewForm, setShowNewForm] = useState(false);

  const evaluations = useMemo(() => {
    const list = research?.evaluations || [];
    return [...list].sort((a, b) => (b.score || 0) - (a.score || 0));
  }, [research]);

  const handleCopyClone = fullName => {
    const cmd = `git clone https://github.com/${fullName}.git`;
    navigator.clipboard?.writeText(cmd);
    setCopiedRepo(fullName);
    onNotify?.(`Copied clone command for ${fullName}`);
    setTimeout(() => setCopiedRepo(prev => (prev === fullName ? '' : prev)), 1800);
  };

  const submitDraft = event => {
    event?.preventDefault();
    const trimmed = ideaDraft.trim();
    if (!trimmed || busy) return;
    onRunResearch?.(trimmed);
    setShowNewForm(false);
  };

  if (!research) {
    return (
      <div className="research-view">
        <div className="research-intake">
          <div className="welcome-icon"><FlaskConical size={20} /></div>
          <div className="eyebrow">DISCOVER BEFORE YOU GENERATE</div>
          <h1>Research open-source foundations first.</h1>
          <p>
            Describe a software idea. ReuseCode decomposes requirements, searches GitHub,
            inspects source and tests with graded evidence (README → SOURCE → TEST → EXECUTION),
            and issues an evidence-backed verdict.
          </p>
          <form className="research-form" onSubmit={submitDraft}>
            <textarea
              className="research-textarea"
              rows={3}
              value={ideaDraft}
              onChange={e => setIdeaDraft(e.target.value)}
              placeholder="Describe the software you want to build (stack, key features, constraints)…"
              onKeyDown={e => {
                if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') submitDraft(e);
              }}
            />
            <div className="research-form-bar">
              <span className="research-form-hint">⌘/Ctrl + Enter to run</span>
              <button className="btn-primary" type="submit" disabled={busy || !ideaDraft.trim()}>
                <Search size={14} />
                {busy ? 'Researching…' : 'Run Research Pipeline'}
              </button>
            </div>
          </form>
          <div className="research-examples">
            <div className="research-examples-label">Try an example idea</div>
            {EXAMPLE_IDEAS.map(example => (
              <button
                key={example}
                type="button"
                className="research-example-btn"
                onClick={() => setIdeaDraft(example)}
              >
                <Sparkles size={13} />
                <span>{example}</span>
              </button>
            ))}
          </div>
        </div>
      </div>
    );
  }

  const plan = research.plan || {};
  const spec = research.spec || {};
  const discovery = research.discovery || {};
  const verdict = plan.recommended_verdict || 'InsufficientEvidence';
  const vSlug = verdictSlug(verdict);
  const features = spec.features || [];
  const missingItems = plan.missing_features || plan.missing_functionality || [];

  return (
    <div className="research-view">
      <div className="research-shell">
        <div className={`verdict-hero v-${vSlug}`}>
          <div className="vh-top">
            <span className="vh-badge">{verdict}</span>
            <div className="vh-stats">
              {discovery.raw_candidates != null && (
                <span>{discovery.raw_candidates} raw → {discovery.deduplicated ?? 0} unique → {evaluations.length} evaluated</span>
              )}
            </div>
            <button
              type="button"
              className="btn-subtle"
              onClick={() => setShowNewForm(v => !v)}
            >
              <Search size={13} /> {showNewForm ? 'Close' : 'New research'}
            </button>
          </div>
          <h1 className="vh-title">{spec.title || 'Reuse Research Report'}</h1>
          {plan.summary && <p className="vh-summary">{plan.summary}</p>}

          <div className="vh-actions">
            {plan.recommended_repository && (
              <>
                <span className="vh-repo">
                  <GitFork size={13} />
                  {plan.recommended_repository}
                  {plan.recommended_commit ? ` @ ${String(plan.recommended_commit).slice(0, 10)}` : ''}
                </span>
                <a
                  className="btn-outline"
                  href={`https://github.com/${plan.recommended_repository}`}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  GitHub <ExternalLink size={12} />
                </a>
                <button
                  type="button"
                  className="btn-outline"
                  onClick={() => handleCopyClone(plan.recommended_repository)}
                >
                  {copiedRepo === plan.recommended_repository ? <Check size={12} /> : <Copy size={12} />}
                  {copiedRepo === plan.recommended_repository ? 'Copied' : 'Copy clone'}
                </button>
              </>
            )}
            <button
              type="button"
              className="btn-primary"
              disabled={busy}
              onClick={() => onImplementPlan?.(research)}
            >
              <Play size={13} />
              {verdict === 'Build' ? 'Scaffold & build in Sprite' : 'Clone & adapt in Sprite'}
            </button>
          </div>

          {showNewForm && (
            <form className="research-form compact" onSubmit={submitDraft}>
              <textarea
                className="research-textarea"
                rows={2}
                value={ideaDraft}
                onChange={e => setIdeaDraft(e.target.value)}
                placeholder="Research another idea…"
              />
              <div className="research-form-bar">
                <span className="research-form-hint">Replaces current findings view for this session</span>
                <button className="btn-primary" type="submit" disabled={busy || !ideaDraft.trim()}>
                  <Search size={13} /> Run Research
                </button>
              </div>
            </form>
          )}
        </div>

        {features.length > 0 && (
          <section className="rf-section">
            <div className="rf-section-head">
              <h2><Layers size={14} /> Parsed Requirements ({features.length})</h2>
            </div>
            <div className="req-chips">
              {features.map((feat, idx) => (
                <span key={`${feat.name}-${idx}`} className={`req-chip pri-${feat.priority || 'medium'}`} title={feat.description || feat.name}>
                  <span>{feat.name}</span>
                  <em className="req-pri">{feat.priority || 'medium'}</em>
                </span>
              ))}
            </div>
          </section>
        )}

        {evaluations.length > 0 && (
          <section className="rf-section">
            <div className="rf-section-head">
              <h2><ShieldCheck size={14} /> Evaluated Candidates ({evaluations.length})</h2>
              <span className="rf-hint">Click any row to inspect file-level evidence</span>
            </div>
            <div className="cand-table-wrap">
              <table className="cand-table">
                <thead>
                  <tr>
                    <th>Repository</th>
                    <th>Score</th>
                    <th>Verdict &amp; License</th>
                    <th>Feature Coverage</th>
                  </tr>
                </thead>
                <tbody>
                  {evaluations.map(ev => {
                    const isOpen = expandedRepo === ev.full_name;
                    const breakdown = ev.feature_breakdown || [];
                    return (
                      <React.Fragment key={ev.full_name}>
                        <tr
                          className={`cand-row ${isOpen ? 'expanded' : ''}`}
                          onClick={() => setExpandedRepo(isOpen ? null : ev.full_name)}
                        >
                          <td>
                            <div className="cand-repo-cell">
                              {isOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                              <div>
                                <a
                                  className="cand-name"
                                  href={ev.url || `https://github.com/${ev.full_name}`}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  onClick={e => e.stopPropagation()}
                                >
                                  {ev.full_name}
                                </a>
                                {ev.activity_summary && <div className="cand-sub">{ev.activity_summary}</div>}
                              </div>
                            </div>
                          </td>
                          <td>
                            <span className="cand-score">{ev.score != null ? Number(ev.score).toFixed(1) : '—'}</span>
                          </td>
                          <td>
                            <div className="cand-meta-cell">
                              <span className={`mini-verdict v-${verdictSlug(ev.verdict)}`}>{ev.verdict}</span>
                              <span className={`license-tag ${ev.license_warning ? 'warn' : ''}`}>
                                {ev.license_spdx || 'Unknown license'}
                                {ev.license_warning && <AlertTriangle size={11} />}
                              </span>
                            </div>
                          </td>
                          <td>
                            <div className="feat-pills">
                              {breakdown.map((f, i) => {
                                const statusSlug = String(f.status || 'missing').toLowerCase();
                                return (
                                  <span
                                    key={`${f.feature_name}-${i}`}
                                    className={`feat-pill st-${statusSlug}`}
                                    title={`${f.evidence_type || 'README'} @ ${f.evidence_location || 'repo'}`}
                                  >
                                    {f.feature_name} · {f.status}
                                  </span>
                                );
                              })}
                            </div>
                          </td>
                        </tr>
                        {isOpen && (
                          <tr className="cand-detail-row">
                            <td colSpan={4}>
                              <div className="cand-detail">
                                <div className="cand-detail-top">
                                  <div>
                                    {ev.verdict_rationale && <p className="cand-rationale">{ev.verdict_rationale}</p>}
                                    {ev.license_warning && (
                                      <div className="cand-warn">
                                        <ShieldAlert size={13} /> {ev.license_warning}
                                      </div>
                                    )}
                                  </div>
                                  <button
                                    type="button"
                                    className="btn-outline"
                                    onClick={() => onDiscussCandidate?.(ev)}
                                  >
                                    Ask agent about {ev.full_name.split('/').at(-1)}
                                  </button>
                                </div>

                                {ev.score_breakdown && Object.keys(ev.score_breakdown).length > 0 && (
                                  <div className="score-breakdown">
                                    {Object.entries(ev.score_breakdown).map(([k, val]) => (
                                      <span key={k} className="score-chip">
                                        {k.replace(/_/g, ' ')}: <b>{Number(val).toFixed(1)}</b>
                                      </span>
                                    ))}
                                  </div>
                                )}

                                {breakdown.length > 0 && (
                                  <div className="evidence-list">
                                    {breakdown.map((f, idx) => (
                                      <div key={`${f.feature_name}-ev-${idx}`} className="evidence-row">
                                        <span className={`feat-pill st-${String(f.status || '').toLowerCase()}`}>
                                          {f.status}
                                        </span>
                                        <span className="ev-feature">{f.feature_name}</span>
                                        <span className={`ev-type ${evidenceBadgeClass(f.evidence_type)}`}>
                                          {f.evidence_type}
                                        </span>
                                        <code className="ev-loc">{f.evidence_location || '—'}</code>
                                        <span className="ev-quote">{f.evidence || ''}</span>
                                      </div>
                                    ))}
                                  </div>
                                )}
                              </div>
                            </td>
                          </tr>
                        )}
                      </React.Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}

        <div className="plan-grid">
          {plan.next_steps?.length > 0 && (
            <div className="plan-card">
              <h3>Next steps</h3>
              <ol>
                {plan.next_steps.map((step, i) => <li key={i}>{step}</li>)}
              </ol>
            </div>
          )}
          {missingItems.length > 0 && (
            <div className="plan-card">
              <h3>Missing functionality</h3>
              <ul>
                {missingItems.map((item, i) => <li key={i}>{item}</li>)}
              </ul>
            </div>
          )}
          {plan.risks?.length > 0 && (
            <div className="plan-card">
              <h3>Risks</h3>
              <ul>
                {plan.risks.map((risk, i) => <li key={i}>{risk}</li>)}
              </ul>
            </div>
          )}
          {plan.license_implications && (
            <div className="plan-card">
              <h3>License implications</h3>
              <p className="plan-license-text">{plan.license_implications}</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
