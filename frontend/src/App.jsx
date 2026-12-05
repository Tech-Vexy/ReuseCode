import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  Bot,
  Check,
  ChevronDown,
  ChevronRight,
  Circle,
  Code2,
  Command,
  Copy,
  FileCode2,
  FileJson,
  FileText,
  FlaskConical,
  Folder,
  MessageSquare,
  Moon,
  PanelBottom,
  PanelLeft,
  PanelRight,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Settings2,
  Sparkles,
  Sun,
  Terminal as TerminalIcon,
  WandSparkles,
  X,
} from 'lucide-react';
import AgentPanel from './components/AgentPanel.jsx';
import CodeEditor from './components/CodeEditor.jsx';
import CommandPalette from './components/CommandPalette.jsx';
import ResearchView from './components/ResearchView.jsx';
import SpriteTerminal from './components/SpriteTerminal.jsx';
import { LANG_LABEL, langFor } from './utils/markdown.js';
import {
  baseName,
  loadEditorState,
  makeSessionId,
  readJsonStorage,
  readTextStorage,
  sortWorkspaceEntries,
  writeJsonStorage,
  writeTextStorage,
} from './utils/storage.js';

const INITIAL_MESSAGES = [
  {
    role: 'assistant',
    content:
      'Your Sprite-backed workspace is ready. Research an idea first (`Research first` or `/research`), or ask me to inspect and adapt files in your workspace.',
    kind: 'welcome',
  },
];

function fileIcon(path) {
  const ext = (path.split('.').at(-1) || '').toLowerCase();
  if (ext === 'json' || ext === 'jsonc') return <FileJson size={14} />;
  if (['md', 'markdown', 'txt', 'rst'].includes(ext)) return <FileText size={14} />;
  return <FileCode2 size={14} />;
}

export default function App() {
  const [session, setSession] = useState(() => {
    const existing = readTextStorage('rc-session', '');
    if (existing) return existing;
    const created = makeSessionId();
    writeTextStorage('rc-session', created);
    return created;
  });

  const [messages, setMessages] = useState(() =>
    readJsonStorage(`rc-ui-${session}`, INITIAL_MESSAGES)
  );
  const [sessions, setSessions] = useState([]);
  const [input, setInput] = useState('');
  const [welcomeIdea, setWelcomeIdea] = useState('');
  const [busy, setBusy] = useState(false);
  const [busyElapsed, setBusyElapsed] = useState(0);
  const [activity, setActivity] = useState([]);
  const [lastTrace, setLastTrace] = useState({ thinking: '', flow: [], tools: [] });

  const [sprite, setSprite] = useState('Connecting');
  const [spriteInfo, setSpriteInfo] = useState({ name: '', url: '' });
  const [model, setModel] = useState('AI agent');
  const [modelFallback, setModelFallback] = useState(false);

  const [workspaceRef, setWorkspaceRef] = useState(() =>
    readJsonStorage(`rc-workspace-${session}`, null)
  );
  const [editorState, setEditorState] = useState(() => loadEditorState(session));
  const [activeFile, setActiveFile] = useState(() => loadEditorState(session).open?.at(-1) || null);
  const [activeView, setActiveView] = useState(() =>
    loadEditorState(session).open?.at(-1) ? 'file' : 'welcome'
  );
  const [cursor, setCursor] = useState({ line: 1, col: 1 });
  const [workspaceEntries, setWorkspaceEntries] = useState([]);
  const [saving, setSaving] = useState(false);
  const [fileError, setFileError] = useState('');
  const [expandedDirs, setExpandedDirs] = useState(new Set());
  const [searchOpen, setSearchOpen] = useState(false);
  const [fileSearch, setFileSearch] = useState('');
  const [creatingFile, setCreatingFile] = useState(false);
  const [newFilePath, setNewFilePath] = useState('');

  const [terminalStatus, setTerminalStatus] = useState('Connecting');
  const [terminalReconnectKey, setTerminalReconnectKey] = useState(0);
  const [terminalHeight, setTerminalHeight] = useState(
    () => Number(readTextStorage('rc-terminal-height', '210')) || 210
  );
  const [explorerWidth, setExplorerWidth] = useState(
    () => Number(readTextStorage('rc-explorer-width', '240')) || 240
  );
  const [agentWidth, setAgentWidth] = useState(
    () => Number(readTextStorage('rc-agent-width', '380')) || 380
  );

  const [terminalOpen, setTerminalOpen] = useState(true);
  const [bottomTab, setBottomTab] = useState('terminal');
  const [explorerOpen, setExplorerOpen] = useState(true);
  const [agentOpen, setAgentOpen] = useState(true);
  const [mobilePanel, setMobilePanel] = useState('agent');

  const [research, setResearch] = useState(() =>
    readJsonStorage(`rc-research-${session}`, null)
  );
  const [researchContext, setResearchContext] = useState(() =>
    readTextStorage(`rc-research-context-${session}`, '')
  );
  const [error, setError] = useState('');

  const [theme, setTheme] = useState(() => {
    const saved = readTextStorage('rc-theme', 'dark');
    return saved === 'light' ? 'light' : 'dark';
  });
  const [editorFontSize, setEditorFontSize] = useState(
    () => Number(readTextStorage('rc-editor-font', '13')) || 13
  );
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [confirmClosePath, setConfirmClosePath] = useState(null);
  const [toast, setToast] = useState('');

  const agentInputRef = useRef(null);
  const toastTimerRef = useRef(null);
  const settingsRef = useRef(null);

  const notify = useCallback(message => {
    setToast(message);
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => setToast(''), 2400);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    writeTextStorage('rc-theme', theme);
  }, [theme]);

  useEffect(() => {
    writeTextStorage('rc-editor-font', editorFontSize);
  }, [editorFontSize]);

  useEffect(() => {
    writeTextStorage('rc-terminal-height', terminalHeight);
  }, [terminalHeight]);

  useEffect(() => {
    writeTextStorage('rc-explorer-width', explorerWidth);
  }, [explorerWidth]);

  useEffect(() => {
    writeTextStorage('rc-agent-width', agentWidth);
  }, [agentWidth]);

  useEffect(() => {
    if (!busy) {
      setBusyElapsed(0);
      return undefined;
    }
    const started = Date.now();
    const timer = window.setInterval(() => {
      setBusyElapsed(Math.floor((Date.now() - started) / 1000));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [busy]);

  const refreshWorkspace = useCallback(
    async (targetSession = session) => {
      try {
        const query = new URLSearchParams({ session_id: targetSession });
        const response = await fetch(`/api/workspace/files?${query}`);
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Could not load Sprite workspace');
        const entries = sortWorkspaceEntries(data.files || []);
        setWorkspaceEntries(entries);
        setExpandedDirs(new Set(entries.filter(e => e.type === 'directory').map(e => e.path)));
        setFileError('');
      } catch (err) {
        setFileError(err.message);
      }
    },
    [session]
  );

  useEffect(() => {
    writeTextStorage('rc-session', session);
  }, [session]);

  useEffect(() => {
    if (workspaceRef) writeJsonStorage(`rc-workspace-${session}`, workspaceRef);
  }, [workspaceRef, session]);

  useEffect(() => {
    writeJsonStorage(`rc-editor-${session}`, editorState);
  }, [editorState, session]);

  useEffect(() => {
    writeJsonStorage(`rc-ui-${session}`, messages);
  }, [messages, session]);

  useEffect(() => {
    fetch('/api/sessions')
      .then(r => r.json())
      .then(d => setSessions(d.sessions || []))
      .catch(() => {});
    fetch('/api/warmup')
      .then(r => r.json())
      .then(d => {
        setSprite(d.ok ? 'Active' : 'Available');
        setSpriteInfo({ name: d.sprite || '', url: d.url || '' });
      })
      .catch(() => setSprite('Available'));
  }, []);

  useEffect(() => {
    refreshWorkspace(session);
  }, [session, refreshWorkspace]);

  useEffect(() => {
    let ended = false;
    const heartbeat = () =>
      fetch('/api/session/heartbeat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: session }),
      })
        .then(async response => {
          const data = await response.json();
          if (!response.ok) throw new Error(data.error || 'Sprite session lease failed');
          return data;
        })
        .then(data => {
          if (!ended && data.ok) setSprite('Active');
          if (!ended && !data.ok) setSprite('Reconnecting');
        })
        .catch(() => {
          if (!ended) setSprite('Reconnecting');
        });
    heartbeat();
    const timer = window.setInterval(heartbeat, 60_000);
    const release = () =>
      fetch('/api/session/end', {
        method: 'POST',
        keepalive: true,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: session }),
      }).catch(() => {});
    window.addEventListener('pagehide', release);
    return () => {
      ended = true;
      window.clearInterval(timer);
      window.removeEventListener('pagehide', release);
      release();
    };
  }, [session]);

  useEffect(() => {
    if (!settingsOpen) return undefined;
    const onDown = event => {
      if (settingsRef.current && !settingsRef.current.contains(event.target)) {
        setSettingsOpen(false);
      }
    };
    const onKey = event => {
      if (event.key === 'Escape') setSettingsOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    window.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      window.removeEventListener('keydown', onKey);
    };
  }, [settingsOpen]);

  useEffect(() => {
    const onGlobalKeyDown = event => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setPaletteOpen(v => !v);
      } else if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'b') {
        event.preventDefault();
        setExplorerOpen(v => !v);
      } else if ((event.metaKey || event.ctrlKey) && event.key === '`') {
        event.preventDefault();
        setTerminalOpen(v => !v);
      }
    };
    window.addEventListener('keydown', onGlobalKeyDown);
    return () => window.removeEventListener('keydown', onGlobalKeyDown);
  }, []);

  const beginVerticalResize = event => {
    event.preventDefault();
    const startY = event.clientY;
    const startHeight = terminalHeight;
    const move = next =>
      setTerminalHeight(Math.max(120, Math.min(window.innerHeight * 0.65, startHeight + startY - next.clientY)));
    const finish = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', finish);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', finish, { once: true });
  };

  const beginHorizontalResize = (side, event) => {
    event.preventDefault();
    const startX = event.clientX;
    const startWidth = side === 'explorer' ? explorerWidth : agentWidth;
    const move = next => {
      const delta = next.clientX - startX;
      if (side === 'explorer') {
        setExplorerWidth(Math.max(180, Math.min(420, startWidth + delta)));
      } else {
        setAgentWidth(Math.max(290, Math.min(620, startWidth - delta)));
      }
    };
    const finish = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', finish);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', finish, { once: true });
  };

  const newSession = useCallback(() => {
    const next = makeSessionId();
    setSession(next);
    setMessages(INITIAL_MESSAGES);
    setActivity([]);
    setLastTrace({ thinking: '', flow: [], tools: [] });
    setWorkspaceRef(null);
    setResearch(null);
    setResearchContext('');
    setEditorState({ open: [], files: {} });
    setActiveFile(null);
    setActiveView('welcome');
    setCursor({ line: 1, col: 1 });
    setError('');
    notify('Started new session');
  }, [notify]);

  const openSession = useCallback(
    next => {
      if (!next || next === session) return;
      setSession(next);
      setMessages(readJsonStorage(`rc-ui-${next}`, INITIAL_MESSAGES));
      setActivity([]);
      setLastTrace({ thinking: '', flow: [], tools: [] });
      setWorkspaceRef(readJsonStorage(`rc-workspace-${next}`, null));
      setResearchContext(readTextStorage(`rc-research-context-${next}`, ''));
      const savedResearch = readJsonStorage(`rc-research-${next}`, null);
      setResearch(savedResearch);
      const editor = loadEditorState(next);
      setEditorState(editor);
      const lastOpen = editor.open?.at(-1) || null;
      setActiveFile(lastOpen);
      setActiveView(lastOpen ? 'file' : savedResearch ? 'research' : 'welcome');
      setCursor({ line: 1, col: 1 });
      setMobilePanel('agent');
    },
    [session]
  );

  const activateFile = path => {
    setActiveFile(path);
    setActiveView('file');
    setCursor({ line: 1, col: 1 });
    setMobilePanel('editor');
  };

  const openFile = useCallback(
    async path => {
      setFileError('');
      const cached = editorState.files?.[path];
      if (cached) {
        setEditorState(current => ({
          ...current,
          open: current.open.includes(path) ? current.open : [...current.open, path],
        }));
        activateFile(path);
        return;
      }
      try {
        const query = new URLSearchParams({ session_id: session, path });
        const response = await fetch(`/api/workspace/read?${query}`);
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Could not open file');
        setEditorState(current => ({
          open: current.open.includes(path) ? current.open : [...current.open, path],
          files: { ...current.files, [path]: { content: data.content, saved: data.content } },
        }));
        activateFile(path);
      } catch (err) {
        setFileError(err.message);
      }
    },
    [editorState.files, session]
  );

  const submitNewFile = event => {
    event.preventDefault();
    const path = newFilePath.trim().replace(/^\/+/, '');
    if (!path) return;
    setEditorState(current => ({
      open: current.open.includes(path) ? current.open : [...current.open, path],
      files: { ...current.files, [path]: current.files[path] || { content: '', saved: null } },
    }));
    setFileError('');
    setNewFilePath('');
    setCreatingFile(false);
    activateFile(path);
  };

  const performCloseFile = useCallback(
    path => {
      setEditorState(current => {
        const open = current.open.filter(item => item !== path);
        const files = { ...current.files };
        delete files[path];
        return { open, files };
      });
      if (activeFile === path) {
        const remaining = (editorState.open || []).filter(item => item !== path);
        const nextFile = remaining.at(-1) || null;
        setActiveFile(nextFile);
        setActiveView(nextFile ? 'file' : research ? 'research' : 'welcome');
      }
    },
    [activeFile, editorState.open, research]
  );

  const requestCloseFile = (path, event) => {
    event?.stopPropagation();
    const buffer = editorState.files?.[path];
    if (buffer && buffer.content !== buffer.saved) {
      setConfirmClosePath(path);
      return;
    }
    performCloseFile(path);
  };

  const updateFileContent = value => {
    if (!activeFile) return;
    setEditorState(current => ({
      ...current,
      files: { ...current.files, [activeFile]: { ...current.files[activeFile], content: value } },
    }));
  };

  const revertActiveFile = () => {
    if (!activeFile) return;
    const buffer = editorState.files?.[activeFile];
    if (!buffer || buffer.saved == null || buffer.content === buffer.saved) return;
    updateFileContent(buffer.saved);
    notify(`Reverted ${baseName(activeFile)}`);
  };

  const saveFile = useCallback(async () => {
    const buffer = activeFile ? editorState.files?.[activeFile] : null;
    if (!activeFile || !buffer || buffer.content === buffer.saved || saving) return;
    setSaving(true);
    setFileError('');
    try {
      const response = await fetch('/api/workspace/write', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: session, path: activeFile, content: buffer.content }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Could not save file');
      setEditorState(current => ({
        ...current,
        files: { ...current.files, [activeFile]: { ...current.files[activeFile], saved: buffer.content } },
      }));
      notify(`Saved ${baseName(activeFile)}`);
      await refreshWorkspace();
    } catch (err) {
      setFileError(err.message);
    } finally {
      setSaving(false);
    }
  }, [activeFile, editorState.files, notify, refreshWorkspace, saving, session]);

  const send = useCallback(
    async textOverride => {
      const prompt = (textOverride ?? input).trim();
      if (!prompt || busy) return;
      const context = researchContext;
      const agentPrompt = context
        ? `${prompt}\n\nUse this research and implementation plan from earlier in this same session:\n${context}`
        : prompt;
      if (context) {
        setResearchContext('');
        writeTextStorage(`rc-research-context-${session}`, null);
      }
      setInput('');
      setBusy(true);
      setError('');
      setActivity([{ stage: 'sprite', message: 'Starting coding agent inside your Sprite…' }]);
      setAgentOpen(true);
      setMessages(current => [
        ...current,
        { role: 'user', content: prompt },
        { role: 'assistant', content: '', pending: true },
      ]);

      let history = readTextStorage(`rc-history-${session}`, '');
      try {
        const response = await fetch('/api/chat', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            message: agentPrompt,
            message_history: history,
            session_id: session,
            workspace_ref: workspaceRef,
          }),
        });
        if (!response.ok) {
          const data = await response.json().catch(() => ({}));
          throw new Error(data.error || `Agent request failed (${response.status})`);
        }
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        let answer = '';
        let tools = [];
        let thinking = '';
        let flow = [];
        let usedModel = '';
        let fallbackUsed = false;
        let done = false;

        while (!done) {
          const part = await reader.read();
          done = part.done;
          buffer += decoder.decode(part.value || new Uint8Array(), { stream: !done });
          let cut;
          while ((cut = buffer.indexOf('\n\n')) !== -1) {
            const block = buffer.slice(0, cut);
            buffer = buffer.slice(cut + 2);
            for (const line of block.split('\n')) {
              if (!line.startsWith('data: ')) continue;
              let event;
              try {
                event = JSON.parse(line.slice(6));
              } catch {
                continue;
              }
              if (event.stage === 'heartbeat') continue;
              if (event.stage === 'tool' || event.stage === 'sprite' || event.stage === 'error') {
                setActivity(current => [...current, { stage: event.stage, message: event.message }]);
              }
              if (event.stage === 'done') {
                answer = event.response || 'Done.';
                usedModel = event.model || 'AI agent';
                fallbackUsed = Boolean(event.fallback_used);
                setModel(usedModel);
                setModelFallback(fallbackUsed);
                thinking = event.thinking || '';
                flow = Array.isArray(event.flow) ? event.flow : [];
                tools = Array.isArray(event.tool_calls) ? event.tool_calls : [];
                if (event.workspace_ref) {
                  setWorkspaceRef(event.workspace_ref);
                  writeJsonStorage(`rc-workspace-${session}`, event.workspace_ref);
                }
                if (event.message_history) {
                  writeTextStorage(`rc-history-${session}`, event.message_history);
                }
                setActivity(tools.map(message => ({ stage: 'tool', message })));
                setLastTrace({ thinking, flow, tools });
              }
              if (event.stage === 'error') throw new Error(event.message || 'Agent error');
            }
          }
        }

        setMessages(current =>
          current.map((message, index) =>
            index === current.length - 1
              ? {
                  role: 'assistant',
                  content: answer,
                  kind: 'reply',
                  model: usedModel,
                  fallbackUsed,
                  thinking,
                  flow,
                  tools,
                }
              : message
          )
        );
        setSprite('Active');
        refreshWorkspace();
        fetch('/api/sessions')
          .then(r => r.json())
          .then(d => setSessions(d.sessions || []))
          .catch(() => {});
      } catch (err) {
        if (context) {
          setResearchContext(context);
          writeTextStorage(`rc-research-context-${session}`, context);
        }
        setError(err.message || 'Could not reach the agent');
        setMessages(current =>
          current.map((message, index) =>
            index === current.length - 1
              ? { role: 'assistant', content: `I couldn't complete that request. ${err.message}`, kind: 'error' }
              : message
          )
        );
      } finally {
        setBusy(false);
      }
    },
    [busy, input, refreshWorkspace, researchContext, session, workspaceRef]
  );

  const researchIdea = useCallback(
    async textOverride => {
      const prompt = (textOverride ?? input).trim();
      if (!prompt || busy) return;
      if (!textOverride) setInput('');
      setBusy(true);
      setError('');
      setActivity([{ stage: 'sprite', message: 'Running GitHub discovery & evidence evaluation…' }]);
      setActiveView('research');
      setMobilePanel('editor');
      setMessages(current => [
        ...current,
        { role: 'user', content: `/research ${prompt}` },
        { role: 'assistant', content: 'Researching candidates and grading evidence…', pending: true },
      ]);
      try {
        const r = await fetch('/api/run', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ idea: prompt, implement: false }),
        });
        const d = await r.json();
        if (!r.ok) throw new Error(d.error || `Research failed (${r.status})`);
        setResearch(d.report || null);
        writeJsonStorage(`rc-research-${session}`, d.report || null);
        const plan = d.report?.plan;
        const ctx = [
          `Original request: ${prompt}`,
          plan?.recommended_verdict ? `Recommended verdict: ${plan.recommended_verdict}` : '',
          plan?.recommended_repository
            ? `Recommended repository: ${plan.recommended_repository}${
                plan.recommended_commit ? ` @ ${plan.recommended_commit}` : ''
              }`
            : '',
          plan?.summary ? `Research summary: ${plan.summary}` : '',
          plan?.next_steps?.length
            ? `Plan:\n${plan.next_steps.map((step, i) => `${i + 1}. ${step}`).join('\n')}`
            : '',
          plan?.risks?.length ? `Risks to account for:\n${plan.risks.map(risk => `- ${risk}`).join('\n')}` : '',
        ]
          .filter(Boolean)
          .join('\n');
        setResearchContext(ctx);
        writeTextStorage(`rc-research-context-${session}`, ctx);

        const verdictLabel = plan?.recommended_verdict || 'Report';
        const repoPart = plan?.recommended_repository ? ` (${plan.recommended_repository})` : '';
        const summary =
          plan?.summary ||
          `Research complete — verdict: ${verdictLabel}${repoPart}. Inspect full evidence in the Research tab.`;
        setMessages(current =>
          current.map((m, i) =>
            i === current.length - 1 ? { role: 'assistant', content: `**Verdict: ${verdictLabel}**${repoPart}\n\n${summary}`, kind: 'reply' } : m
          )
        );
        setActivity([{ stage: 'tool', message: `Research verdict: ${verdictLabel}${repoPart}` }]);
        setSprite('Active');
        notify(`Research complete: ${verdictLabel}`);
      } catch (err) {
        setError(err.message);
        setMessages(current =>
          current.map((m, i) =>
            i === current.length - 1
              ? { role: 'assistant', content: `Research failed. ${err.message}`, kind: 'error' }
              : m
          )
        );
      } finally {
        setBusy(false);
      }
    },
    [busy, input, notify, session]
  );

  const openFiles = editorState.open || [];
  const fileStates = editorState.files || {};
  const activeBuffer = activeFile ? fileStates[activeFile] : null;
  const editorContent = activeBuffer?.content ?? '';
  const isDirty = Boolean(activeFile && activeBuffer && activeBuffer.content !== activeBuffer.saved);

  const visibleEntries = useMemo(() => {
    const q = fileSearch.trim().toLowerCase();
    return workspaceEntries.filter(entry => {
      if (q) return entry.path.toLowerCase().includes(q);
      const parentDirs = entry.path.split('/').slice(0, -1);
      let parent = '';
      return parentDirs.every(part => {
        parent = parent ? `${parent}/${part}` : part;
        return expandedDirs.has(parent);
      });
    });
  }, [workspaceEntries, fileSearch, expandedDirs]);

  const paletteCommands = useMemo(
    () => [
      { id: 'cmd-research', label: 'Open Research Findings', hint: 'Discovery & verdict board', run: () => setActiveView('research') },
      { id: 'cmd-welcome', label: 'Open Welcome Screen', hint: 'Quick actions & idea intake', run: () => setActiveView('welcome') },
      { id: 'cmd-new-session', label: 'Start New Session', hint: 'Fresh Sprite workspace task', run: newSession },
      { id: 'cmd-refresh', label: 'Refresh Workspace Files', hint: 'Reload Sprite file tree', run: () => refreshWorkspace() },
      { id: 'cmd-save', label: 'Save Active File', hint: 'Write buffer to Sprite', shortcut: '⌘S', run: saveFile },
      { id: 'cmd-toggle-explorer', label: 'Toggle Explorer Sidebar', shortcut: '⌘B', run: () => setExplorerOpen(v => !v) },
      { id: 'cmd-toggle-terminal', label: 'Toggle Bottom Terminal', shortcut: '⌘`', run: () => setTerminalOpen(v => !v) },
      { id: 'cmd-toggle-agent', label: 'Toggle Agent Panel', run: () => setAgentOpen(v => !v) },
      {
        id: 'cmd-toggle-theme',
        label: theme === 'dark' ? 'Switch to Light Lab Theme' : 'Switch to Dark Slate Theme',
        run: () => setTheme(t => (t === 'dark' ? 'light' : 'dark')),
      },
    ],
    [newSession, refreshWorkspace, saveFile, theme]
  );

  const currentSessionTitle = sessions.find(s => s.id === session)?.title || 'Sprite workspace';

  return (
    <div className="ide">
      <header className="titlebar">
        <div className="brand">
          <span className="brand-mark">
            <Code2 size={16} />
          </span>
          <strong>ReuseCode</strong>
          <span className="brand-divider" />
          <span className="workspace-name" title={spriteInfo.name ? `Sprite: ${spriteInfo.name}` : 'Sprite workspace'}>
            {currentSessionTitle}
          </span>
        </div>

        <div className="title-center">
          <span
            className="sprite-pill"
            title={spriteInfo.name ? `Sprite ${spriteInfo.name} (${sprite})` : `Sprite: ${sprite}`}
          >
            <span className={`dot ${sprite === 'Connecting' ? 'pulse' : sprite === 'Reconnecting' ? 'warn' : ''}`} />
            <span>Sprite</span>
            <b>{sprite}</b>
          </span>
          <span className={`model-pill ${modelFallback ? 'fallback' : ''}`} title={modelFallback ? `Fallback model: ${model}` : `Model: ${model}`}>
            <Sparkles size={12} />
            {model.split('/').at(-1)}
          </span>
        </div>

        <div className="title-actions">
          <button
            type="button"
            className="cmd-trigger"
            onClick={() => setPaletteOpen(true)}
            title="Command palette (⌘K / Ctrl+K)"
          >
            <Command size={13} />
            <span>Commands</span>
            <kbd className="kbd">⌘K</kbd>
          </button>
          <button
            type="button"
            className="icon-button"
            title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
            onClick={() => setTheme(t => (t === 'dark' ? 'light' : 'dark'))}
          >
            {theme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}
          </button>
          <div className="settings-anchor" ref={settingsRef}>
            <button
              type="button"
              className={`icon-button ${settingsOpen ? 'active' : ''}`}
              title="Editor preferences & shortcuts"
              onClick={() => setSettingsOpen(v => !v)}
            >
              <Settings2 size={16} />
            </button>
            {settingsOpen && (
              <div className="settings-popover" role="dialog" aria-label="Workspace preferences">
                <div className="settings-head">
                  <span>Workspace Preferences</span>
                  <button type="button" className="icon-button small" onClick={() => setSettingsOpen(false)}>
                    <X size={14} />
                  </button>
                </div>
                <div className="settings-row">
                  <span>Theme</span>
                  <div className="segmented">
                    <button type="button" className={theme === 'dark' ? 'active' : ''} onClick={() => setTheme('dark')}>
                      Dark
                    </button>
                    <button type="button" className={theme === 'light' ? 'active' : ''} onClick={() => setTheme('light')}>
                      Light
                    </button>
                  </div>
                </div>
                <div className="settings-row">
                  <span>Editor font</span>
                  <div className="segmented">
                    {[12, 13, 14, 15].map(sz => (
                      <button
                        key={sz}
                        type="button"
                        className={editorFontSize === sz ? 'active' : ''}
                        onClick={() => setEditorFontSize(sz)}
                      >
                        {sz}px
                      </button>
                    ))}
                  </div>
                </div>
                <div className="settings-shortcuts">
                  <div><span>Command palette</span><kbd className="kbd">⌘K</kbd></div>
                  <div><span>Save active file</span><kbd className="kbd">⌘S</kbd></div>
                  <div><span>Toggle explorer</span><kbd className="kbd">⌘B</kbd></div>
                  <div><span>Toggle terminal</span><kbd className="kbd">⌘`</kbd></div>
                </div>
              </div>
            )}
          </div>
          {!agentOpen && (
            <button
              type="button"
              className="btn-outline compact"
              onClick={() => setAgentOpen(true)}
              title="Show ReuseCode Agent panel"
            >
              <Bot size={14} /> Agent
            </button>
          )}
        </div>
      </header>

      <div className="mobile-tabs">
        <button className={mobilePanel === 'explorer' ? 'selected' : ''} onClick={() => setMobilePanel('explorer')}>
          <Folder size={14} /> Files
        </button>
        <button
          className={mobilePanel === 'editor' ? 'selected' : ''}
          onClick={() => {
            setMobilePanel('editor');
            if (activeView === 'welcome' && research) setActiveView('research');
          }}
        >
          <Code2 size={14} /> Workspace
        </button>
        <button className={mobilePanel === 'agent' ? 'selected' : ''} onClick={() => setMobilePanel('agent')}>
          <Bot size={14} /> Agent
        </button>
      </div>

      <main className="workbench">
        <nav className="activitybar" aria-label="Workspace views">
          <button
            type="button"
            className={`activity ${explorerOpen && !searchOpen ? 'active' : ''}`}
            title="Explorer (⌘B)"
            onClick={() => {
              if (explorerOpen && searchOpen) setSearchOpen(false);
              else setExplorerOpen(v => !v);
            }}
          >
            <PanelLeft size={19} />
          </button>
          <button
            type="button"
            className={`activity ${explorerOpen && searchOpen ? 'active' : ''}`}
            title="Filter workspace files"
            onClick={() => {
              setExplorerOpen(true);
              setSearchOpen(v => !v);
            }}
          >
            <Search size={19} />
          </button>
          <button
            type="button"
            className={`activity ${activeView === 'research' ? 'active' : ''}`}
            title="Research Findings & Verdict"
            onClick={() => {
              setActiveView('research');
              setMobilePanel('editor');
            }}
          >
            <FlaskConical size={19} />
            {research && <span className="activity-badge" />}
          </button>
          <div className="activity-spacer" />
          <button
            type="button"
            className={`activity ${terminalOpen && bottomTab === 'trace' ? 'active' : ''}`}
            title="Agent Trace output"
            onClick={() => {
              setTerminalOpen(true);
              setBottomTab('trace');
            }}
          >
            <Activity size={19} />
          </button>
          <button
            type="button"
            className={`activity ${agentOpen ? 'active' : ''}`}
            title="Toggle Agent panel"
            onClick={() => setAgentOpen(v => !v)}
          >
            <PanelRight size={19} />
          </button>
        </nav>

        {explorerOpen && (
          <>
            <aside className={`explorer ${mobilePanel === 'explorer' ? 'mobile-visible' : ''}`} style={{ width: explorerWidth }}>
              <div className="section-heading">
                <span>EXPLORER</span>
                <div className="explorer-actions">
                  <button
                    type="button"
                    title="New file"
                    onClick={() => {
                      setCreatingFile(v => !v);
                      setNewFilePath('');
                    }}
                  >
                    <Plus size={15} />
                  </button>
                  <button type="button" title="Refresh files" onClick={() => refreshWorkspace()}>
                    <RefreshCw size={13} />
                  </button>
                </div>
              </div>

              {creatingFile && (
                <form className="new-file-form" onSubmit={submitNewFile}>
                  <input
                    autoFocus
                    className="file-search"
                    value={newFilePath}
                    onChange={e => setNewFilePath(e.target.value)}
                    onKeyDown={e => {
                      if (e.key === 'Escape') setCreatingFile(false);
                    }}
                    placeholder="path/to/file.py (Enter)"
                  />
                </form>
              )}

              {searchOpen && (
                <input
                  className="file-search"
                  autoFocus
                  value={fileSearch}
                  onChange={event => setFileSearch(event.target.value)}
                  placeholder="Filter project files…"
                />
              )}

              <div className="tree-root">
                <ChevronDown size={14} />
                <Folder size={15} className="folder-icon" />
                <span>SPRITE WORKSPACE</span>
              </div>

              {visibleEntries.length > 0 ? (
                <div className="file-tree">
                  {visibleEntries.map(entry => {
                    const depth = fileSearch ? 0 : entry.path.split('/').length - 1;
                    return (
                      <button
                        key={entry.path}
                        type="button"
                        className={`file-row ${entry.path === activeFile && activeView === 'file' ? 'active' : ''}`}
                        style={{ paddingLeft: `${10 + depth * 13}px` }}
                        title={entry.path}
                        onClick={() =>
                          entry.type === 'directory'
                            ? setExpandedDirs(current => {
                                const next = new Set(current);
                                next.has(entry.path) ? next.delete(entry.path) : next.add(entry.path);
                                return next;
                              })
                            : openFile(entry.path)
                        }
                      >
                        {entry.type === 'directory' ? (
                          expandedDirs.has(entry.path) ? (
                            <ChevronDown size={13} />
                          ) : (
                            <ChevronRight size={13} />
                          )
                        ) : (
                          fileIcon(entry.path)
                        )}
                        {entry.type === 'directory' ? <Folder size={14} className="folder-icon" /> : null}
                        <span className="file-row-name">{fileSearch ? entry.path : baseName(entry.path)}</span>
                      </button>
                    );
                  })}
                </div>
              ) : (
                <div className="empty-tree">
                  <Folder size={22} />
                  <p>{fileError ? 'Workspace unavailable' : fileSearch ? 'No matching files' : 'No project files yet'}</p>
                  <span>
                    {fileError ||
                      (fileSearch
                        ? 'Try another filter term.'
                        : 'Files cloned or created by your agent will appear here.')}
                  </span>
                  <button type="button" className="refresh-files" onClick={() => refreshWorkspace()}>
                    <RefreshCw size={11} /> Refresh
                  </button>
                </div>
              )}

              <div className="explorer-footer">
                <span className="live-dot" />
                <span>selected-foundation</span>
              </div>
            </aside>
            <div
              className="v-resize"
              title="Drag to resize Explorer"
              onPointerDown={e => beginHorizontalResize('explorer', e)}
            />
          </>
        )}

        <section className={`editor-column ${mobilePanel === 'editor' ? 'mobile-visible' : ''}`}>
          <div className="editor-tabs">
            <button
              type="button"
              className={`editor-tab ${activeView === 'welcome' ? 'active' : ''}`}
              onClick={() => setActiveView('welcome')}
            >
              <WandSparkles size={14} />
              <span>Welcome</span>
            </button>
            <button
              type="button"
              className={`editor-tab ${activeView === 'research' ? 'active' : ''}`}
              onClick={() => setActiveView('research')}
            >
              <FlaskConical size={14} />
              <span>Research</span>
              {research && <span className="tab-pill">{research.plan?.recommended_verdict || 'Report'}</span>}
            </button>
            {openFiles.map(path => (
              <div
                key={path}
                className={`editor-tab ${path === activeFile && activeView === 'file' ? 'active' : ''}`}
                onClick={() => activateFile(path)}
                title={path}
              >
                {fileIcon(path)}
                <span>{baseName(path)}</span>
                {fileStates[path] && fileStates[path].content !== fileStates[path].saved && (
                  <span className="dirty-dot" title="Unsaved changes" />
                )}
                <button
                  type="button"
                  onClick={event => requestCloseFile(path, event)}
                  title={`Close ${baseName(path)}`}
                >
                  <X size={13} />
                </button>
              </div>
            ))}
            <div className="editor-tab-spacer" />
            {activeView === 'file' && activeFile && (
              <div className="editor-tab-actions">
                {isDirty && (
                  <button
                    type="button"
                    className="btn-subtle compact"
                    onClick={revertActiveFile}
                    title="Discard unsaved changes"
                  >
                    <RotateCcw size={12} /> Revert
                  </button>
                )}
                <button type="button" className="save-file" disabled={saving || !isDirty} onClick={saveFile}>
                  <Save size={13} />
                  {saving ? 'Saving…' : 'Save'}
                </button>
              </div>
            )}
          </div>

          <div className="editor-area">
            {activeView === 'research' ? (
              <ResearchView
                research={research}
                busy={busy}
                onRunResearch={researchIdea}
                onImplementPlan={report => {
                  const repo = report?.plan?.recommended_repository;
                  const verdict = report?.plan?.recommended_verdict;
                  const msg =
                    verdict === 'Build'
                      ? `Scaffold a new project for "${report?.spec?.title || 'this idea'}" and implement the highest-priority features, then run tests.`
                      : `Clone ${repo || 'the recommended foundation'}, inspect its structure, implement the highest-priority missing feature, and run its tests.`;
                  send(msg);
                }}
                onDiscussCandidate={ev => {
                  setInput(`Tell me more about @${ev.full_name} — what does it already cover vs what would we need to adapt?`);
                  agentInputRef.current?.focus();
                }}
                onNotify={notify}
              />
            ) : activeView === 'file' && activeFile ? (
              <div
                className="editor-buffer"
                onKeyDown={event => {
                  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') {
                    event.preventDefault();
                    saveFile();
                  }
                }}
              >
                <div className="editor-file-label">
                  <span className="editor-path">{activeFile}</span>
                  <div className="editor-file-meta">
                    {fileError && <span className="editor-error">{fileError}</span>}
                    <button
                      type="button"
                      className="btn-icon-text"
                      onClick={() => {
                        navigator.clipboard?.writeText(activeFile);
                        notify(`Copied path ${activeFile}`);
                      }}
                    >
                      <Copy size={12} /> Copy path
                    </button>
                  </div>
                </div>
                <CodeEditor
                  value={editorContent}
                  path={activeFile}
                  onChange={updateFileContent}
                  onCursor={setCursor}
                  fontSize={editorFontSize}
                />
              </div>
            ) : (
              <div className="welcome-wrap">
                <div className="welcome-editor">
                  <div className="welcome-icon">
                    <WandSparkles size={20} />
                  </div>
                  <div className="eyebrow">REUSE-FIRST ENGINEERING WORKSPACE</div>
                  <h1>Discover before you generate.</h1>
                  <p>
                    Research similar GitHub repositories with graded source &amp; test evidence,
                    then clone, adapt, and verify code directly inside your Fly.io Sprite.
                  </p>

                  <form
                    className="welcome-intake"
                    onSubmit={e => {
                      e.preventDefault();
                      if (welcomeIdea.trim() && !busy) {
                        researchIdea(welcomeIdea.trim());
                        setWelcomeIdea('');
                      }
                    }}
                  >
                    <input
                      className="welcome-intake-input"
                      value={welcomeIdea}
                      onChange={e => setWelcomeIdea(e.target.value)}
                      placeholder="Describe a software idea to research on GitHub…"
                    />
                    <button type="submit" className="btn-primary" disabled={busy || !welcomeIdea.trim()}>
                      <Search size={14} /> Research
                    </button>
                  </form>

                  <div className="quick-actions">
                    <button type="button" onClick={() => setActiveView('research')}>
                      <FlaskConical size={15} />
                      <span>{research ? 'View Research Findings & Verdict' : 'Open Research Lab'}</span>
                      <span>→</span>
                    </button>
                    <button type="button" onClick={() => send('Inspect the project structure and summarize how it works.')}>
                      <Search size={15} />
                      <span>Inspect this Sprite workspace</span>
                      <span>↵</span>
                    </button>
                    <button type="button" onClick={() => send('Find the main application entry point and explain the architecture.')}>
                      <FileCode2 size={15} />
                      <span>Explain application architecture</span>
                      <span>↵</span>
                    </button>
                    <button type="button" onClick={() => agentInputRef.current?.focus()}>
                      <MessageSquare size={15} />
                      <span>Ask the ReuseCode agent</span>
                      <span>↵</span>
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>

          <div className="statusbar">
            <span>
              <Circle size={9} /> Sprite workspace
            </span>
            {activeView === 'file' && activeFile && (
              <>
                <span className="status-file" title={activeFile}>
                  {baseName(activeFile)}
                </span>
                <span>
                  Ln {cursor.line}, Col {cursor.col}
                </span>
                <span>{LANG_LABEL[langFor(activeFile)] || 'Text'}</span>
                {isDirty && <span className="status-dirty">● Unsaved</span>}
              </>
            )}
            <span className="status-right">
              <span>{activeView === 'research' ? 'Evidence view' : activeFile ? 'Workspace file' : 'Ready'}</span>
              <span>UTF-8</span>
            </span>
          </div>

          {terminalOpen ? (
            <div className="bottom-panel" style={{ height: terminalHeight }}>
              <div className="panel-resize" title="Drag to resize bottom panel" onPointerDown={beginVerticalResize} />
              <div className="panel-tabs">
                <button
                  type="button"
                  className={bottomTab === 'terminal' ? 'selected' : ''}
                  onClick={() => setBottomTab('terminal')}
                  title={
                    spriteInfo.name
                      ? `Direct PTY link to Sprite "${spriteInfo.name}"`
                      : 'Direct Sprite PTY terminal link'
                  }
                >
                  <TerminalIcon size={13} /> SPRITE TERMINAL
                </button>
                <button
                  type="button"
                  className={bottomTab === 'trace' ? 'selected' : ''}
                  onClick={() => setBottomTab('trace')}
                >
                  <Activity size={13} /> AGENT TRACE
                  {lastTrace.flow?.length > 0 && <span className="panel-count">{lastTrace.flow.length}</span>}
                </button>
                {bottomTab === 'terminal' && (
                  <span
                    className="terminal-connection"
                    title={spriteInfo.name ? `Connected via /api/terminal to ${spriteInfo.name}` : 'Direct Sprite shell'}
                  >
                    <span className={`live-dot ${terminalStatus === 'Connected' ? '' : 'idle'}`} />
                    <span>{spriteInfo.name ? `${spriteInfo.name} · ${terminalStatus}` : terminalStatus}</span>
                  </span>
                )}
                <span className="panel-tab-spacer" />
                {bottomTab === 'terminal' && (
                  <div className="terminal-actions">
                    <button
                      type="button"
                      className="btn-icon-text"
                      title="Reconnect to Sprite terminal session"
                      onClick={() => setTerminalReconnectKey(k => k + 1)}
                    >
                      <RefreshCw size={12} /> Reconnect
                    </button>
                    <button
                      type="button"
                      className="btn-icon-text"
                      title="Start a fresh Sprite bash shell"
                      onClick={() => {
                        writeTextStorage(`rc-terminal-${session}`, null);
                        setTerminalReconnectKey(k => k + 1);
                      }}
                    >
                      <Plus size={12} /> New shell
                    </button>
                  </div>
                )}
                <button
                  type="button"
                  className="icon-button small"
                  title="Collapse panel (⌘`)"
                  onClick={() => setTerminalOpen(false)}
                >
                  <ChevronDown size={15} />
                </button>
              </div>
              {bottomTab === 'terminal' ? (
                <SpriteTerminal
                  session={session}
                  onStatus={setTerminalStatus}
                  theme={theme}
                  reconnectKey={terminalReconnectKey}
                  spriteName={spriteInfo.name}
                />
              ) : (
                <div className="trace-panel-body">
                  {lastTrace.flow?.length > 0 || lastTrace.thinking ? (
                    <>
                      {lastTrace.thinking && <pre className="trace-panel-think">{lastTrace.thinking}</pre>}
                      {lastTrace.flow.map((step, idx) => (
                        <div key={idx} className={`trace-row t-${step.type || 'step'}`}>
                          <span className="trace-kind">
                            {step.type === 'tool_call' ? 'CALL' : step.type === 'tool_result' ? 'RESULT' : 'NOTE'}
                          </span>
                          <span className="trace-name">{step.name || 'agent'}</span>
                          <span className="trace-detail">{step.args || step.preview || step.text || ''}</span>
                        </div>
                      ))}
                    </>
                  ) : (
                    <div className="trace-panel-empty">
                      Tool calls and reasoning steps from the latest agent turn will appear here.
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : (
            <button type="button" className="collapsed-terminal" onClick={() => setTerminalOpen(true)}>
              <PanelBottom size={14} /> Show terminal &amp; trace panel
            </button>
          )}
        </section>

        {agentOpen && (
          <>
            <div
              className="v-resize"
              title="Drag to resize Agent panel"
              onPointerDown={e => beginHorizontalResize('agent', e)}
            />
            <AgentPanel
              width={agentWidth}
              session={session}
              sessions={sessions}
              messages={messages}
              busy={busy}
              busyElapsed={busyElapsed}
              activity={activity}
              error={error}
              input={input}
              setInput={setInput}
              inputRef={agentInputRef}
              research={research}
              researchContext={researchContext}
              mobileVisible={mobilePanel === 'agent'}
              onNewSession={newSession}
              onOpenSession={openSession}
              onSend={send}
              onResearchIdea={researchIdea}
              onClearResearchContext={() => {
                setResearchContext('');
                writeTextStorage(`rc-research-context-${session}`, null);
              }}
              onOpenResearchTab={() => {
                setActiveView('research');
                setMobilePanel('editor');
              }}
              onCollapse={() => setAgentOpen(false)}
              onNotify={notify}
            />
          </>
        )}
      </main>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        commands={paletteCommands}
        files={workspaceEntries}
        onOpenFile={openFile}
      />

      {confirmClosePath && (
        <div className="modal-backdrop" onMouseDown={() => setConfirmClosePath(null)}>
          <div className="confirm-dialog" onMouseDown={e => e.stopPropagation()} role="dialog" aria-label="Unsaved changes">
            <h3>Unsaved changes</h3>
            <p>
              Discard unsaved changes to <code>{baseName(confirmClosePath)}</code>?
            </p>
            <div className="confirm-actions">
              <button type="button" className="btn-outline" onClick={() => setConfirmClosePath(null)}>
                Cancel
              </button>
              <button
                type="button"
                className="btn-danger"
                onClick={() => {
                  const target = confirmClosePath;
                  setConfirmClosePath(null);
                  performCloseFile(target);
                }}
              >
                Discard changes
              </button>
            </div>
          </div>
        </div>
      )}

      {toast && (
        <div className="toast" role="status">
          <Check size={13} />
          <span>{toast}</span>
        </div>
      )}
    </div>
  );
}
