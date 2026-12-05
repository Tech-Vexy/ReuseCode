import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Bot,
  Check,
  ChevronRight,
  Cpu,
  FlaskConical,
  Folder,
  LoaderCircle,
  MessageSquare,
  PanelRightClose,
  Plus,
  Search,
  Send,
  ShieldCheck,
  X,
} from 'lucide-react';
import { renderMarkdown } from '../utils/markdown.js';
import { shortLabel } from '../utils/storage.js';

function AgentTrace({ thinking, flow, tools }) {
  const hasTrace = Boolean(thinking || (flow && flow.length) || (tools && tools.length));
  if (!hasTrace) return null;

  const stepCount = flow?.length || tools?.length || 0;

  return (
    <details className="agent-trace">
      <summary>
        <ChevronRight size={13} className="trace-chevron" />
        <span>Agent trace</span>
        {stepCount > 0 && <span className="trace-count">{stepCount} steps</span>}
      </summary>
      <div className="agent-trace-body">
        {thinking && (
          <div
            className="trace-thinking md"
            dangerouslySetInnerHTML={{ __html: renderMarkdown(thinking) }}
          />
        )}
        {flow && flow.length > 0 && (
          <div className="trace-flow">
            {flow.map((item, idx) => (
              <div key={idx} className={`trace-row t-${item.type || 'step'}`}>
                {item.type === 'tool_call' ? (
                  <>
                    <span className="trace-kind">CALL</span>
                    <span className="trace-name">{item.name}</span>
                    {item.args && (
                      <span className="trace-detail" title={item.args}>
                        {item.args}
                      </span>
                    )}
                  </>
                ) : item.type === 'tool_result' ? (
                  <>
                    <span className="trace-kind">RES</span>
                    <span className="trace-name">
                      {item.name}
                      {item.outcome && item.outcome !== 'success' ? ` (${item.outcome})` : ''}
                    </span>
                    {item.preview && (
                      <span className="trace-detail" title={item.preview}>
                        {item.preview}
                      </span>
                    )}
                  </>
                ) : (
                  <>
                    <span className="trace-kind">NOTE</span>
                    <span className="trace-detail trace-llm">{item.text || ''}</span>
                  </>
                )}
              </div>
            ))}
          </div>
        )}
        {(!flow || flow.length === 0) && tools && tools.length > 0 && (
          <div className="tool-chips">
            {tools.map((t, i) => (
              <span key={i} className="tool-chip">{t}</span>
            ))}
          </div>
        )}
      </div>
    </details>
  );
}

function tokenAtCursor(value, pos) {
  const left = value.slice(0, pos);
  const match = left.match(/(^|\s)([/#@][^\s]*)$/);
  if (!match) return null;
  const token = match[2];
  return {
    token,
    start: left.length - token.length,
    end: pos,
    kind: token[0],
  };
}

export default function AgentPanel({
  session,
  sessions,
  messages,
  busy,
  busyElapsed,
  activity,
  error,
  input,
  setInput,
  inputRef,
  research,
  researchContext,
  mobileVisible,
  onNewSession,
  onOpenSession,
  onSend,
  onResearchIdea,
  onClearResearchContext,
  onOpenResearchTab,
  onCollapse,
  onNotify,
  width,
}) {
  const endRef = useRef(null);
  const [cmdIndex, setCmdIndex] = useState(0);
  const [paletteInfo, setPaletteInfo] = useState(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, session]);

  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(150, Math.max(54, el.scrollHeight))}px`;
  }, [input, inputRef]);

  const slashCommands = useMemo(
    () => [
      {
        key: '/',
        id: 'research',
        label: '/research',
        desc: 'Run GitHub discovery & fill Research Findings',
        run: rest => {
          if (rest) onResearchIdea(rest);
          else {
            setInput('/research ');
            inputRef.current?.focus();
          }
        },
      },
      {
        key: '/',
        id: 'implement',
        label: '/implement',
        desc: 'Clone & adapt the recommended foundation',
        run: rest => {
          onSend(
            rest ||
              'Implement the recommended foundation: clone it, adapt the highest-priority missing feature, and run tests.'
          );
        },
      },
      {
        key: '/',
        id: 'plan',
        label: '/plan',
        desc: 'Compare candidates and stop at the verdict & plan',
        run: rest => {
          onSend(
            rest
              ? `Plan only — do not implement yet. ${rest}`
              : 'Explore and compare candidates; stop after the verdict and plan.'
          );
        },
      },
      {
        key: '/',
        id: 'new',
        label: '/new',
        desc: 'Start a fresh session',
        run: () => onNewSession(),
      },
      {
        key: '/',
        id: 'clear',
        label: '/clear',
        desc: 'Clear the composer',
        run: () => setInput(''),
      },
    ],
    [onNewSession, onResearchIdea, onSend, setInput, inputRef]
  );

  const paletteItems = useMemo(() => {
    if (!paletteInfo) return [];
    const q = paletteInfo.token.slice(1).toLowerCase();
    if (paletteInfo.kind === '/') {
      return slashCommands.filter(c => !q || c.id.startsWith(q) || c.label.slice(1).startsWith(q));
    }
    if (paletteInfo.kind === '@') {
      const evals = [...(research?.evaluations || [])].sort((a, b) => (b.score || 0) - (a.score || 0));
      const rows = evals
        .filter(ev => !q || String(ev.full_name || '').toLowerCase().includes(q))
        .slice(0, 8)
        .map(ev => ({
          key: '@',
          id: ev.full_name,
          label: `@${ev.full_name}`,
          desc: [ev.verdict, ev.score != null ? `score ${Number(ev.score).toFixed(1)}` : '']
            .filter(Boolean)
            .join(' · '),
          insert: `@${ev.full_name}`,
        }));
      return rows.length
        ? rows
        : [
            {
              key: '@',
              id: '_empty',
              label: '@repository',
              desc: research ? 'No matching candidates' : 'Run research first to mention repos',
              disabled: true,
            },
          ];
    }
    if (paletteInfo.kind === '#') {
      const feats = research?.spec?.features || [];
      const rows = feats
        .filter(f => !q || String(f.name || '').toLowerCase().includes(q))
        .slice(0, 8)
        .map(f => {
          const slug = String(f.name).replace(/\s+/g, '-');
          return {
            key: '#',
            id: f.name,
            label: `#${slug}`,
            desc: `${f.priority || 'medium'} · ${f.name}`,
            insert: `#${slug}`,
          };
        });
      return rows.length
        ? rows
        : [
            {
              key: '#',
              id: '_empty',
              label: '#feature',
              desc: research ? 'No matching requirements' : 'Run research first to mention features',
              disabled: true,
            },
          ];
    }
    return [];
  }, [paletteInfo, slashCommands, research]);

  const refreshPalette = target => {
    const el = target || inputRef.current;
    if (!el) return;
    const info = tokenAtCursor(el.value, el.selectionStart ?? el.value.length);
    setPaletteInfo(info);
    setCmdIndex(0);
  };

  const applyPaletteItem = item => {
    if (!item || item.disabled || !paletteInfo) return;
    if (item.run) {
      const rest = input.slice(paletteInfo.end).trim();
      const cleaned = input.slice(0, paletteInfo.start) + input.slice(paletteInfo.end).replace(/^\s+/, '');
      setInput(cleaned);
      setPaletteInfo(null);
      item.run(rest);
      return;
    }
    if (item.insert) {
      const before = input.slice(0, paletteInfo.start);
      const after = input.slice(paletteInfo.end);
      const needsSpace = after && !/^\s/.test(after);
      const next = `${before}${item.insert}${needsSpace ? ' ' : ''}${after}`;
      const caret = before.length + item.insert.length + (needsSpace ? 1 : 0);
      setInput(next);
      setPaletteInfo(null);
      requestAnimationFrame(() => {
        if (!inputRef.current) return;
        inputRef.current.focus();
        inputRef.current.setSelectionRange(caret, caret);
      });
    }
  };

  const handleComposerSend = () => {
    const trimmed = input.trim();
    if (!trimmed || busy) return;
    setPaletteInfo(null);
    const slashMatch = trimmed.match(/^\/(research|implement|plan|new|clear)(?:\s+(.*))?$/i);
    if (slashMatch) {
      const cmd = slashMatch[1].toLowerCase();
      const rest = (slashMatch[2] || '').trim();
      if (cmd === 'new') {
        setInput('');
        onNewSession();
        return;
      }
      if (cmd === 'clear') {
        setInput('');
        return;
      }
      if (cmd === 'research') {
        if (!rest) {
          setInput('/research ');
          return;
        }
        setInput('');
        onResearchIdea(rest);
        return;
      }
      if (cmd === 'implement') {
        setInput('');
        onSend(
          rest ||
            'Implement the recommended foundation: clone it, adapt the highest-priority missing feature, and run tests.'
        );
        return;
      }
      if (cmd === 'plan') {
        setInput('');
        onSend(
          rest
            ? `Plan only — do not implement yet. ${rest}`
            : 'Explore and compare candidates; stop after the verdict and plan.'
        );
        return;
      }
    }
    onSend(trimmed);
  };

  const handleKeyDown = event => {
    if (paletteInfo && paletteItems.length > 0) {
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        setCmdIndex(i => Math.min(paletteItems.length - 1, i + 1));
        return;
      }
      if (event.key === 'ArrowUp') {
        event.preventDefault();
        setCmdIndex(i => Math.max(0, i - 1));
        return;
      }
      if (event.key === 'Enter' || event.key === 'Tab') {
        const chosen = paletteItems[cmdIndex];
        if (chosen && !chosen.disabled) {
          event.preventDefault();
          applyPaletteItem(chosen);
          return;
        }
      }
      if (event.key === 'Escape') {
        event.preventDefault();
        setPaletteInfo(null);
        return;
      }
    }

    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      handleComposerSend();
    }
  };

  const handleConversationClick = event => {
    const copyBtn = event.target.closest?.('.md-copy-btn');
    if (!copyBtn) return;
    const code = copyBtn.closest('.md-codewrap')?.querySelector('code');
    if (code && navigator.clipboard) {
      navigator.clipboard.writeText(code.textContent || '');
      copyBtn.textContent = 'Copied';
      onNotify?.('Copied code snippet');
      setTimeout(() => {
        copyBtn.textContent = 'Copy';
      }, 1500);
    }
  };

  const currentSessionTitle = sessions.find(s => s.id === session)?.title || 'Current task';

  return (
    <aside
      className={`agent-panel ${mobileVisible ? 'mobile-visible' : ''}`}
      style={width ? { width } : undefined}
    >
      <div className="agent-header">
        <div className="agent-title-icon">
          <Bot size={16} />
        </div>
        <div className="agent-title">
          <b>ReuseCode Agent</b>
          <span>{busy ? `Working in Sprite · ${busyElapsed}s` : 'Discover before you generate'}</span>
        </div>
        <button className="icon-button small" title="Hide agent panel" onClick={onCollapse}>
          <PanelRightClose size={16} />
        </button>
      </div>

      <div className="agent-session">
        <MessageSquare size={14} className="session-icon" />
        <select
          className="session-current"
          aria-label="Active session"
          value={session}
          onChange={event => onOpenSession(event.target.value)}
        >
          <option value={session}>{shortLabel(currentSessionTitle)}</option>
          {sessions
            .filter(item => item.id !== session)
            .map(item => (
              <option key={item.id} value={item.id}>
                {shortLabel(item.title || item.id)}
              </option>
            ))}
        </select>
        <button className="new-session-btn" title="New session" onClick={onNewSession}>
          <Plus size={14} /> New
        </button>
      </div>

      <div className="conversation" onClick={handleConversationClick}>
        {messages.map((m, i) => (
          <div key={`${session}-${i}`} className={`message ${m.role} ${m.kind || ''}`}>
            {m.role === 'assistant' && (
              <div className="message-avatar">
                <Bot size={14} />
              </div>
            )}
            <div className="message-body">
              {m.pending ? (
                <div className="thinking">
                  <LoaderCircle size={14} className="spin" />
                  <span>Working in Sprite{busyElapsed > 0 ? ` · ${busyElapsed}s` : '…'}</span>
                </div>
              ) : m.role === 'assistant' ? (
                <>
                  <AgentTrace thinking={m.thinking} flow={m.flow} tools={m.tools} />
                  <div
                    className="message-text md"
                    dangerouslySetInnerHTML={{ __html: renderMarkdown(m.content) }}
                  />
                </>
              ) : (
                <div className="message-text">{m.content}</div>
              )}
              {m.role === 'assistant' && !m.pending && i > 0 && (
                <div className="message-meta">
                  {m.kind === 'error' ? (
                    <span className="error-label">Needs attention</span>
                  ) : (
                    <>
                      <Check size={12} />
                      <span>ReuseCode</span>
                      {m.model && (
                        <span className="meta-model">
                          <Cpu size={11} /> {m.model.split('/').at(-1)}
                          {m.fallbackUsed ? ' (fallback)' : ''}
                        </span>
                      )}
                    </>
                  )}
                </div>
              )}
            </div>
            {m.role === 'user' && <div className="user-avatar">You</div>}
          </div>
        ))}
        <div ref={endRef} />
      </div>

      {researchContext && (
        <div className="plan-context">
          <div className="plan-context-head">
            <button type="button" className="plan-context-link" onClick={onOpenResearchTab}>
              <FlaskConical size={13} />
              <span>Research plan attached to next message</span>
            </button>
            <button
              type="button"
              className="plan-context-close"
              title="Detach research plan from next message"
              onClick={onClearResearchContext}
            >
              <X size={13} />
            </button>
          </div>
          <span>Your next prompt continues with the verdict and plan from the Research tab.</span>
        </div>
      )}

      {activity.length > 0 && (
        <div className="activity-card">
          <div className="activity-card-title">
            <span className={`live-dot ${busy ? 'pulse' : ''}`} />
            {busy ? 'LIVE ACTIVITY' : 'LAST TURN'}
          </div>
          {activity.slice(-4).map((item, i) => (
            <div className="activity-row" key={i}>
              {busy && i === activity.slice(-4).length - 1 ? (
                <LoaderCircle size={12} className="spin" />
              ) : (
                <Check size={12} />
              )}
              <span>{item.message}</span>
            </div>
          ))}
        </div>
      )}

      {error && <div className="inline-error">{error}</div>}

      <div className="composer-wrap">
        {paletteInfo && (
          <div className="composer-palette" role="listbox" aria-label="Composer shortcuts">
            <div className="composer-palette-head">
              {paletteInfo.kind === '/'
                ? 'Commands'
                : paletteInfo.kind === '@'
                ? 'Candidates from findings'
                : 'Requirements from findings'}
            </div>
            <div className="composer-palette-list">
              {paletteItems.map((item, idx) => (
                <button
                  key={item.id}
                  type="button"
                  disabled={item.disabled}
                  className={`composer-palette-item ${idx === cmdIndex ? 'active' : ''}`}
                  onMouseDown={e => {
                    e.preventDefault();
                    applyPaletteItem(item);
                  }}
                >
                  <span className="cp-label">{item.label}</span>
                  <span className="cp-desc">{item.desc}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="composer">
          <textarea
            ref={inputRef}
            className="agent-input"
            value={input}
            onChange={e => {
              setInput(e.target.value);
              refreshPalette(e.target);
            }}
            onClick={e => refreshPalette(e.target)}
            onKeyDown={handleKeyDown}
            placeholder="Describe an idea or ask to edit code…  (/ commands, @ repos, # features)"
            rows={2}
          />
          <div className="composer-tools">
            <span className="context-pill" title="Connected to your Sprite workspace">
              <Folder size={13} />
              <span>Workspace</span>
            </span>
            <span className="composer-spacer" />
            <button
              type="button"
              className="research-action-btn"
              onClick={() => onResearchIdea(input.trim())}
              disabled={busy || !input.trim()}
              title="Run the deterministic discovery & evidence pipeline first"
            >
              <Search size={13} />
              <span>Research first</span>
            </button>
            <button
              type="button"
              className="send-button"
              disabled={busy || !input.trim()}
              onClick={handleComposerSend}
              title="Send message (Enter)"
            >
              {busy ? <LoaderCircle size={15} className="spin" /> : <Send size={15} />}
            </button>
          </div>
        </div>
        <div className="composer-foot">
          <span>
            <ShieldCheck size={12} /> Runs inside Fly.io Sprite
          </span>
          <span className="composer-shortcuts">Enter send · Shift+Enter newline · / @ #</span>
        </div>
      </div>
    </aside>
  );
}
