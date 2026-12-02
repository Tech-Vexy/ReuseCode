"""HTML/JS for the built-in ReuseCode chat UI served by ``reusecode web``.

Single-file UI: session sidebar, pipeline trace, chat with GFM markdown,
inline tool-call chips, mode selector (chat / research / implement) and a
rich reuse-report card. No external assets - everything is inline so the
page works on a cold Sprite with no CDN access.
"""

CHAT_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"/>
<title>ReuseCode</title>
<style>
:root{
  --bg:#0d0f14;--surface:#13161d;--panel:#181b23;--border:#252934;--border2:#2e3340;
  --text:#e8ecf4;--muted:#6b7488;--dim:#404758;
  --green:#7bc96f;--green-bg:#0f1f10;--green-border:#1e3d1e;
  --yellow:#d4a843;--yellow-bg:#1f1a0e;--yellow-border:#3d3010;
  --blue:#6b9ff0;--blue-bg:#0e1525;--blue-border:#1a2e50;
  --red:#e06c75;--red-bg:#1e0f10;--red-border:#3d1a1c;
  --accent:#7bc96f;--accent2:#5aa34f;
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  --sans:Inter,ui-sans-serif,system-ui,-apple-system,sans-serif;
}
[data-theme="light"]{
  --bg:#f4f6fb;--surface:#ffffff;--panel:#eef1f8;--border:#e2e6f0;--border2:#cfd6e6;
  --text:#1d2436;--muted:#5d6a85;--dim:#9aa3b8;
  --green:#2e8b3a;--green-bg:#e6f4e7;--green-border:#b9dcc0;
  --yellow:#9a7014;--yellow-bg:#faf2dc;--yellow-border:#e8d5a4;
  --blue:#2563c4;--blue-bg:#e9effc;--blue-border:#c3d2f4;
  --red:#c23646;--red-bg:#fbe9ec;--red-border:#f0c3c9;
  --accent:#2e8b3a;--accent2:#26702f;
}
[data-theme="light"] .msg-user{background:#e9edf7;border-color:#d4dbee}
[data-theme="light"] .md tr:nth-child(even) td{background:#f6f8fc}
[data-theme="light"] .md code{background:#eef1f8}
[data-theme="light"] .md th{background:#eef1f8}
[data-theme="light"] .codewrap{background:#f8f9fc}
[data-theme="light"] .code-head{background:#eef1f8}
[data-theme="light"] .copy-btn{background:#e4e8f2}
[data-theme="light"] .tool-pill,[data-theme="light"] .tool-chip,[data-theme="light"] .log-entry,[data-theme="light"] .clone-btn{color:#55617a}
[data-theme="light"] .session-title,[data-theme="light"] .rc-summary,[data-theme="light"] .rc-list li,[data-theme="light"] .sug,[data-theme="light"] .feat-name{color:#3a4258}
[data-theme="light"] .feat-row{border-top-color:#e6eaf3}
[data-theme="light"] .verdict-banner.v-build{background:#e9effc;border-color:#c3d2f4}
*{box-sizing:border-box;margin:0;padding:0}
html,body{height:100%}
body{background:var(--bg);color:var(--text);font:14px/1.6 var(--sans);display:flex;flex-direction:column;height:100vh;height:100dvh;overflow:hidden}
a{color:var(--blue);text-decoration:none}
a:hover{text-decoration:underline}

/* ── top bar ── */
.topbar{height:48px;min-height:48px;border-bottom:1px solid var(--border);display:flex;align-items:center;gap:0;padding:0 16px;background:var(--surface)}
.logo{display:flex;align-items:center;gap:9px;font-weight:700;font-size:15px;letter-spacing:-.02em;padding-right:16px;border-right:1px solid var(--border)}
.logo-icon{width:26px;height:26px;border-radius:7px;background:var(--accent);color:#0d1a08;display:grid;place-items:center;font-size:12px;font-weight:900;flex-shrink:0}
.topbar-mid{flex:1;display:flex;align-items:center;gap:10px;padding:0 16px;min-width:0;overflow:hidden}
.sprite-badge,.model-badge{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--muted);border:1px solid var(--border2);border-radius:6px;padding:3px 9px;white-space:nowrap}
.model-badge{font-family:var(--mono);font-size:11px}
.model-badge.fallback{border-color:var(--yellow-border);color:var(--yellow);background:var(--yellow-bg)}
.sprite-dot{width:6px;height:6px;border-radius:50%;background:var(--green);box-shadow:0 0 8px var(--green)}
.sprite-dot.idle{background:var(--dim);box-shadow:none}
.topbar-actions{display:flex;gap:8px;align-items:center}
.btn-ghost{background:none;border:1px solid var(--border2);color:var(--muted);border-radius:7px;padding:5px 12px;font:inherit;font-size:12px;cursor:pointer}
.btn-ghost:hover{border-color:#4a5368;color:var(--text)}
.burger{display:none;background:none;border:1px solid var(--border2);color:var(--muted);border-radius:7px;width:32px;height:32px;cursor:pointer;font-size:15px;line-height:1}

/* ── workspace split ── */
.workspace{flex:1;display:grid;grid-template-columns:250px 290px 1fr;overflow:hidden;min-height:0;min-width:0}

/* ── session sidebar ── */
.sidebar{border-right:1px solid var(--border);display:flex;flex-direction:column;overflow:hidden;background:var(--surface)}
.side-head{padding:12px 12px 8px;border-bottom:1px solid var(--border)}
.side-title{font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.1em;color:var(--muted);margin-bottom:8px;display:flex;justify-content:space-between;align-items:center}
.side-new{background:var(--accent);border:none;color:#0d1a08;border-radius:6px;padding:4px 11px;font:700 11px var(--sans);cursor:pointer}
.side-new:hover{background:var(--accent2)}
.side-search{width:100%;background:var(--panel);border:1px solid var(--border2);border-radius:7px;color:var(--text);font:12px var(--sans);padding:6px 10px;outline:none;margin-bottom:8px}
.side-search:focus{border-color:#3d5236}
.side-search::placeholder{color:var(--dim)}
.session-list{flex:1;overflow-y:auto;padding:4px 8px 12px}
.session-item{display:flex;align-items:center;gap:8px;padding:8px 9px;border-radius:8px;cursor:pointer;border:1px solid transparent}
.session-item:hover{background:var(--panel)}
.session-item.active{background:var(--panel);border-color:var(--border2)}
.session-item.remote .session-title::after{content:' ·';color:var(--dim)}
.session-main{min-width:0;flex:1}
.session-title{font-size:12.5px;font-weight:500;color:#c8cedc;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.session-meta{font-size:10.5px;color:var(--dim);margin-top:1px}
.session-del{background:none;border:none;color:var(--dim);cursor:pointer;font-size:13px;padding:2px 5px;border-radius:4px;flex-shrink:0;opacity:0}
.session-item:hover .session-del{opacity:1}
.session-del:hover{color:var(--red)}
.side-empty{padding:20px 14px;color:var(--dim);font-size:12px;text-align:center}

/* ── pipeline panel (middle) ── */
.pipeline-panel{border-right:1px solid var(--border);display:flex;flex-direction:column;overflow:hidden;background:var(--surface)}
.panel-head{padding:12px 14px;border-bottom:1px solid var(--border);display:flex;align-items:center;justify-content:space-between}
.panel-title{font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.1em;color:var(--muted)}
.panel-clear{background:none;border:none;color:var(--dim);font:11px var(--sans);cursor:pointer;padding:2px 6px;border-radius:4px}
.panel-clear:hover{color:var(--muted)}
.pipeline-stages{flex:1;overflow-y:auto;padding:10px 0}
.stage{display:flex;gap:10px;align-items:flex-start;padding:7px 14px;position:relative}
.stage::before{content:'';position:absolute;left:22px;top:28px;bottom:-7px;width:1px;background:var(--border)}
.stage:last-child::before{display:none}
.stage-icon{width:18px;height:18px;border-radius:50%;border:1.5px solid var(--border2);display:grid;place-items:center;flex-shrink:0;margin-top:1px;font-size:9px;background:var(--panel)}
.stage-icon.done{border-color:var(--green);background:var(--green-bg);color:var(--green)}
.stage-icon.running{border-color:var(--yellow);background:var(--yellow-bg);animation:pulse 1.2s ease-in-out infinite}
.stage-icon.error{border-color:var(--red);background:var(--red-bg);color:var(--red)}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.4}}
.stage-body{min-width:0;flex:1}
.stage-name{font-size:12px;font-weight:600;color:var(--text);line-height:1.4}
.stage-detail{font-size:11px;color:var(--muted);margin-top:1px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:220px}
.stage-time{font-size:10px;color:var(--dim);margin-left:auto;flex-shrink:0;font-variant-numeric:tabular-nums}

.tool-calls{padding:4px 14px 4px 42px;display:flex;flex-wrap:wrap;gap:4px}
.tool-pill{font:10px var(--mono);border:1px solid var(--border2);border-radius:4px;padding:1px 7px;color:#8a94a8;background:var(--panel)}

.verdict-banner{margin:10px 14px;border-radius:9px;padding:10px 12px;border:1px solid}
.verdict-banner.v-use{background:var(--green-bg);border-color:var(--green-border);color:var(--green)}
.verdict-banner.v-fork{background:var(--yellow-bg);border-color:var(--yellow-border);color:var(--yellow)}
.verdict-banner.v-combine{background:var(--blue-bg);border-color:var(--blue-border);color:var(--blue)}
.verdict-banner.v-build{background:#0e1525;border-color:#1a2a4a;color:var(--blue)}
.verdict-banner.v-insufficientevidence{background:var(--red-bg);border-color:var(--red-border);color:var(--red)}
.verdict-label{font:700 10px var(--sans);letter-spacing:.1em;text-transform:uppercase;margin-bottom:3px}
.verdict-repo{font:12px var(--mono);opacity:.85;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.verdict-summary{font-size:11px;color:var(--muted);margin-top:5px;line-height:1.5}

.empty-pipeline{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;color:var(--dim);font-size:12px;padding:20px;text-align:center}
.empty-pipeline svg{opacity:.3}

/* ── main conversation ── */
.conv-panel{display:flex;flex-direction:column;overflow:hidden;min-height:0}
.messages{flex:1;min-height:0;overflow-y:auto;padding:24px 28px;display:flex;flex-direction:column;gap:20px}
.msg-user{align-self:flex-end;max-width:min(70%,620px);background:#1a1f2e;border:1px solid #272e40;border-radius:14px 14px 3px 14px;padding:11px 15px;font-size:14px;line-height:1.6;white-space:pre-wrap;word-break:break-word}
.msg-agent{display:flex;gap:12px;align-items:flex-start;max-width:min(100%,780px)}
.agent-avatar{width:28px;height:28px;border-radius:8px;background:var(--accent);color:#0d1a08;display:grid;place-items:center;font-size:11px;font-weight:800;flex-shrink:0;margin-top:2px}
.agent-body{flex:1;min-width:0}
.agent-name{font-size:11px;color:var(--muted);margin-bottom:5px;font-weight:600;letter-spacing:.03em}
.agent-name .model-tag{font-family:var(--mono);font-weight:400;opacity:.7}
.agent-content{font-size:14px;line-height:1.65;color:var(--text)}
.agent-content.error{color:var(--red)}
.agent-content.pending{color:var(--muted);font-style:italic}

/* tool chips under agent replies */
.tool-chips{display:flex;flex-wrap:wrap;gap:5px;margin-top:9px}
.tool-chip{font:10.5px var(--mono);border:1px solid var(--border2);border-radius:99px;padding:2px 9px;color:#9aa5ba;background:var(--panel);display:inline-flex;align-items:center;gap:5px}
.tool-chip::before{content:'⚙';font-size:9px;opacity:.7}
.tool-more{font:10.5px var(--mono);color:var(--dim)}

/* streaming live log */
.live-log{margin-top:10px;background:var(--surface);border:1px solid var(--border);border-radius:8px;overflow:hidden}
.live-log-head{padding:6px 11px;font:11px var(--mono);color:var(--muted);border-bottom:1px solid var(--border);display:flex;align-items:center;gap:6px}
.live-log-entries{padding:8px 11px;display:flex;flex-direction:column;gap:3px;max-height:160px;overflow-y:auto}
.log-entry{font:11px var(--mono);color:#8a94a8;display:flex;gap:8px}
.log-stage{color:var(--accent);flex-shrink:0;min-width:80px}
.log-msg{color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}

/* report card */
.report-card{margin-top:12px;border:1px solid var(--border2);border-radius:11px;overflow:hidden;background:var(--surface)}
.rc-head{padding:12px 14px;border-bottom:1px solid var(--border);display:flex;align-items:center;gap:10px}
.rc-verdict{font:700 10px var(--sans);letter-spacing:.1em;text-transform:uppercase;padding:3px 10px;border-radius:99px;border:1px solid;flex-shrink:0}
.rc-title{font-weight:600;font-size:14px}
.rc-body{padding:12px 14px;display:flex;flex-direction:column;gap:10px}
.rc-foundation{display:flex;align-items:center;gap:8px}
.rc-foundation .repo{font:12px var(--mono);color:var(--blue);background:var(--blue-bg);border:1px solid var(--blue-border);border-radius:6px;padding:5px 9px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;min-width:0}
.clone-btn{flex-shrink:0;background:var(--panel);border:1px solid var(--border2);color:#9aa5ba;border-radius:6px;font:10.5px var(--mono);padding:5px 9px;cursor:pointer;white-space:nowrap}
.clone-btn:hover{color:var(--text);border-color:#4a5368}
.rc-summary{font-size:13px;color:#c8cedc;line-height:1.6}
.rc-section-label{font:600 10px var(--sans);text-transform:uppercase;letter-spacing:.1em;color:var(--muted);margin-bottom:5px}
.rc-list{list-style:none;display:flex;flex-direction:column;gap:3px}
.rc-list li::before{content:'→ ';color:var(--dim)}
.rc-list li{font-size:12px;color:#b0b8cc}
.cands-wrap{display:flex;flex-direction:column;gap:7px}
.cand-card{border:1px solid var(--border);border-radius:8px;padding:9px 11px;background:var(--panel)}
.cand-top{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:4px}
.cand-name{font:600 12px var(--mono);color:var(--blue)}
.cand-name:hover{text-decoration:underline}
.cand-score{font:600 12px var(--mono);color:var(--accent);flex-shrink:0}
.cand-meta{font-size:11px;color:var(--muted);margin-bottom:6px}
.feat-row{display:grid;grid-template-columns:1fr auto auto;gap:6px;align-items:baseline;font-size:11px;padding:2px 0;border-top:1px solid #1c2030}
.feat-name{color:#9da5b8;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.feat-status{font-weight:600}
.feat-status.covered{color:var(--green)}
.feat-status.partial{color:var(--yellow)}
.feat-status.missing{color:var(--red)}
.feat-ev{font:10px var(--mono);color:var(--dim);text-align:right;white-space:nowrap}

/* markdown */
.md{font-size:14px;line-height:1.65}
.md h1,.md h2,.md h3,.md h4{margin:16px 0 7px;font-weight:650;letter-spacing:-.01em;line-height:1.3}
.md h1{font-size:19px}.md h2{font-size:16.5px}.md h3{font-size:15px}.md h4{font-size:14px}
.md p{margin-bottom:10px}
.md ul,.md ol{margin:0 0 10px;padding-left:22px}
.md li{margin:3px 0}
.md li::marker{color:var(--dim)}
.md blockquote{border-left:3px solid var(--border2);padding:2px 12px;color:var(--muted);margin:0 0 10px}
.md hr{border:none;border-top:1px solid var(--border);margin:14px 0}
.md table{border-collapse:collapse;margin:10px 0;font-size:13px;width:100%}
.md th,.md td{border:1px solid var(--border2);padding:6px 10px;text-align:left;vertical-align:top}
.md th{background:var(--panel);font-weight:600}
.md tr:nth-child(even) td{background:#12151d}
.md code{font:12px var(--mono);background:#0d1017;border:1px solid var(--border2);border-radius:4px;padding:1px 5px}
.md a{word-break:break-all}
.codewrap{position:relative;margin:10px 0;border:1px solid var(--border);border-radius:9px;overflow:hidden;background:#08090e}
.code-head{display:flex;align-items:center;justify-content:space-between;padding:5px 10px;background:#10131a;border-bottom:1px solid var(--border);font:10.5px var(--mono);color:var(--dim)}
.codewrap pre{margin:0;padding:12px;overflow-x:auto}
.codewrap code{background:none;border:none;padding:0;font:12px/1.55 var(--mono);display:block;white-space:pre}
.copy-btn{background:#1c2029;border:1px solid var(--border2);color:#8a94a8;border-radius:5px;font:11px var(--sans);padding:2px 8px;cursor:pointer}
.copy-btn:hover{color:var(--text)}

/* composer */
.composer-wrap{padding:16px 32px calc(20px + env(safe-area-inset-bottom, 0px));padding-left:max(32px, env(safe-area-inset-left, 0px) + 16px);padding-right:max(32px, env(safe-area-inset-right, 0px) + 16px);border-top:1px solid var(--border);background:var(--surface);flex-shrink:0}
.composer{background:var(--panel);border:1px solid var(--border2);border-radius:12px;overflow:hidden}
.composer:focus-within{border-color:#3d5236}
.composer textarea{display:block;width:100%;border:none;outline:none;background:transparent;color:var(--text);font:14px var(--sans);line-height:1.6;padding:12px 14px;resize:none;min-height:52px;max-height:200px}
.composer textarea::placeholder{color:var(--dim)}
.compose-bar{display:flex;align-items:center;justify-content:space-between;padding:6px 10px 8px;border-top:1px solid var(--border);gap:8px}
.compose-hint{font-size:11px;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.compose-actions{display:flex;gap:7px;align-items:center}
.mode-seg{display:flex;background:var(--bg);border:1px solid var(--border2);border-radius:8px;overflow:hidden}
.mode-btn{background:none;border:none;color:var(--muted);font:600 11.5px var(--sans);padding:6px 11px;cursor:pointer}
.mode-btn.active{background:var(--panel);color:var(--text)}
.mode-btn:hover:not(.active){color:var(--text)}
.btn-send{background:var(--accent);border:none;color:#0d1a08;border-radius:7px;padding:6px 15px;font:700 12px var(--sans);cursor:pointer;display:flex;align-items:center;gap:5px}
.btn-send:hover{background:var(--accent2)}
.btn-send:disabled{opacity:.45;cursor:not-allowed}

/* welcome */
.welcome{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:40px 28px;text-align:center;gap:14px}
.welcome-icon{width:52px;height:52px;border-radius:16px;background:var(--green-bg);border:1px solid var(--green-border);display:grid;place-items:center;font-size:22px}
.welcome h1{font-size:clamp(22px,3.5vw,32px);font-weight:700;letter-spacing:-.04em;line-height:1.15;margin-bottom:4px}
.welcome p{font-size:14px;color:var(--muted);max-width:480px;line-height:1.65}
.suggestions{display:grid;grid-template-columns:repeat(2,1fr);gap:9px;max-width:600px;width:100%;margin-top:8px}
.sug{background:var(--surface);border:1px solid var(--border2);border-radius:10px;padding:11px 14px;text-align:left;font:13px var(--sans);line-height:1.5;color:#b8c0d0;cursor:pointer}
.sug:hover{border-color:#3d4759;color:var(--text)}
.pipeline-hint{font-size:11px;color:var(--dim);display:flex;align-items:center;gap:6px}

/* collapsible panels */
.panel-collapse{background:none;border:1px solid var(--border2);color:var(--muted);border-radius:5px;min-width:20px;height:20px;font-size:11px;cursor:pointer;line-height:1;padding:0 3px;margin-right:5px;flex-shrink:0}
.panel-collapse:hover{color:var(--text);border-color:var(--dim)}
.side-actions{display:flex;gap:5px;align-items:center}
@media(min-width:801px){
  .workspace.ws-no-side{grid-template-columns:290px 1fr}
  .workspace.ws-no-pipe{grid-template-columns:250px 1fr}
  .workspace.ws-no-side.ws-no-pipe{grid-template-columns:1fr}
  .ws-no-side .sidebar{display:none}
  .ws-no-pipe .pipeline-panel{display:none}
}
@media(min-width:801px) and (max-width:1100px){
  .workspace.ws-no-side{grid-template-columns:1fr}
  .workspace.ws-no-pipe{grid-template-columns:250px 1fr}
}

/* chain of thought */
.cot{margin-bottom:12px}
.cot>summary{font-size:11.5px;font-weight:600;color:var(--muted);cursor:pointer;list-style:none;display:flex;align-items:center;gap:6px;user-select:none}
.cot>summary::before{content:'▸';font-size:10px;transition:transform .15s}
.cot[open]>summary::before{transform:rotate(90deg)}
.cot>summary:hover{color:var(--text)}
.cot-body{margin-top:7px;padding:8px 12px;border-left:2px solid var(--border2);font-size:12.5px;color:var(--muted);background:var(--panel);border-radius:0 7px 7px 0}
.cot-body .md{font-size:12.5px;line-height:1.55}
.cot-body .md p{margin-bottom:6px}
.cot-body .md p:last-child{margin-bottom:0}
.flow{display:flex;flex-direction:column;gap:3px;margin-top:7px;font-family:var(--mono);font-size:11px}
.flow-row{display:flex;gap:7px;align-items:baseline;min-width:0}
.flow-ico{flex-shrink:0;width:14px;text-align:center;opacity:.75}
.flow-name{flex-shrink:0}
.f-tool_call .flow-name{color:var(--blue)}
.f-tool_result .flow-name{color:var(--green)}
.flow-detail{color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.flow-llm{white-space:normal;font-family:var(--sans);font-style:italic}

@media(max-width:1100px){
  .workspace{grid-template-columns:250px 1fr}
  .pipeline-panel{display:none}
}
@media(max-width:800px){
  .workspace{grid-template-columns:1fr}
  .sidebar{position:fixed;inset:48px auto 0 0;width:270px;z-index:30;transform:translateX(-100%);transition:transform .18s ease;box-shadow:0 0 40px rgba(0,0,0,.5)}
  .sidebar.open{transform:none}
  .burger{display:block}
  .suggestions{grid-template-columns:1fr}
  .messages{padding:16px 20px}
  .composer-wrap{
    padding-top:12px;
    padding-bottom:calc(16px + env(safe-area-inset-bottom, 0px));
    padding-left:max(20px, env(safe-area-inset-left, 0px) + 16px);
    padding-right:max(20px, env(safe-area-inset-right, 0px) + 16px);
  }
}
</style>
</head>
<body>

<div class="topbar">
  <button class="burger" id="burger" type="button" aria-label="Sessions">☰</button>
  <div class="logo">
    <span class="logo-icon">R</span>
    ReuseCode
  </div>
  <div class="topbar-mid">
    <div class="sprite-badge">
      <span class="sprite-dot idle" id="spriteDot"></span>
      <span id="spriteLabel">Sprite · idle</span>
    </div>
    <div class="model-badge" id="modelBadge" title="Agent model">model</div>
  </div>
  <div class="topbar-actions">
    <button class="btn-ghost" id="themeBtn" type="button" title="Toggle theme">☀</button>
    <button class="btn-ghost" id="newBtn" type="button">New session</button>
  </div>
</div>

<div class="workspace">

  <!-- session sidebar -->
  <div class="sidebar" id="sidebar">
    <div class="side-head">
      <div class="side-title">Sessions<span class="side-actions"><button class="panel-collapse" id="sideCollapse" type="button" title="Hide sidebar">«</button><button class="side-new" id="sideNew" type="button">+ New</button></span></div>
      <input class="side-search" id="sideSearch" type="text" placeholder="Search sessions…"/>
    </div>
    <div class="session-list" id="sessionList"></div>
  </div>

  <!-- pipeline trace panel -->
  <div class="pipeline-panel">
    <div class="panel-head">
      <span class="panel-title">Pipeline trace</span>
      <span><button class="panel-collapse" id="pipeCollapse" type="button" title="Hide panel">»</button><button class="panel-clear" id="clearTrace" type="button">Clear</button></span>
    </div>
    <div id="pipelineBody" class="pipeline-stages">
      <div class="empty-pipeline" id="emptyPipeline">
        <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="12" cy="12" r="10"/><path d="M12 8v4l3 3"/></svg>
        Stage events will appear here as the agent runs.
      </div>
    </div>
  </div>

  <!-- main conversation -->
  <div class="conv-panel">
    <div class="messages" id="messages">
      <div class="welcome" id="welcome">
        <div class="welcome-icon">🔍</div>
        <div>
          <h1>Discover before you generate</h1>
          <p>ReuseCode searches GitHub for existing implementations, inspects source and tests for evidence, then recommends USE / FORK / BUILD before writing a line of code.</p>
        </div>
        <div class="suggestions">
          <button class="sug" type="button">Python + SQLite school management system — student registration, RBAC, academic reports.</button>
          <button class="sug" type="button">Compare open-source issue trackers. Inspect tests, licenses, and plugin APIs for a small team.</button>
          <button class="sug" type="button">Find a FastAPI + PostgreSQL REST template with auth, migrations and OpenAPI docs.</button>
          <button class="sug" type="button">Research CLI tools for syncing dotfiles. I want git-based, cross-platform, with profiles.</button>
        </div>
        <div class="pipeline-hint">
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/></svg>
          Pipeline stages stream into the left panel in real time
        </div>
      </div>
    </div>

    <div class="composer-wrap">
      <div class="composer">
        <textarea id="msgInput" rows="2" placeholder="Describe the project or task — ReuseCode researches first, then implements…"></textarea>
        <div class="compose-bar">
          <span class="compose-hint" id="composeHint">Enter to send · Shift+Enter for newline</span>
          <div class="compose-actions">
            <div class="mode-seg" id="modeSeg">
              <button class="mode-btn active" data-mode="chat" type="button">Chat</button>
              <button class="mode-btn" data-mode="research" type="button">Research</button>
              <button class="mode-btn" data-mode="implement" type="button">Implement</button>
            </div>
            <button class="btn-send" id="sendBtn" type="button">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor"><path d="M2 21l21-9L2 3v7l15 2-15 2z"/></svg>
              Send
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>

</div>

<script>
'use strict';
const $ = id => document.getElementById(id);
const messagesEl=$('messages'), welcomeEl=$('welcome'), inputEl=$('msgInput');
const sendBtn=$('sendBtn'), sidebar=$('sidebar'), sessionListEl=$('sessionList');
const pipelineBody=$('pipelineBody'), emptyPipeline=$('emptyPipeline');
const spriteDot=$('spriteDot'), spriteLabel=$('spriteLabel');
const modelBadge=$('modelBadge'), sideSearch=$('sideSearch'), composeHint=$('composeHint');
const themeBtn=$('themeBtn'), sideCollapse=$('sideCollapse'), pipeCollapse=$('pipeCollapse');
const workspaceEl=document.querySelector('.workspace');

// ── theme ─────────────────────────────────────────────────────────────────────
let theme=localStorage.getItem('rc-theme')||'';
if(!theme)theme=matchMedia('(prefers-color-scheme: light)').matches?'light':'dark';
function applyTheme(t){
  theme=t;document.documentElement.dataset.theme=t;
  try{localStorage.setItem('rc-theme',t)}catch{}
  themeBtn.textContent=t==='light'?'☀':'☾';
  themeBtn.title=t==='light'?'Switch to dark theme':'Switch to light theme';
}
applyTheme(theme);
themeBtn.onclick=()=>applyTheme(theme==='light'?'dark':'light');

// ── collapsible panels ────────────────────────────────────────────────────────
const panels=(()=>{try{return JSON.parse(localStorage.getItem('rc-panels')||'{}')||{}}catch{return{}}})();
function applyPanels(){
  workspaceEl.classList.toggle('ws-no-side',!!panels.side);
  workspaceEl.classList.toggle('ws-no-pipe',!!panels.pipe);
  sideCollapse.textContent=panels.side?'»':'«';
  pipeCollapse.textContent=panels.pipe?'«':'»';
}
sideCollapse.onclick=()=>{panels.side=!panels.side;try{localStorage.setItem('rc-panels',JSON.stringify(panels))}catch{}applyPanels()};
pipeCollapse.onclick=()=>{panels.pipe=!panels.pipe;try{localStorage.setItem('rc-panels',JSON.stringify(panels))}catch{}applyPanels()};
applyPanels();

// ── state ────────────────────────────────────────────────────────────────────
// transcripts: {sessionId: {title, updated, messages:[{role,content,report?,tools?,model?}]}}
// history_:    pydantic message-history JSON for the ACTIVE session (model context).
const LS_TRANSCRIPTS='rc-transcripts-v1';
let transcripts={};
try{transcripts=JSON.parse(localStorage.getItem(LS_TRANSCRIPTS)||'{}')||{}}catch{transcripts={}}
let sessionId=localStorage.getItem('rc-session')||'';
let history_='';
let mode='chat';
try{history_=localStorage.getItem('rc-hist-'+sessionId)||''}catch{}
if(!sessionId){sessionId=newSessionId();localStorage.setItem('rc-session',sessionId)}

function newSessionId(){return (crypto.randomUUID?crypto.randomUUID():'s'+Date.now().toString(36)+Math.random().toString(36).slice(2,8))}
function saveTranscripts(){try{localStorage.setItem(LS_TRANSCRIPTS,JSON.stringify(transcripts))}catch{}}
function saveHistory(){try{if(sessionId)localStorage.setItem('rc-hist-'+sessionId,history_||'')}catch{}}

// ── sessions sidebar ─────────────────────────────────────────────────────────
let serverSessions=[];
async function refreshServerSessions(){
  try{
    const r=await fetch('/api/sessions');if(!r.ok)return;
    const d=await r.json();
    serverSessions=Array.isArray(d.sessions)?d.sessions:[];
  }catch{serverSessions=[]}
  renderSessions();
}
function sessionEntry(id){
  if(!transcripts[id])transcripts[id]={title:'',updated:0,messages:[],remote:true};
  return transcripts[id];
}
function allSessions(){
  const map=new Map();
  for(const [id,s] of Object.entries(transcripts)){
    if(s.messages&&s.messages.length||s.title)map.set(id,{id,...s});
  }
  for(const s of serverSessions){
    if(!map.has(s.id))map.set(s.id,{id:s.id,title:s.title||s.id,updated:Date.parse(s.updated||'')||0,messages:[],remote:true});
  }
  return [...map.values()].sort((a,b)=>(b.updated||0)-(a.updated||0));
}
function renderSessions(){
  const q=(sideSearch.value||'').toLowerCase();
  const list=allSessions().filter(s=>!q||(s.title||'').toLowerCase().includes(q));
  sessionListEl.innerHTML='';
  if(!list.length){sessionListEl.innerHTML='<div class="side-empty">No sessions yet</div>';return}
  for(const s of list){
    const item=document.createElement('div');
    item.className='session-item'+(s.id===sessionId?' active':'')+(s.remote?' remote':'');
    const when=s.updated?relTime(s.updated):'';
    item.innerHTML=`<div class="session-main">
        <div class="session-title">${esc(s.title||'Untitled')}</div>
        <div class="session-meta">${esc(when)}</div>
      </div><button class="session-del" type="button" title="Delete">×</button>`;
    item.onclick=e=>{if(e.target.classList.contains('session-del'))return;switchSession(s.id)};
    item.querySelector('.session-del').onclick=e=>{e.stopPropagation();deleteSession(s.id)};
    sessionListEl.appendChild(item);
  }
}
function relTime(ts){
  const d=Date.now()-ts;if(d<60e3)return'just now';if(d<36e5)return Math.floor(d/6e4)+'m ago';
  if(d<864e5)return Math.floor(d/36e5)+'h ago';return new Date(ts).toLocaleDateString();
}
function ensureCurrentEntry(){
  if(!transcripts[sessionId])transcripts[sessionId]={title:'',updated:Date.now(),messages:[]};
  return transcripts[sessionId];
}
function switchSession(id){
  if(id===sessionId)return;
  // persist current transcript first
  saveHistory();saveTranscripts();
  sessionId=id;localStorage.setItem('rc-session',id);
  history_=localStorage.getItem('rc-hist-'+id)||'';
  const s=transcripts[id]||{messages:[]};
  renderTranscript(s.messages||[]);
  renderSessions();
  sidebar.classList.remove('open');
  inputEl.focus();
}
function deleteSession(id){
  delete transcripts[id];
  try{localStorage.removeItem('rc-hist-'+id)}catch{}
  if(id===sessionId){startNewSession()}else{saveTranscripts();renderSessions()}
}
function startNewSession(){
  sessionId=newSessionId();localStorage.setItem('rc-session',sessionId);
  history_='';saveTranscripts();
  messagesEl.innerHTML='';messagesEl.appendChild(welcomeEl);welcomeEl.hidden=false;
  clearTrace();setSpriteIdle();renderSessions();inputEl.focus();
}
function renderTranscript(msgs){
  messagesEl.innerHTML='';
  if(!msgs||!msgs.length){messagesEl.appendChild(welcomeEl);welcomeEl.hidden=false;return}
  welcomeEl.hidden=true;
  for(const m of msgs){
    if(m.role==='user')appendUserMsg(m.content);
    else{
      const row=agentRow();
      const c=row.querySelector('.agent-content');
      if(m.report)c.replaceChildren(reportCard(m.report));
      else{c.classList.add('md');c.innerHTML=md(m.content)}
      const cb=cotBlock(m.thinking,m.flow);
      if(cb)c.prepend(cb);
      if(m.tools&&m.tools.length)row.querySelector('.agent-body').appendChild(toolChips(m.tools));
      if(m.model)row.querySelector('.agent-name').insertAdjacentHTML('beforeend',` <span class="model-tag">· ${esc(shortModel(m.model))}</span>`);
    }
  }
  messagesEl.scrollTop=messagesEl.scrollHeight;
}
$('sideNew').onclick=startNewSession;
$('newBtn').onclick=startNewSession;
$('burger').onclick=()=>sidebar.classList.toggle('open');
sideSearch.addEventListener('input',renderSessions);
document.addEventListener('click',e=>{if(window.innerWidth<=800&&sidebar.classList.contains('open')&&!sidebar.contains(e.target)&&!$('burger').contains(e.target))sidebar.classList.remove('open')});
refreshServerSessions();
renderSessions();
// restore current transcript if present
(function(){const s=transcripts[sessionId];if(s&&s.messages&&s.messages.length)renderTranscript(s.messages)})();

// ── sprite + model status ────────────────────────────────────────────────────
function setSpriteRunning(){spriteDot.classList.remove('idle');spriteLabel.textContent='Sprite · running'}
function setSpriteIdle(){spriteDot.classList.add('idle');spriteLabel.textContent='Sprite · idle'}
function shortModel(spec){
  if(!spec)return'';
  const s=String(spec).replace(/^[a-z]+:/,'');
  const parts=s.split('/');return parts[parts.length-1]||s;
}
function setModelBadge(spec,fallback){
  const name=shortModel(spec)||'model';
  modelBadge.textContent=name;
  modelBadge.classList.toggle('fallback',!!fallback);
  modelBadge.title=(fallback?'fallback → ':'model: ')+spec;
}

// ── pipeline trace ────────────────────────────────────────────────────────────
const STAGE_ICONS={connector:'🔌',discovery:'🔍',metadata:'📋',inspect:'📄',evaluate:'⚖️',vectors:'🧠',verdict:'🏁',implement:'⚙️',sprite:'🛰',tool:'🔧',heartbeat:'·',error:'✗',done:'✓'};
const STAGE_LABELS={connector:'Connector',discovery:'Discovery',metadata:'Metadata',inspect:'Inspect',evaluate:'Evaluate',vectors:'Vectors',verdict:'Verdict',implement:'Implement',sprite:'Sprite',tool:'Tool call',heartbeat:'Heartbeat',error:'Error',done:'Done'};
let currentStageEl=null, currentStageName='', toolPillsEl=null;

function getOrCreateStage(name){
  if(currentStageName===name&&currentStageEl)return currentStageEl;
  emptyPipeline.hidden=true;
  const el=document.createElement('div');el.className='stage';
  el.innerHTML=`<div class="stage-icon running">${STAGE_ICONS[name]||'·'}</div>
    <div class="stage-body">
      <div class="stage-name">${STAGE_LABELS[name]||name}</div>
      <div class="stage-detail"></div>
    </div>
    <div class="stage-time"></div>`;
  pipelineBody.appendChild(el);
  el._start=Date.now();
  currentStageEl=el;currentStageName=name;toolPillsEl=null;
  return el;
}
function finishStage(el,ok=true){
  if(!el)return;
  el.querySelector('.stage-icon').className='stage-icon '+(ok?'done':'error');
  const elapsed=((Date.now()-el._start)/1000).toFixed(1);
  el.querySelector('.stage-time').textContent=elapsed+'s';
}
function pushStage(stage,message){
  if(stage==='heartbeat')return;
  if(stage==='tool'){
    if(!toolPillsEl){
      toolPillsEl=document.createElement('div');toolPillsEl.className='tool-calls';
      pipelineBody.appendChild(toolPillsEl);
    }
    const pill=document.createElement('span');pill.className='tool-pill';pill.textContent=message||stage;
    toolPillsEl.appendChild(pill);
    return;
  }
  if(currentStageEl&&currentStageName!==stage)finishStage(currentStageEl);
  const el=getOrCreateStage(stage);
  el.querySelector('.stage-detail').textContent=message||'';
  if(stage==='done'||stage==='error'){finishStage(el,stage!=='error');currentStageEl=null;currentStageName=''}
  pipelineBody.scrollTop=pipelineBody.scrollHeight;
}
function pushVerdictBanner(r){
  if(!r||!r.plan)return;
  const v=(r.plan.recommended_verdict||'').toLowerCase().replace(/[^a-z]/g,'');
  const b=document.createElement('div');
  b.className='verdict-banner v-'+v;
  b.innerHTML=`<div class="verdict-label">${r.plan.recommended_verdict||'Verdict'}</div>
    ${r.plan.recommended_repository?`<div class="verdict-repo">${esc(r.plan.recommended_repository)}</div>`:''}
    ${r.plan.summary?`<div class="verdict-summary">${esc(r.plan.summary.slice(0,200)+(r.plan.summary.length>200?'…':''))}</div>`:''}`;
  pipelineBody.appendChild(b);
  pipelineBody.scrollTop=pipelineBody.scrollHeight;
}
function clearTrace(){
  pipelineBody.innerHTML='';pipelineBody.appendChild(emptyPipeline);
  emptyPipeline.hidden=false;currentStageEl=null;currentStageName='';toolPillsEl=null;
}

// ── utilities ────────────────────────────────────────────────────────────────
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function escAttr(s){return esc(s).replace(/'/g,'&#39;')}
function mdInline(t){
  // order matters: code spans first so their contents stay literal
  t=esc(t);
  t=t.replace(/`([^`\n]+)`/g,'<code>$1</code>');
  t=t.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g,'<img alt="$1" src="$2" style="max-width:100%"/>');
  t=t.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g,'<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  t=t.replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>');
  t=t.replace(/(^|[^*])\*([^*\n]+)\*/g,'$1<em>$2</em>');
  t=t.replace(/~~([^~]+)~~/g,'<del>$1</del>');
  return t;
}
function isTableSep(line){return /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(line)&&line.includes('-')}
function splitRow(line){return line.trim().replace(/^\||\|$/g,'').split('|').map(c=>c.trim())}
function md(src){
  const lines=String(src||'').replace(/\r\n/g,'\n').split('\n');
  let out='',inCode=false,buf=[],inList=false,listType='',inTable=false,lang='',para=[];
  const flushPara=()=>{if(para.length){out+='<p>'+para.map(mdInline).join('<br>')+'</p>';para=[]}};
  const closeList=()=>{if(inList){out+=listType==='ol'?'</ol>':'</ul>';inList=false;listType=''}};
  const closeTable=()=>{if(inTable){out+='</tbody></table>';inTable=false}};
  for(let i=0;i<lines.length;i++){
    const line=lines[i];
    const fence=line.match(/^\s*```(\w*)/);
    if(fence){
      if(inCode){
        out+=`<div class="codewrap"><div class="code-head"><span>${esc(lang||'text')}</span><button class="copy-btn" type="button">Copy</button></div><pre><code>${esc(buf.join('\n'))}</code></pre></div>`;
        buf=[];inCode=false;lang='';
      }else{flushPara();closeList();closeTable();inCode=true;lang=fence[1]||''}
      continue;
    }
    if(inCode){buf.push(line);continue}
    // tables: header row, separator row, body rows
    if(/^\s*\|.*\|\s*$/.test(line)){
      const next=lines[i+1]||'';
      if(!inTable&&isTableSep(next)){
        flushPara();closeList();
        const heads=splitRow(line);
        out+='<table><thead><tr>'+heads.map(h=>'<th>'+mdInline(h)+'</th>').join('')+'</tr></thead><tbody>';
        inTable=true;i++;continue;
      }
      if(inTable){
        out+='<tr>'+splitRow(line).map(c=>'<td>'+mdInline(c)+'</td>').join('')+'</tr>';continue;
      }
    }else if(inTable){closeTable()}
    if(/^\s*[-*_]{3,}\s*$/.test(line)){flushPara();closeList();closeTable();out+='<hr>';continue}
    const h=line.match(/^(#{1,4})\s+(.*)/);
    if(h){flushPara();closeList();closeTable();const n=Math.min(h[1].length+1,4);out+=`<h${n}>${mdInline(h[2])}</h${n}>`;continue}
    const bq=line.match(/^\s*&gt;\s?(.*)/)||line.match(/^\s*>\s?(.*)/);
    if(bq){flushPara();closeList();closeTable();out+='<blockquote>'+mdInline(bq[1])+'</blockquote>';continue}
    const ul=line.match(/^\s*[-*+]\s+(.*)/);
    const ol=line.match(/^\s*\d+[.)]\s+(.*)/);
    if(ul||ol){
      flushPara();closeTable();
      const want=ol?'ol':'ul';
      if(!inList||listType!==want){closeList();out+=want==='ol'?'<ol>':'<ul>';inList=true;listType=want}
      out+='<li>'+mdInline((ul||ol)[1])+'</li>';continue;
    }
    closeList();
    if(line.trim()===''){flushPara();continue}
    para.push(line);
  }
  if(inCode)out+=`<div class="codewrap"><div class="code-head"><span>${esc(lang||'text')}</span><button class="copy-btn" type="button">Copy</button></div><pre><code>${esc(buf.join('\n'))}</code></pre></div>`;
  closeList();closeTable();flushPara();return out;
}

// ── report card ───────────────────────────────────────────────────────────────
function reportCard(r){
  r=r||{};
  const wrap=document.createElement('div');wrap.className='report-card';
  const verdict=(r.plan&&r.plan.recommended_verdict)||'InsufficientEvidence';
  const vc='v-'+verdict.toLowerCase().replace(/[^a-z]/g,'');
  const light=document.documentElement.dataset.theme==='light';
  const verdictColors=light?{
    'v-use':'background:#e6f4e7;border-color:#b9dcc0;color:#2e8b3a',
    'v-fork':'background:#faf2dc;border-color:#e8d5a4;color:#9a7014',
    'v-combine':'background:#e9effc;border-color:#c3d2f4;color:#2563c4',
    'v-build':'background:#e9effc;border-color:#c3d2f4;color:#2563c4',
    'v-insufficientevidence':'background:#fbe9ec;border-color:#f0c3c9;color:#c23646',
  }:{
    'v-use':'background:#0f1f10;border-color:#1e3d1e;color:#7bc96f',
    'v-fork':'background:#1f1a0e;border-color:#3d3010;color:#d4a843',
    'v-combine':'background:#0e1525;border-color:#1a2e50;color:#6b9ff0',
    'v-build':'background:#0e1525;border-color:#1a2a4a;color:#6b9ff0',
    'v-insufficientevidence':'background:#1e0f10;border-color:#3d1a1c;color:#e06c75',
  };
  const head=document.createElement('div');head.className='rc-head';
  const badge=document.createElement('span');badge.className='rc-verdict';badge.setAttribute('style',verdictColors[vc]||'');badge.textContent=verdict;
  const title=document.createElement('span');title.className='rc-title';title.textContent=(r.spec&&r.spec.title)||'Reuse report';
  head.append(badge,title);wrap.append(head);
  const body=document.createElement('div');body.className='rc-body';
  const p=r.plan;
  if(p){
    if(p.recommended_repository){
      const repo=document.createElement('div');repo.className='rc-foundation';
      const full=p.recommended_repository;
      const label=document.createElement('span');label.className='repo';
      label.textContent=full+(p.recommended_commit?' @ '+String(p.recommended_commit).slice(0,10):'');
      const link=document.createElement('a');link.href='https://github.com/'+full;link.target='_blank';link.rel='noopener';
      link.style.cssText='font:12px var(--mono);color:var(--blue);white-space:nowrap;flex-shrink:0';
      link.textContent='GitHub ↗';
      const cp=document.createElement('button');cp.className='clone-btn';cp.type='button';cp.textContent='copy clone';
      cp.onclick=()=>{navigator.clipboard&&navigator.clipboard.writeText('git clone https://github.com/'+full);cp.textContent='copied';setTimeout(()=>cp.textContent='copy clone',1500)};
      repo.append(label,link,cp);body.append(repo);
    }
    if(p.summary){const s=document.createElement('div');s.className='rc-summary';s.textContent=p.summary;body.append(s)}
    const section=(label,items)=>{
      if(!items||!items.length)return;
      const sec=document.createElement('div');
      sec.innerHTML='<div class="rc-section-label">'+esc(label)+'</div>';
      const ul=document.createElement('ul');ul.className='rc-list';
      items.forEach(i=>{const li=document.createElement('li');li.textContent=i;ul.append(li)});
      sec.append(ul);body.append(sec);
    };
    section('Next steps',p.next_steps);
    section('Risks',p.risks);
    section('Missing functionality',p.missing_functionality);
  }
  const evals=(r.evaluations||[]).slice().sort((a,b)=>(b.score||0)-(a.score||0));
  if(evals.length){
    const sec=document.createElement('div');
    sec.innerHTML='<div class="rc-section-label">Candidates</div>';
    const cw=document.createElement('div');cw.className='cands-wrap';
    evals.forEach(ev=>{
      const c=document.createElement('div');c.className='cand-card';
      const nameEl=document.createElement('a');
      nameEl.className='cand-name';nameEl.href='https://github.com/'+(ev.full_name||'');
      nameEl.target='_blank';nameEl.rel='noopener';nameEl.textContent=ev.full_name||'unknown';
      c.innerHTML=`<div class="cand-top"></div>
        <div class="cand-meta">${esc([ev.verdict,ev.license_spdx||'',ev.commit_sha?String(ev.commit_sha).slice(0,10):''].filter(Boolean).join(' · '))}</div>`;
      const top=c.querySelector('.cand-top');
      top.append(nameEl);
      const sc=document.createElement('span');sc.className='cand-score';sc.textContent=ev.score==null?'':ev.score;top.append(sc);
      (ev.feature_breakdown||[]).forEach(f=>{
        const row=document.createElement('div');row.className='feat-row';
        const st=String(f.status||'').toLowerCase();
        const stClass=st==='covered'?'covered':st==='partial'?'partial':'missing';
        row.innerHTML=`<span class="feat-name">${esc(f.feature_name)}</span>
          <span class="feat-status ${stClass}">${esc(f.status)}</span>
          <span class="feat-ev" title="${escAttr(f.evidence_location||'')}">${esc(f.evidence_type+(f.evidence_location?' @ '+f.evidence_location:''))}</span>`;
        c.append(row);
      });
      cw.append(c);
    });
    sec.append(cw);body.append(sec);
  }
  wrap.append(body);
  return wrap;
}

// ── render messages ───────────────────────────────────────────────────────────
function appendUserMsg(text){
  welcomeEl.hidden=true;
  const el=document.createElement('div');el.className='msg-user';el.textContent=text;
  messagesEl.append(el);el.scrollIntoView({behavior:'smooth',block:'end'});return el;
}
function toolChips(tools){
  const wrap=document.createElement('div');wrap.className='tool-chips';
  const shown=tools.slice(0,12);
  shown.forEach(t=>{const c=document.createElement('span');c.className='tool-chip';c.textContent=t;wrap.append(c)});
  if(tools.length>shown.length){const m=document.createElement('span');m.className='tool-more';m.textContent='+'+(tools.length-shown.length)+' more';wrap.append(m)}
  return wrap;
}
function cotBlock(thinking,flow){
  const hasFlow=flow&&flow.length;
  if(!thinking&&!hasFlow)return null;
  const d=document.createElement('details');d.className='cot';
  const sum=document.createElement('summary');sum.textContent='Agent trace';
  const body=document.createElement('div');body.className='cot-body';
  if(thinking){const t=document.createElement('div');t.className='cot-think md';t.innerHTML=md(thinking);body.append(t)}
  if(hasFlow){
    const fl=document.createElement('div');fl.className='flow';
    for(const f of flow){
      const row=document.createElement('div');row.className='flow-row f-'+(f.type||'');
      if(f.type==='tool_call'){
        row.innerHTML=`<span class="flow-ico">⚙</span><span class="flow-name">${esc(f.name)}</span><span class="flow-detail" title="${escAttr(f.args||'')}">${esc(f.args||'')}</span>`;
      }else if(f.type==='tool_result'){
        const oc=f.outcome&&f.outcome!=='success'?' ('+esc(f.outcome)+')':'';
        row.innerHTML=`<span class="flow-ico">↩</span><span class="flow-name">${esc(f.name)}${oc}</span><span class="flow-detail" title="${escAttr(f.preview||'')}">${esc(f.preview||'')}</span>`;
      }else{
        row.innerHTML=`<span class="flow-ico">💬</span><span class="flow-detail flow-llm">${esc(f.text||'')}</span>`;
      }
      fl.append(row);
    }
    body.append(fl);
  }
  d.append(sum,body);return d;
}
function agentRow(){
  welcomeEl.hidden=true;
  const row=document.createElement('div');row.className='msg-agent';
  row.innerHTML=`<div class="agent-avatar">R</div>
    <div class="agent-body">
      <div class="agent-name">ReuseCode</div>
      <div class="agent-content pending"></div>
    </div>`;
  messagesEl.append(row);
  row.scrollIntoView({behavior:'smooth',block:'end'});
  return row;
}
function addLiveLogEntry(el,stage,message){
  if(stage==='heartbeat')return;
  const e=document.createElement('div');e.className='log-entry';
  e.innerHTML=`<span class="log-stage">${esc(stage)}</span><span class="log-msg">${esc(message||'')}</span>`;
  el.append(e);el.scrollTop=el.scrollHeight;
}
function appendAgentMsg(){
  const row=agentRow();
  const content=row.querySelector('.agent-content');
  const liveLog=document.createElement('div');liveLog.className='live-log';
  liveLog.innerHTML='<div class="live-log-head"><span style="color:var(--accent)">▶</span> Running…</div><div class="live-log-entries"></div>';
  content.after(liveLog);
  return {row,content,liveLog,llEntries:liveLog.querySelector('.live-log-entries')};
}
function recordUser(text){
  const s=ensureCurrentEntry();
  if(!s.title)s.title=text.slice(0,48);
  s.updated=Date.now();
  s.messages.push({role:'user',content:text});
  saveTranscripts();renderSessions();
}
function recordAssistant(content,extra){
  const s=ensureCurrentEntry();s.updated=Date.now();
  s.messages.push(Object.assign({role:'assistant',content},extra||{}));
  saveTranscripts();renderSessions();
}

// ── mode selector ─────────────────────────────────────────────────────────────
const MODE_HINTS={chat:'Enter to send · Shift+Enter for newline',research:'Research mode — full pipeline, no implementation',implement:'Implement mode — researches, then clones and adapts the best foundation'};
document.querySelectorAll('.mode-btn').forEach(b=>b.onclick=()=>{
  document.querySelectorAll('.mode-btn').forEach(x=>x.classList.remove('active'));
  b.classList.add('active');mode=b.dataset.mode;composeHint.textContent=MODE_HINTS[mode];
});

// ── copy buttons (delegated) ─────────────────────────────────────────────────
messagesEl.addEventListener('click',e=>{
  if(e.target.classList.contains('copy-btn')){
    const code=e.target.closest('.codewrap')&&e.target.closest('.codewrap').querySelector('code');
    if(code&&navigator.clipboard){navigator.clipboard.writeText(code.textContent)}
    e.target.textContent='Copied';setTimeout(()=>e.target.textContent='Copy',1500);
  }
});

// ── submit ────────────────────────────────────────────────────────────────────
function setBusy(v){sendBtn.disabled=v;if(v)setSpriteRunning();else setSpriteIdle()}
function sseDone(ev,content,tools,liveLog,row){
  liveLog&&liveLog.remove();
  content.classList.remove('pending');
  content.classList.add('md');
  const cot=cotBlock(ev.thinking,ev.flow);
  if(cot)content.appendChild(cot);
  content.insertAdjacentHTML('beforeend',md(ev.response||''));
  if(tools.length)row.querySelector('.agent-body').appendChild(toolChips(tools));
  if(ev.model){setModelBadge(ev.model,ev.fallback_used);row.querySelector('.agent-name').insertAdjacentHTML('beforeend',` <span class="model-tag">· ${esc(shortModel(ev.model))}${ev.fallback_used?' (fallback)':''}</span>`)}
  history_=ev.message_history||history_;saveHistory();
  return ev.response||'';
}

async function submit(){
  const text=inputEl.value.trim();if(!text||sendBtn.disabled)return;
  inputEl.value='';setBusy(true);
  appendUserMsg(text);recordUser(text);
  clearTrace();
  const {row,content,liveLog,llEntries}=appendAgentMsg();
  const tools=[];
  if(mode==='chat'){
    try{
      const resp=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({message:text,message_history:history_,session_id:sessionId})});
      if(!resp.ok)throw new Error((await resp.text())||'HTTP '+resp.status);
      const reader=resp.body.getReader(),dec=new TextDecoder();let buf='';
      for(;;){
        const {done,value}=await reader.read();if(done)break;
        buf+=dec.decode(value,{stream:true});
        let idx;
        while((idx=buf.indexOf('\n\n'))>=0){
          const chunk=buf.slice(0,idx);buf=buf.slice(idx+2);
          for(const line of chunk.split('\n')){
            if(!line.startsWith('data: '))continue;
            let ev;try{ev=JSON.parse(line.slice(6))}catch{continue}
            pushStage(ev.stage,ev.message||ev.response||'');
            addLiveLogEntry(llEntries,ev.stage,ev.message||'');
            if(ev.stage==='tool')tools.push(ev.message||'');
            if(ev.stage==='done'){
              const resp_text=sseDone(ev,content,tools,liveLog,row);
              recordAssistant(resp_text,{tools:tools.slice(),model:ev.model,fallback:!!ev.fallback_used,thinking:ev.thinking||'',flow:ev.flow||[]});
            }
            if(ev.stage==='error'){
              liveLog.remove();
              content.classList.remove('pending');content.classList.add('error');
              content.textContent='Error: '+(ev.message||'unknown error');
              recordAssistant(content.textContent,{});
            }
          }
        }
      }
    }catch(err){
      liveLog.remove();
      content.classList.remove('pending');content.classList.add('error');
      content.textContent='Could not reach the agent: '+err.message;
      recordAssistant(content.textContent,{});
    }finally{setBusy(false);inputEl.focus();refreshServerSessions()}
    return;
  }
  // research / implement → deterministic pipeline (single response, no SSE)
  pushStage(mode==='implement'?'implement':'discovery',mode==='implement'?'Running full pipeline with implementation…':'Running full research pipeline…');
  try{
    const resp=await fetch('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({idea:text,implement:mode==='implement'})});
    const data=await resp.json().catch(()=>({}));
    if(!resp.ok)throw new Error(data.error||'HTTP '+resp.status);
    liveLog.remove();
    content.classList.remove('pending');
    content.replaceChildren(reportCard(data.report||{}));
    if(data.report)pushVerdictBanner(data.report);
    finishStage(currentStageEl);currentStageEl=null;currentStageName='';
    recordAssistant('Research report',{report:data.report||{}});
  }catch(err){
    liveLog.remove();
    content.classList.remove('pending');content.classList.add('error');
    content.textContent=(mode==='implement'?'Implementation':'Research')+' failed: '+err.message;
    pushStage('error',err.message);
    recordAssistant(content.textContent,{});
  }finally{setBusy(false);inputEl.focus();refreshServerSessions()}
}

sendBtn.addEventListener('click',submit);
inputEl.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();submit()}});
// warm the sprite on page load so the first message isn't a cold start
fetch('/api/warmup').catch(()=>{});
</script>
</body>
</html>
"""
