"""HTML/JS for the built-in ReuseCode Lab UI served by ``reusecode web``.

Findings-first workspace: idea intake and evidence board in the center,
conversation as a supporting rail. No external assets — everything is inline
so the page works on a cold Sprite with no CDN access.
"""

CHAT_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"/>
<title>ReuseCode</title>
<style>
:root{
  --bg:#e8edf2;
  --bg-lab:#f3f6f9;
  --surface:#fbfcfd;
  --panel:#eef2f6;
  --border:#d3dae3;
  --border2:#c0c9d6;
  --text:#1a2330;
  --muted:#5a687c;
  --dim:#8a96a8;
  --accent:#0d7a72;
  --accent2:#0a5f59;
  --accent-ink:#f4fffd;
  --copper:#c45c26;
  --copper-bg:#faf0e8;
  --copper-border:#e8c4a8;
  --green:#1f7a3a;--green-bg:#e4f3e8;--green-border:#b5d9bf;
  --yellow:#9a6b10;--yellow-bg:#faf3e0;--yellow-border:#e5d2a0;
  --blue:#215a9a;--blue-bg:#e8f0f8;--blue-border:#b8cce0;
  --red:#b8323e;--red-bg:#f9e8ea;--red-border:#e8b8be;
  --display:"Avenir Next","Segoe UI Variable","Gill Sans","Trebuchet MS",sans-serif;
  --sans:"Segoe UI Variable","Avenir Next","Gill Sans","Trebuchet MS",sans-serif;
  --mono:ui-monospace,"Cascadia Mono","SF Mono",Menlo,Consolas,monospace;
  --rail:340px;
  --side:220px;
  --grid:rgba(26,35,48,.045);
}
[data-theme="dark"]{
  --bg:#10151c;--bg-lab:#121820;--surface:#171e28;--panel:#1c2430;
  --border:#2a3342;--border2:#364152;
  --text:#e6edf5;--muted:#8b9bb0;--dim:#5c6b80;
  --accent:#2db5a8;--accent2:#23998e;--accent-ink:#041412;
  --copper:#e08a52;--copper-bg:#2a1c12;--copper-border:#5a3a22;
  --green:#6dca7c;--green-bg:#122418;--green-border:#2a4a32;
  --yellow:#d4a843;--yellow-bg:#241c0c;--yellow-border:#4a3a14;
  --blue:#6ba3e0;--blue-bg:#121c2a;--blue-border:#2a3e58;
  --red:#e0707a;--red-bg:#2a1418;--red-border:#5a2830;
  --grid:rgba(230,237,245,.04);
}
*{box-sizing:border-box;margin:0;padding:0}
html,body{height:100%}
body{
  background:var(--bg);color:var(--text);font:14px/1.55 var(--sans);
  display:flex;flex-direction:column;height:100vh;height:100dvh;overflow:hidden;
}
a{color:var(--blue);text-decoration:none}
a:hover{text-decoration:underline}

/* ── top bar ── */
.topbar{
  height:52px;min-height:52px;border-bottom:1px solid var(--border);
  display:flex;align-items:center;gap:0;padding:0 16px;background:var(--surface);
  flex-shrink:0;z-index:20;
}
.logo{display:flex;align-items:center;gap:10px;padding-right:16px;border-right:1px solid var(--border)}
.logo-mark{
  width:28px;height:28px;border-radius:8px;background:var(--accent);color:var(--accent-ink);
  display:grid;place-items:center;font:800 13px var(--display);letter-spacing:-.04em;flex-shrink:0;
}
.logo-word{font:700 16px/1 var(--display);letter-spacing:-.03em}
.logo-tag{display:block;font:500 10px var(--sans);color:var(--muted);letter-spacing:.08em;text-transform:uppercase;margin-top:3px}
.topbar-mid{flex:1;display:flex;align-items:center;gap:10px;padding:0 16px;min-width:0;overflow:hidden}
.sprite-badge,.model-badge{
  display:flex;align-items:center;gap:6px;font-size:12px;color:var(--muted);
  border:1px solid var(--border2);border-radius:6px;padding:3px 9px;white-space:nowrap;background:var(--panel);
}
.model-badge{font-family:var(--mono);font-size:11px}
.model-badge.fallback{border-color:var(--yellow-border);color:var(--yellow);background:var(--yellow-bg)}
.sprite-dot{width:6px;height:6px;border-radius:50%;background:var(--green)}
.sprite-dot.idle{background:var(--dim)}
.topbar-actions{display:flex;gap:8px;align-items:center}
.btn-ghost{background:none;border:1px solid var(--border2);color:var(--muted);border-radius:7px;padding:5px 12px;font:inherit;font-size:12px;cursor:pointer}
.btn-ghost:hover{border-color:var(--dim);color:var(--text)}
.burger{display:none;background:none;border:1px solid var(--border2);color:var(--muted);border-radius:7px;width:32px;height:32px;cursor:pointer;font-size:15px;line-height:1}
.mobile-tabs{display:none;gap:4px;margin-left:8px}
.mobile-tab{background:none;border:1px solid var(--border2);color:var(--muted);border-radius:6px;padding:4px 10px;font:600 11px var(--sans);cursor:pointer}
.mobile-tab.active{background:var(--accent);border-color:var(--accent);color:var(--accent-ink)}

/* ── workspace ── */
.workspace{
  flex:1;display:grid;grid-template-columns:var(--side) minmax(0,1fr) var(--rail);
  overflow:hidden;min-height:0;min-width:0;
}
.workspace.ws-no-side{grid-template-columns:minmax(0,1fr) var(--rail)}
.workspace.ws-no-rail{grid-template-columns:var(--side) minmax(0,1fr)}
.workspace.ws-no-side.ws-no-rail{grid-template-columns:1fr}

/* ── sessions ── */
.sidebar{border-right:1px solid var(--border);display:flex;flex-direction:column;overflow:hidden;background:var(--surface)}
.side-head{padding:12px 12px 8px;border-bottom:1px solid var(--border)}
.side-title{font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.1em;color:var(--muted);margin-bottom:8px;display:flex;justify-content:space-between;align-items:center}
.side-new{background:var(--accent);border:none;color:var(--accent-ink);border-radius:6px;padding:4px 11px;font:700 11px var(--sans);cursor:pointer}
.side-new:hover{background:var(--accent2)}
.side-search{width:100%;background:var(--panel);border:1px solid var(--border2);border-radius:7px;color:var(--text);font:12px var(--sans);padding:6px 10px;outline:none;margin-bottom:8px}
.side-search:focus{border-color:var(--accent)}
.side-search::placeholder{color:var(--dim)}
.session-list{flex:1;overflow-y:auto;padding:4px 8px 12px}
.session-item{display:flex;align-items:center;gap:8px;padding:8px 9px;border-radius:8px;cursor:pointer;border:1px solid transparent}
.session-item:hover{background:var(--panel)}
.session-item.active{background:var(--panel);border-color:var(--border2)}
.session-item.remote .session-title::after{content:' ·';color:var(--dim)}
.session-main{min-width:0;flex:1}
.session-title{font-size:12.5px;font-weight:500;color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.session-meta{font-size:10.5px;color:var(--dim);margin-top:1px}
.session-del{background:none;border:none;color:var(--dim);cursor:pointer;font-size:13px;padding:2px 5px;border-radius:4px;flex-shrink:0;opacity:0}
.session-item:hover .session-del{opacity:1}
.session-del:hover{color:var(--red)}
.side-empty{padding:20px 14px;color:var(--dim);font-size:12px;text-align:center}
.side-actions{display:flex;gap:5px;align-items:center}
.panel-collapse{background:none;border:1px solid var(--border2);color:var(--muted);border-radius:5px;min-width:20px;height:20px;font-size:11px;cursor:pointer;line-height:1;padding:0 3px;flex-shrink:0}
.panel-collapse:hover{color:var(--text);border-color:var(--dim)}

/* ── lab (center) ── */
.lab{
  display:flex;flex-direction:column;overflow:hidden;min-width:0;min-height:0;
  background:
    linear-gradient(180deg,var(--bg-lab),var(--bg-lab)),
    repeating-linear-gradient(0deg,transparent,transparent 23px,var(--grid) 23px,var(--grid) 24px),
    repeating-linear-gradient(90deg,transparent,transparent 23px,var(--grid) 23px,var(--grid) 24px);
  background-blend-mode:normal;
}
.lab-head{
  display:flex;flex-direction:column;gap:10px;padding:12px 18px;
  border-bottom:1px solid var(--border);background:color-mix(in srgb,var(--surface) 88%,transparent);
  backdrop-filter:blur(6px);flex-shrink:0;
}
.lab-head-row{display:flex;align-items:center;justify-content:space-between;gap:12px}
.lab-label{font:600 11px var(--sans);letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.stepper{display:flex;align-items:center;gap:0;overflow-x:auto;padding-bottom:2px}
.step{
  display:flex;align-items:center;gap:6px;font:600 11px var(--sans);color:var(--dim);
  padding:4px 8px;white-space:nowrap;position:relative;
}
.step:not(:last-child)::after{content:'';width:18px;height:1px;background:var(--border2);margin:0 2px}
.step-dot{
  width:8px;height:8px;border-radius:50%;border:1.5px solid var(--border2);background:var(--panel);flex-shrink:0;
}
.step.done{color:var(--text)}
.step.done .step-dot{border-color:var(--accent);background:var(--accent)}
.step.running{color:var(--copper)}
.step.running .step-dot{border-color:var(--copper);background:var(--copper);animation:pulse 1.2s ease-in-out infinite}
.step.error{color:var(--red)}
.step.error .step-dot{border-color:var(--red);background:var(--red)}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.35}}
.lab-stage-detail{font:12px var(--mono);color:var(--muted);min-height:1.2em;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.lab-body{flex:1;overflow-y:auto;min-height:0}

/* intake */
.intake{
  min-height:100%;display:flex;flex-direction:column;justify-content:center;
  padding:clamp(28px,6vh,64px) clamp(20px,5vw,56px) 40px;max-width:720px;margin:0 auto;width:100%;
}
.intake-brand{font:800 clamp(36px,6vw,56px)/1 var(--display);letter-spacing:-.045em;color:var(--text);margin-bottom:14px}
.intake-brand span{color:var(--accent)}
.intake h1{font:600 clamp(20px,3vw,28px)/1.25 var(--display);letter-spacing:-.03em;margin-bottom:10px;max-width:18ch}
.intake-lead{font-size:15px;color:var(--muted);line-height:1.6;max-width:42ch;margin-bottom:28px}
.intake-box{
  background:var(--surface);border:1px solid var(--border2);border-radius:14px;padding:14px;
  box-shadow:0 1px 0 rgba(255,255,255,.5) inset,0 12px 40px rgba(26,35,48,.06);
}
[data-theme="dark"] .intake-box{box-shadow:0 12px 40px rgba(0,0,0,.25)}
.intake-box textarea{
  width:100%;border:none;outline:none;background:transparent;color:var(--text);
  font:15px/1.55 var(--sans);resize:none;min-height:96px;
}
.intake-box textarea::placeholder{color:var(--dim)}
.intake-actions{display:flex;align-items:center;gap:14px;margin-top:12px;flex-wrap:wrap}
.btn-research{
  background:var(--accent);border:none;color:var(--accent-ink);border-radius:9px;
  padding:10px 18px;font:700 13px var(--sans);cursor:pointer;letter-spacing:-.01em;
}
.btn-research:hover{background:var(--accent2)}
.btn-research:disabled{opacity:.45;cursor:not-allowed}
.btn-link{background:none;border:none;color:var(--muted);font:600 13px var(--sans);cursor:pointer;padding:0;text-decoration:underline;text-underline-offset:3px}
.btn-link:hover{color:var(--text)}
.examples{margin-top:28px}
.examples-label{font:600 10px var(--sans);letter-spacing:.12em;text-transform:uppercase;color:var(--dim);margin-bottom:10px}
.examples a,.examples button{
  display:block;width:100%;text-align:left;background:none;border:none;border-top:1px solid var(--border);
  padding:11px 0;font:13.5px/1.5 var(--sans);color:var(--muted);cursor:pointer;
}
.examples a:hover,.examples button:hover{color:var(--text)}
.examples button:last-child{border-bottom:1px solid var(--border)}

/* findings board */
.findings{display:none;padding:18px clamp(16px,3vw,28px) 40px;max-width:960px;margin:0 auto;width:100%}
.findings.visible{display:block}
.verdict-hero{
  border:1px solid var(--border2);border-radius:14px;padding:18px 20px;background:var(--surface);
  margin-bottom:18px;
}
.verdict-hero.v-use{border-color:var(--green-border);background:var(--green-bg)}
.verdict-hero.v-fork{border-color:var(--copper-border);background:var(--copper-bg)}
.verdict-hero.v-combine,.verdict-hero.v-build{border-color:var(--blue-border);background:var(--blue-bg)}
.verdict-hero.v-insufficientevidence{border-color:var(--red-border);background:var(--red-bg)}
.vh-label{font:700 11px var(--sans);letter-spacing:.14em;text-transform:uppercase;margin-bottom:8px}
.verdict-hero.v-use .vh-label{color:var(--green)}
.verdict-hero.v-fork .vh-label{color:var(--copper)}
.verdict-hero.v-combine .vh-label,.verdict-hero.v-build .vh-label{color:var(--blue)}
.verdict-hero.v-insufficientevidence .vh-label{color:var(--red)}
.vh-title{font:700 clamp(22px,3vw,30px)/1.15 var(--display);letter-spacing:-.03em;margin-bottom:8px}
.vh-summary{font-size:14px;color:var(--muted);line-height:1.55;margin-bottom:14px;max-width:62ch}
.vh-actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.vh-repo{
  font:12px var(--mono);color:var(--blue);background:var(--surface);border:1px solid var(--border2);
  border-radius:7px;padding:6px 10px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:100%;
}
.clone-btn,.gh-btn{
  background:var(--surface);border:1px solid var(--border2);color:var(--muted);border-radius:7px;
  font:11px var(--mono);padding:6px 10px;cursor:pointer;white-space:nowrap;
}
.clone-btn:hover,.gh-btn:hover{color:var(--text);border-color:var(--dim)}
.req-row{display:flex;flex-wrap:wrap;gap:7px;margin-bottom:18px}
.req-chip{
  font:12px var(--sans);border:1px solid var(--border2);border-radius:999px;padding:4px 11px;
  background:var(--surface);color:var(--text);
}
.req-chip .pri{font:600 10px var(--mono);color:var(--dim);margin-left:6px;text-transform:uppercase}
.findings-section{margin-bottom:22px}
.findings-section h2{font:700 12px var(--sans);letter-spacing:.1em;text-transform:uppercase;color:var(--muted);margin-bottom:10px}
.cand-table{width:100%;border-collapse:collapse;font-size:13px;background:var(--surface);border:1px solid var(--border2);border-radius:10px;overflow:hidden}
.cand-table th,.cand-table td{padding:9px 11px;text-align:left;border-bottom:1px solid var(--border);vertical-align:top}
.cand-table th{background:var(--panel);font:600 11px var(--sans);letter-spacing:.06em;text-transform:uppercase;color:var(--muted)}
.cand-table tr:last-child td{border-bottom:none}
.cand-name{font:600 12.5px var(--mono);color:var(--blue)}
.cand-score{font:700 13px var(--mono);color:var(--accent)}
.feat-pills{display:flex;flex-wrap:wrap;gap:4px}
.feat-pill{font:10.5px var(--mono);border-radius:4px;padding:2px 6px;border:1px solid}
.feat-pill.covered{color:var(--green);border-color:var(--green-border);background:var(--green-bg)}
.feat-pill.partial{color:var(--yellow);border-color:var(--yellow-border);background:var(--yellow-bg)}
.feat-pill.missing{color:var(--red);border-color:var(--red-border);background:var(--red-bg)}
.plan-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px}
.plan-block{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:12px 14px}
.plan-block h3{font:700 11px var(--sans);letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin-bottom:8px}
.plan-block ul{list-style:none;display:flex;flex-direction:column;gap:5px}
.plan-block li{font-size:13px;color:var(--text);padding-left:12px;position:relative}
.plan-block li::before{content:'';position:absolute;left:0;top:.55em;width:5px;height:5px;border-radius:50%;background:var(--accent)}
.empty-findings-note{display:none;padding:40px 24px;text-align:center;color:var(--dim);font-size:13px}

/* ── conversation rail ── */
.conv-panel{
  border-left:1px solid var(--border);display:flex;flex-direction:column;overflow:hidden;
  min-height:0;background:var(--surface);
}
.conv-head{
  padding:12px 14px;border-bottom:1px solid var(--border);display:flex;align-items:center;justify-content:space-between;
  flex-shrink:0;
}
.conv-title{font:600 11px var(--sans);letter-spacing:.1em;text-transform:uppercase;color:var(--muted)}
.messages{flex:1;min-height:0;overflow-y:auto;padding:14px 14px 8px;display:flex;flex-direction:column;gap:14px}
.msg-user{
  align-self:stretch;border-left:3px solid var(--copper);padding:8px 0 8px 12px;
  font-size:13.5px;line-height:1.55;color:var(--text);white-space:pre-wrap;word-break:break-word;
  background:transparent;border-radius:0;max-width:100%;
}
.msg-agent{display:block;max-width:100%}
.agent-avatar{display:none}
.agent-body{min-width:0}
.agent-name{font-size:11px;color:var(--muted);margin-bottom:4px;font-weight:600;letter-spacing:.04em}
.agent-name .model-tag{font-family:var(--mono);font-weight:400;opacity:.75}
.agent-content{font-size:13.5px;line-height:1.6;color:var(--text)}
.agent-content.error{color:var(--red)}
.agent-content.pending{color:var(--muted);font-style:italic}
.conv-empty{padding:20px 8px;color:var(--dim);font-size:12.5px;line-height:1.5}

.tool-chips{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}
.tool-chip{font:10.5px var(--mono);border:1px solid var(--border2);border-radius:6px;padding:2px 8px;color:var(--muted);background:var(--panel)}
.tool-more{font:10.5px var(--mono);color:var(--dim)}
.live-log{margin-top:10px;background:var(--panel);border:1px solid var(--border);border-radius:8px;overflow:hidden}
.live-log-head{padding:6px 11px;font:11px var(--mono);color:var(--muted);border-bottom:1px solid var(--border)}
.live-log-entries{padding:8px 11px;display:flex;flex-direction:column;gap:3px;max-height:140px;overflow-y:auto}
.log-entry{font:11px var(--mono);color:var(--muted);display:flex;gap:8px}
.log-stage{color:var(--accent);flex-shrink:0;min-width:72px}
.log-msg{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}

/* legacy report card (kept for transcript embeds) */
.report-card{margin-top:8px;border:1px solid var(--border2);border-radius:10px;overflow:hidden;background:var(--panel)}
.rc-head{padding:10px 12px;border-bottom:1px solid var(--border);display:flex;align-items:center;gap:10px}
.rc-verdict{font:700 10px var(--sans);letter-spacing:.1em;text-transform:uppercase;padding:3px 10px;border-radius:99px;border:1px solid;flex-shrink:0}
.rc-title{font-weight:600;font-size:13px}
.rc-body{padding:10px 12px;display:flex;flex-direction:column;gap:8px}
.rc-foundation{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.rc-foundation .repo{font:12px var(--mono);color:var(--blue);background:var(--surface);border:1px solid var(--border2);border-radius:6px;padding:5px 9px}
.rc-summary{font-size:12.5px;color:var(--muted);line-height:1.55}
.rc-section-label{font:600 10px var(--sans);text-transform:uppercase;letter-spacing:.1em;color:var(--muted);margin-bottom:5px}
.rc-list{list-style:none;display:flex;flex-direction:column;gap:3px}
.rc-list li::before{content:'→ ';color:var(--dim)}
.rc-list li{font-size:12px;color:var(--muted)}
.cands-wrap{display:flex;flex-direction:column;gap:7px}
.cand-card{border:1px solid var(--border);border-radius:8px;padding:9px 11px;background:var(--surface)}
.cand-top{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:4px}
.cand-meta{font-size:11px;color:var(--muted);margin-bottom:6px}
.feat-row{display:grid;grid-template-columns:1fr auto auto;gap:6px;align-items:baseline;font-size:11px;padding:2px 0;border-top:1px solid var(--border)}
.feat-name{color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.feat-status{font-weight:600}
.feat-status.covered{color:var(--green)}
.feat-status.partial{color:var(--yellow)}
.feat-status.missing{color:var(--red)}
.feat-ev{font:10px var(--mono);color:var(--dim);text-align:right;white-space:nowrap}

.md{font-size:13.5px;line-height:1.6}
.md h1,.md h2,.md h3,.md h4{margin:12px 0 6px;font-weight:650;letter-spacing:-.01em;line-height:1.3;font-family:var(--display)}
.md h1{font-size:17px}.md h2{font-size:15px}.md h3{font-size:14px}.md h4{font-size:13px}
.md p{margin-bottom:8px}
.md ul,.md ol{margin:0 0 8px;padding-left:20px}
.md li{margin:2px 0}
.md li::marker{color:var(--dim)}
.md blockquote{border-left:3px solid var(--border2);padding:2px 10px;color:var(--muted);margin:0 0 8px}
.md hr{border:none;border-top:1px solid var(--border);margin:12px 0}
.md table{border-collapse:collapse;margin:8px 0;font-size:12.5px;width:100%}
.md th,.md td{border:1px solid var(--border2);padding:5px 8px;text-align:left;vertical-align:top}
.md th{background:var(--panel);font-weight:600}
.md code{font:11.5px var(--mono);background:var(--panel);border:1px solid var(--border2);border-radius:4px;padding:1px 5px}
.md a{word-break:break-all}
.codewrap{position:relative;margin:8px 0;border:1px solid var(--border);border-radius:8px;overflow:hidden;background:var(--panel)}
.code-head{display:flex;align-items:center;justify-content:space-between;padding:5px 10px;border-bottom:1px solid var(--border);font:10.5px var(--mono);color:var(--dim)}
.codewrap pre{margin:0;padding:10px;overflow-x:auto}
.codewrap code{background:none;border:none;padding:0;font:12px/1.55 var(--mono);display:block;white-space:pre}
.copy-btn{background:var(--surface);border:1px solid var(--border2);color:var(--muted);border-radius:5px;font:11px var(--sans);padding:2px 8px;cursor:pointer}
.copy-btn:hover{color:var(--text)}

.composer-wrap{position:relative;padding:10px 12px calc(12px + env(safe-area-inset-bottom,0px));border-top:1px solid var(--border);background:var(--surface);flex-shrink:0}
.composer{background:var(--panel);border:1px solid var(--border2);border-radius:11px;overflow:hidden}
.composer:focus-within{border-color:var(--accent)}
.composer textarea{display:block;width:100%;border:none;outline:none;background:transparent;color:var(--text);font:13.5px var(--sans);line-height:1.55;padding:10px 12px;resize:none;min-height:48px;max-height:160px}
.composer textarea::placeholder{color:var(--dim)}
.compose-bar{display:flex;align-items:center;justify-content:space-between;padding:5px 8px 7px;border-top:1px solid var(--border);gap:6px;flex-wrap:wrap}
.compose-hint{font-size:10.5px;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.compose-actions{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.btn-send{background:var(--accent);border:none;color:var(--accent-ink);border-radius:7px;padding:6px 12px;font:700 12px var(--sans);cursor:pointer}
.btn-send:hover{background:var(--accent2)}
.btn-send:disabled{opacity:.45;cursor:not-allowed}

.cmd-palette{
  display:none;position:absolute;left:12px;right:12px;bottom:100%;margin-bottom:6px;
  background:var(--surface);border:1px solid var(--border2);border-radius:10px;
  box-shadow:0 10px 30px rgba(26,35,48,.12);overflow:hidden;z-index:40;max-height:240px;
}
[data-theme="dark"] .cmd-palette{box-shadow:0 10px 30px rgba(0,0,0,.4)}
.cmd-palette.open{display:block}
.cmd-palette-head{
  padding:7px 12px;font:600 10px var(--sans);letter-spacing:.1em;text-transform:uppercase;
  color:var(--muted);border-bottom:1px solid var(--border);background:var(--panel);
}
.cmd-list{overflow-y:auto;max-height:200px}
.cmd-item{
  display:flex;align-items:baseline;gap:10px;width:100%;text-align:left;border:none;
  background:transparent;color:var(--text);padding:9px 12px;cursor:pointer;font:13px var(--sans);
}
.cmd-item:hover,.cmd-item.active{background:var(--panel)}
.cmd-key{font:700 12px var(--mono);color:var(--accent);min-width:1.2em;flex-shrink:0}
.cmd-label{font-weight:600;flex-shrink:0}
.cmd-desc{font-size:12px;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.cmd-empty{padding:12px;font-size:12px;color:var(--dim)}

.cot{margin-bottom:10px}
.cot>summary{font-size:11.5px;font-weight:600;color:var(--muted);cursor:pointer;list-style:none;display:flex;align-items:center;gap:6px;user-select:none}
.cot>summary::before{content:'▸';font-size:10px;transition:transform .15s}
.cot[open]>summary::before{transform:rotate(90deg)}
.cot>summary:hover{color:var(--text)}
.cot-body{margin-top:7px;padding:8px 12px;border-left:2px solid var(--border2);font-size:12.5px;color:var(--muted);background:var(--panel);border-radius:0 7px 7px 0}
.flow{display:flex;flex-direction:column;gap:3px;margin-top:7px;font-family:var(--mono);font-size:11px}
.flow-row{display:flex;gap:7px;align-items:baseline;min-width:0}
.flow-ico{flex-shrink:0;width:14px;text-align:center;opacity:.75}
.flow-name{flex-shrink:0}
.f-tool_call .flow-name{color:var(--blue)}
.f-tool_result .flow-name{color:var(--green)}
.flow-detail{color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.flow-llm{white-space:normal;font-family:var(--sans);font-style:italic}

@media(max-width:1100px){
  .workspace{grid-template-columns:var(--side) minmax(0,1fr)}
  .conv-panel{display:none}
  .workspace.show-conv{grid-template-columns:var(--side) var(--rail)}
  .workspace.show-conv .lab{display:none}
  .workspace.show-conv .conv-panel{display:flex}
  .mobile-tabs{display:flex}
}
@media(max-width:800px){
  .workspace,.workspace.show-conv{grid-template-columns:1fr}
  .sidebar{position:fixed;inset:52px auto 0 0;width:270px;z-index:30;transform:translateX(-100%);transition:transform .18s ease;box-shadow:0 0 40px rgba(0,0,0,.35)}
  .sidebar.open{transform:none}
  .burger{display:block}
  .workspace.ws-no-side{grid-template-columns:1fr}
}
</style>
</head>
<body>

<div class="topbar">
  <button class="burger" id="burger" type="button" aria-label="Sessions">☰</button>
  <div class="logo">
    <span class="logo-mark">R</span>
    <div>
      <div class="logo-word">ReuseCode</div>
      <span class="logo-tag">Reuse Lab</span>
    </div>
  </div>
  <div class="topbar-mid">
    <div class="sprite-badge">
      <span class="sprite-dot idle" id="spriteDot"></span>
      <span id="spriteLabel">Sprite · idle</span>
    </div>
    <div class="model-badge" id="modelBadge" title="Agent model">model</div>
    <div class="mobile-tabs" id="mobileTabs">
      <button class="mobile-tab active" type="button" data-view="lab">Lab</button>
      <button class="mobile-tab" type="button" data-view="conv">Talk</button>
    </div>
  </div>
  <div class="topbar-actions">
    <button class="btn-ghost" id="themeBtn" type="button" title="Toggle theme">☾</button>
    <button class="btn-ghost" id="newBtn" type="button">New session</button>
  </div>
</div>

<div class="workspace" id="workspace">

  <div class="sidebar" id="sidebar">
    <div class="side-head">
      <div class="side-title">Sessions<span class="side-actions"><button class="panel-collapse" id="sideCollapse" type="button" title="Hide sidebar">«</button><button class="side-new" id="sideNew" type="button">+ New</button></span></div>
      <input class="side-search" id="sideSearch" type="text" placeholder="Search sessions…"/>
    </div>
    <div class="session-list" id="sessionList"></div>
  </div>

  <div class="lab" id="lab" data-mode="research">
    <div class="lab-head">
      <div class="lab-head-row">
        <span class="lab-label">Research pipeline</span>
        <button class="panel-collapse" id="railCollapse" type="button" title="Hide conversation">»</button>
      </div>
      <div class="stepper" id="stepper">
        <div class="step" data-step="connector"><span class="step-dot"></span>Connector</div>
        <div class="step" data-step="discovery"><span class="step-dot"></span>Discovery</div>
        <div class="step" data-step="inspect"><span class="step-dot"></span>Inspect</div>
        <div class="step" data-step="evaluate"><span class="step-dot"></span>Evaluate</div>
        <div class="step" data-step="verdict"><span class="step-dot"></span>Verdict</div>
        <div class="step" data-step="implement"><span class="step-dot"></span>Implement</div>
      </div>
      <div class="lab-stage-detail" id="stageDetail">Waiting for an idea to research.</div>
    </div>
    <div class="lab-body">
      <div class="intake" id="intake">
        <div class="intake-brand">Reuse<span>Code</span></div>
        <h1>Discover before you generate</h1>
        <p class="intake-lead">One agent researches similar GitHub projects, weighs evidence, then uses, forks, or builds only what is missing — no mode switching.</p>
        <div class="intake-box">
          <textarea id="ideaInput" rows="4" placeholder="Describe the software you want to build…"></textarea>
          <div class="intake-actions">
            <button class="btn-research" id="researchBtn" type="button">Research</button>
            <button class="btn-link" id="toTalkBtn" type="button">Continue in conversation</button>
          </div>
        </div>
        <div class="examples">
          <div class="examples-label">Try an idea</div>
          <button type="button" class="ex">Python + SQLite school management — registration, RBAC, academic reports.</button>
          <button type="button" class="ex">Compare open-source issue trackers for a small team — tests, licenses, plugins.</button>
          <button type="button" class="ex">FastAPI + PostgreSQL REST template with auth, migrations and OpenAPI.</button>
          <button type="button" class="ex">CLI tools for syncing dotfiles — git-based, cross-platform, profiles.</button>
        </div>
      </div>
      <div class="findings" id="findings"></div>
    </div>
  </div>

  <div class="conv-panel" id="convPanel">
    <div class="conv-head">
      <span class="conv-title">Conversation</span>
      <button class="panel-collapse" id="pipeCollapse" type="button" title="Hide conversation" hidden>»</button>
    </div>
    <div class="messages" id="messages">
      <div class="conv-empty" id="welcome">One agent: it researches GitHub before coding. Ask it to implement when you are ready.</div>
    </div>
    <div class="composer-wrap">
      <div class="cmd-palette" id="cmdPalette" role="listbox" aria-label="Composer shortcuts">
        <div class="cmd-palette-head" id="cmdPaletteHead">Commands</div>
        <div class="cmd-list" id="cmdList"></div>
      </div>
      <div class="composer">
        <textarea id="msgInput" rows="2" placeholder="Describe an idea — the agent researches first…  / @ #"></textarea>
        <div class="compose-bar">
          <span class="compose-hint" id="composeHint">Agent researches before coding · / @ # · Enter to send</span>
          <div class="compose-actions">
            <button class="btn-send" id="sendBtn" type="button">Send</button>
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
const ideaInput=$('ideaInput'), researchBtn=$('researchBtn');
const sendBtn=$('sendBtn'), sidebar=$('sidebar'), sessionListEl=$('sessionList');
const findingsEl=$('findings'), intakeEl=$('intake'), stageDetail=$('stageDetail');
const spriteDot=$('spriteDot'), spriteLabel=$('spriteLabel');
const modelBadge=$('modelBadge'), sideSearch=$('sideSearch'), composeHint=$('composeHint');
const themeBtn=$('themeBtn'), sideCollapse=$('sideCollapse'), railCollapse=$('railCollapse');
const workspaceEl=$('workspace');

const STEP_ORDER=['connector','discovery','inspect','evaluate','verdict','implement'];
const STAGE_TO_STEP={
  connector:'connector',discovery:'discovery',metadata:'discovery',vectors:'discovery',
  inspect:'inspect',evaluate:'evaluate',verdict:'verdict',implement:'implement',
  sprite:'connector',tool:'discovery',done:'verdict',error:'verdict'
};

// ── theme (light-lab default) ────────────────────────────────────────────────
let theme=localStorage.getItem('rc-theme')||'';
if(!theme)theme='light';
function applyTheme(t){
  theme=t;document.documentElement.dataset.theme=t==='dark'?'dark':'light';
  try{localStorage.setItem('rc-theme',t)}catch{}
  themeBtn.textContent=t==='dark'?'☀':'☾';
  themeBtn.title=t==='dark'?'Switch to light theme':'Switch to dark theme';
}
applyTheme(theme==='dark'?'dark':'light');
themeBtn.onclick=()=>applyTheme(theme==='dark'?'light':'dark');

// ── collapsible panels ────────────────────────────────────────────────────────
const panels=(()=>{try{return JSON.parse(localStorage.getItem('rc-panels')||'{}')||{}}catch{return{}}})();
function applyPanels(){
  workspaceEl.classList.toggle('ws-no-side',!!panels.side);
  workspaceEl.classList.toggle('ws-no-rail',!!panels.rail);
  sideCollapse.textContent=panels.side?'»':'«';
  railCollapse.textContent=panels.rail?'«':'»';
}
sideCollapse.onclick=()=>{panels.side=!panels.side;try{localStorage.setItem('rc-panels',JSON.stringify(panels))}catch{}applyPanels()};
railCollapse.onclick=()=>{panels.rail=!panels.rail;try{localStorage.setItem('rc-panels',JSON.stringify(panels))}catch{}applyPanels()};
applyPanels();

// mobile lab/talk tabs
document.querySelectorAll('#mobileTabs .mobile-tab').forEach(btn=>{
  btn.onclick=()=>{
    document.querySelectorAll('#mobileTabs .mobile-tab').forEach(b=>b.classList.remove('active'));
    btn.classList.add('active');
    workspaceEl.classList.toggle('show-conv',btn.dataset.view==='conv');
  };
});

// ── state ────────────────────────────────────────────────────────────────────
const LS_TRANSCRIPTS='rc-transcripts-v1';
let transcripts={};
try{transcripts=JSON.parse(localStorage.getItem(LS_TRANSCRIPTS)||'{}')||{}}catch{transcripts={}}
let sessionId=localStorage.getItem('rc-session')||'';
let history_='';
let lastFindings=null;
try{history_=localStorage.getItem('rc-hist-'+sessionId)||''}catch{}
if(!sessionId){sessionId=newSessionId();localStorage.setItem('rc-session',sessionId)}

function newSessionId(){return (crypto.randomUUID?crypto.randomUUID():'s'+Date.now().toString(36)+Math.random().toString(36).slice(2,8))}
function saveTranscripts(){try{localStorage.setItem(LS_TRANSCRIPTS,JSON.stringify(transcripts))}catch{}}
function saveHistory(){try{if(sessionId)localStorage.setItem('rc-hist-'+sessionId,history_||'')}catch{}}

// ── sessions ─────────────────────────────────────────────────────────────────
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
function showIntake(){
  intakeEl.style.display='';
  findingsEl.classList.remove('visible');
  findingsEl.innerHTML='';
  lastFindings=null;
}
function startNewSession(){
  sessionId=newSessionId();localStorage.setItem('rc-session',sessionId);
  history_='';saveTranscripts();
  messagesEl.innerHTML='';messagesEl.appendChild(welcomeEl);welcomeEl.hidden=false;
  showIntake();clearTrace();setSpriteIdle();renderSessions();ideaInput.focus();
}
function lastReport(msgs){
  if(!msgs)return null;
  for(let i=msgs.length-1;i>=0;i--){if(msgs[i].report)return msgs[i].report}
  return null;
}
function renderTranscript(msgs){
  messagesEl.innerHTML='';
  if(!msgs||!msgs.length){messagesEl.appendChild(welcomeEl);welcomeEl.hidden=false;showIntake();return}
  welcomeEl.hidden=true;
  for(const m of msgs){
    if(m.role==='user')appendUserMsg(m.content);
    else{
      const row=agentRow();
      const c=row.querySelector('.agent-content');
      if(m.report){
        c.classList.remove('pending');
        c.textContent='Research report ready in the Lab.';
      }else{c.classList.add('md');c.innerHTML=md(m.content)}
      const cb=cotBlock(m.thinking,m.flow);
      if(cb)c.prepend(cb);
      if(m.tools&&m.tools.length)row.querySelector('.agent-body').appendChild(toolChips(m.tools));
      if(m.model)row.querySelector('.agent-name').insertAdjacentHTML('beforeend',` <span class="model-tag">· ${esc(shortModel(m.model))}</span>`);
    }
  }
  const rep=lastReport(msgs);
  if(rep)renderFindings(rep);else showIntake();
  messagesEl.scrollTop=messagesEl.scrollHeight;
}
$('sideNew').onclick=startNewSession;
$('newBtn').onclick=startNewSession;
$('burger').onclick=()=>sidebar.classList.toggle('open');
sideSearch.addEventListener('input',renderSessions);
document.addEventListener('click',e=>{if(window.innerWidth<=800&&sidebar.classList.contains('open')&&!sidebar.contains(e.target)&&!$('burger').contains(e.target))sidebar.classList.remove('open')});
refreshServerSessions();
renderSessions();
(function(){const s=transcripts[sessionId];if(s&&s.messages&&s.messages.length)renderTranscript(s.messages)})();

// ── sprite + model ────────────────────────────────────────────────────────────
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

// ── stepper ───────────────────────────────────────────────────────────────────
let currentStageEl=null, currentStageName='', highestStep=-1;
function resetStepper(){
  highestStep=-1;
  document.querySelectorAll('#stepper .step').forEach(s=>{s.className='step'});
  stageDetail.textContent='Waiting for an idea to research.';
}
function markStep(stage,message){
  const key=STAGE_TO_STEP[stage]||null;
  if(key){
    const idx=STEP_ORDER.indexOf(key);
    document.querySelectorAll('#stepper .step').forEach(el=>{
      const i=STEP_ORDER.indexOf(el.dataset.step);
      el.classList.remove('running','error');
      if(stage==='error'&&i===Math.max(idx,highestStep)){el.classList.add('error');return}
      if(i<idx){el.classList.add('done');highestStep=Math.max(highestStep,i)}
      else if(i===idx){
        if(stage==='done'||stage==='verdict'){el.classList.add('done');highestStep=Math.max(highestStep,i)}
        else el.classList.add('running');
      }
    });
  }
  if(message)stageDetail.textContent=message;
}
function pushStage(stage,message){
  if(stage==='heartbeat')return;
  markStep(stage,message||STAGE_TO_STEP[stage]||stage);
  currentStageName=stage;
}
function finishStage(){ /* stepper handles completion via markStep */ }
function clearTrace(){resetStepper();currentStageEl=null;currentStageName=''}
function pushVerdictBanner(r){
  if(!r||!r.plan)return;
  markStep('verdict',(r.plan.recommended_verdict||'Verdict')+(r.plan.recommended_repository?' · '+r.plan.recommended_repository:''));
}

// ── utilities ────────────────────────────────────────────────────────────────
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function escAttr(s){return esc(s).replace(/'/g,'&#39;')}
function mdInline(t){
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
    if(/^\s*\|.*\|\s*$/.test(line)){
      const next=lines[i+1]||'';
      if(!inTable&&isTableSep(next)){
        flushPara();closeList();
        const heads=splitRow(line);
        out+='<table><thead><tr>'+heads.map(h=>'<th>'+mdInline(h)+'</th>').join('')+'</tr></thead><tbody>';
        inTable=true;i++;continue;
      }
      if(inTable){out+='<tr>'+splitRow(line).map(c=>'<td>'+mdInline(c)+'</td>').join('')+'</tr>';continue}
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

// ── findings board ────────────────────────────────────────────────────────────
function renderFindings(r){
  r=r||{};
  lastFindings=r;
  intakeEl.style.display='none';
  findingsEl.classList.add('visible');
  findingsEl.innerHTML='';
  const p=r.plan||{};
  const verdict=p.recommended_verdict||'InsufficientEvidence';
  const vc='v-'+verdict.toLowerCase().replace(/[^a-z]/g,'');
  const hero=document.createElement('div');
  hero.className='verdict-hero '+vc;
  const title=(r.spec&&r.spec.title)||'Reuse report';
  let actions='';
  if(p.recommended_repository){
    const full=p.recommended_repository;
    const sha=p.recommended_commit?(' @ '+String(p.recommended_commit).slice(0,10)):'';
    actions=`<div class="vh-actions">
      <span class="vh-repo">${esc(full+sha)}</span>
      <a class="gh-btn" href="https://github.com/${escAttr(full)}" target="_blank" rel="noopener">GitHub ↗</a>
      <button class="clone-btn" type="button" data-repo="${escAttr(full)}">copy clone</button>
    </div>`;
  }
  hero.innerHTML=`<div class="vh-label">${esc(verdict)}</div>
    <div class="vh-title">${esc(title)}</div>
    ${p.summary?`<div class="vh-summary">${esc(p.summary)}</div>`:''}
    ${actions}`;
  findingsEl.append(hero);
  const cloneBtn=hero.querySelector('.clone-btn');
  if(cloneBtn)cloneBtn.onclick=()=>{
    const full=cloneBtn.getAttribute('data-repo');
    navigator.clipboard&&navigator.clipboard.writeText('git clone https://github.com/'+full);
    cloneBtn.textContent='copied';setTimeout(()=>cloneBtn.textContent='copy clone',1500);
  };

  const feats=(r.spec&&r.spec.features)||[];
  if(feats.length){
    const row=document.createElement('div');row.className='req-row';
    feats.forEach(f=>{
      const chip=document.createElement('span');chip.className='req-chip';
      chip.innerHTML=`${esc(f.name)}<span class="pri">${esc(f.priority||'')}</span>`;
      row.append(chip);
    });
    findingsEl.append(row);
  }

  const evals=(r.evaluations||[]).slice().sort((a,b)=>(b.score||0)-(a.score||0));
  if(evals.length){
    const sec=document.createElement('div');sec.className='findings-section';
    sec.innerHTML='<h2>Candidates</h2>';
    const table=document.createElement('table');table.className='cand-table';
    table.innerHTML='<thead><tr><th>Repository</th><th>Score</th><th>Meta</th><th>Features</th></tr></thead>';
    const tb=document.createElement('tbody');
    evals.forEach(ev=>{
      const tr=document.createElement('tr');
      const pills=(ev.feature_breakdown||[]).map(f=>{
        const st=String(f.status||'').toLowerCase();
        const cls=st==='covered'?'covered':st==='partial'?'partial':'missing';
        const tip=escAttr((f.evidence_type||'')+(f.evidence_location?' @ '+f.evidence_location:''));
        return `<span class="feat-pill ${cls}" title="${tip}">${esc(f.feature_name)} · ${esc(f.status)}</span>`;
      }).join('');
      tr.innerHTML=`<td><a class="cand-name" href="https://github.com/${escAttr(ev.full_name||'')}" target="_blank" rel="noopener">${esc(ev.full_name||'unknown')}</a></td>
        <td class="cand-score">${esc(ev.score==null?'':ev.score)}</td>
        <td>${esc([ev.verdict,ev.license_spdx||'',ev.commit_sha?String(ev.commit_sha).slice(0,10):''].filter(Boolean).join(' · '))}</td>
        <td><div class="feat-pills">${pills}</div></td>`;
      tb.append(tr);
    });
    table.append(tb);sec.append(table);findingsEl.append(sec);
  }

  const planItems=[
    ['Next steps',p.next_steps],
    ['Risks',p.risks],
    ['Missing functionality',p.missing_functionality||p.missing_features],
  ].filter(([,items])=>items&&items.length);
  if(planItems.length){
    const sec=document.createElement('div');sec.className='findings-section';
    sec.innerHTML='<h2>Plan</h2>';
    const grid=document.createElement('div');grid.className='plan-grid';
    planItems.forEach(([label,items])=>{
      const block=document.createElement('div');block.className='plan-block';
      block.innerHTML=`<h3>${esc(label)}</h3>`;
      const ul=document.createElement('ul');
      items.forEach(i=>{const li=document.createElement('li');li.textContent=i;ul.append(li)});
      block.append(ul);grid.append(block);
    });
    sec.append(grid);findingsEl.append(sec);
  }
  pushVerdictBanner(r);
}

// compact report card still used if needed in chat
function reportCard(r){
  const wrap=document.createElement('div');
  wrap.textContent='Open the Lab findings board for the full report.';
  wrap.style.cssText='font-size:12.5px;color:var(--muted)';
  if(r)renderFindings(r);
  return wrap;
}

// ── messages ─────────────────────────────────────────────────────────────────
function appendUserMsg(text){
  welcomeEl.hidden=true;
  if(welcomeEl.parentNode)welcomeEl.remove();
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
        row.innerHTML=`<span class="flow-ico">·</span><span class="flow-detail flow-llm">${esc(f.text||'')}</span>`;
      }
      fl.append(row);
    }
    body.append(fl);
  }
  d.append(sum,body);return d;
}
function agentRow(){
  welcomeEl.hidden=true;
  if(welcomeEl.parentNode)welcomeEl.remove();
  const row=document.createElement('div');row.className='msg-agent';
  row.innerHTML=`<div class="agent-body">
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
  liveLog.innerHTML='<div class="live-log-head">Running…</div><div class="live-log-entries"></div>';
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

// ── composer shortcuts: / @ # ─────────────────────────────────────────────────
const cmdPalette=$('cmdPalette'), cmdList=$('cmdList'), cmdPaletteHead=$('cmdPaletteHead');
let cmdItems=[], cmdIndex=0, cmdTrigger=null;

const SLASH_COMMANDS=[
  {key:'/',id:'research',label:'/research',desc:'Fill the Lab findings board (deterministic pipeline)',run:(rest)=>{hideCmd();if(rest)runLabResearch(rest);else{inputEl.value='/research ';inputEl.focus()}}},
  {key:'/',id:'implement',label:'/implement',desc:'Ask the agent to clone and adapt the foundation',run:(rest)=>{hideCmd();inputEl.value=rest||'Implement the recommended foundation: clone it, adapt the gaps, and run tests.';submit()}},
  {key:'/',id:'plan',label:'/plan',desc:'Ask for a reuse plan without implementing yet',run:(rest)=>{hideCmd();inputEl.value=rest?('Plan only — do not implement yet. '+rest):'Explore and compare candidates; stop after the verdict and plan.';submit()}},
  {key:'/',id:'new',label:'/new',desc:'Start a new session',run:()=>{hideCmd();startNewSession()}},
  {key:'/',id:'clear',label:'/clear',desc:'Clear the composer',run:()=>{inputEl.value='';hideCmd();inputEl.focus()}},
];

function hideCmd(){
  cmdPalette.classList.remove('open');cmdItems=[];cmdIndex=0;cmdTrigger=null;
}
function tokenAtCursor(el){
  const v=el.value, pos=el.selectionStart||0;
  const left=v.slice(0,pos);
  const m=left.match(/(^|[\s])([/#@][^\s]*)$/);
  if(!m)return null;
  const token=m[2];
  const start=left.length-token.length;
  return {token,start,end:pos,kind:token[0]};
}
function repoItems(query){
  const evals=((lastFindings&&lastFindings.evaluations)||[]).slice().sort((a,b)=>(b.score||0)-(a.score||0));
  const q=query.toLowerCase();
  const rows=evals.filter(ev=>{
    const name=String(ev.full_name||'');
    return !q||name.toLowerCase().includes(q);
  }).slice(0,8).map(ev=>({
    key:'@',id:ev.full_name,label:'@'+ev.full_name,desc:[ev.verdict,ev.score!=null?'score '+ev.score:''].filter(Boolean).join(' · '),
    insert:'@'+ev.full_name
  }));
  if(!rows.length){
    return [{key:'@',id:'_empty',label:'@repository',desc:lastFindings?'No matching candidates':'Research first to mention repos',disabled:true}];
  }
  return rows;
}
function featureItems(query){
  const feats=((lastFindings&&lastFindings.spec&&lastFindings.spec.features)||[]);
  const q=query.toLowerCase();
  const rows=feats.filter(f=>!q||String(f.name||'').toLowerCase().includes(q)).slice(0,8).map(f=>({
    key:'#',id:f.name,label:'#'+String(f.name).replace(/\s+/g,'-'),desc:(f.priority||'')+' · '+f.name,
    insert:'#'+String(f.name).replace(/\s+/g,'-')
  }));
  if(!rows.length){
    return [{key:'#',id:'_empty',label:'#feature',desc:lastFindings?'No matching requirements':'Research first to mention features',disabled:true}];
  }
  return rows;
}
function slashItems(query){
  const q=query.toLowerCase();
  return SLASH_COMMANDS.filter(c=>!q||c.id.startsWith(q)||c.label.slice(1).startsWith(q));
}
function renderCmdList(){
  cmdList.innerHTML='';
  if(!cmdItems.length){cmdList.innerHTML='<div class="cmd-empty">No matches</div>';return}
  cmdItems.forEach((item,i)=>{
    const btn=document.createElement('button');
    btn.type='button';btn.className='cmd-item'+(i===cmdIndex?' active':'');
    btn.setAttribute('role','option');
    btn.innerHTML=`<span class="cmd-key">${esc(item.key)}</span><span class="cmd-label">${esc(item.label)}</span><span class="cmd-desc">${esc(item.desc||'')}</span>`;
    if(item.disabled){btn.disabled=true;btn.style.opacity='.55'}
    else btn.onmousedown=e=>{e.preventDefault();chooseCmd(i)};
    cmdList.append(btn);
  });
}
function openCmd(kind,items,title){
  cmdTrigger=kind;cmdItems=items;cmdIndex=0;
  cmdPaletteHead.textContent=title;
  cmdPalette.classList.add('open');
  renderCmdList();
}
function replaceToken(insert){
  const info=tokenAtCursor(inputEl);if(!info)return;
  const v=inputEl.value;
  const before=v.slice(0,info.start), after=v.slice(info.end);
  const needsSpace=after&&!/^\s/.test(after);
  inputEl.value=before+insert+(needsSpace?' ':'')+after;
  const caret=before.length+insert.length+(needsSpace?1:0);
  inputEl.setSelectionRange(caret,caret);
}
function chooseCmd(i){
  const item=cmdItems[i];if(!item||item.disabled)return;
  if(item.run){
    const info=tokenAtCursor(inputEl);
    const rest=info?inputEl.value.slice(info.end).trim():'';
    // Strip the slash token from the field before the command runs.
    if(info)inputEl.value=inputEl.value.slice(0,info.start)+inputEl.value.slice(info.end).replace(/^\s+/,'');
    item.run(rest);
    return;
  }
  if(item.insert){replaceToken(item.insert);hideCmd();inputEl.focus()}
}
function refreshCmdPalette(){
  const info=tokenAtCursor(inputEl);
  if(!info){hideCmd();return}
  const q=info.token.slice(1);
  if(info.kind==='/')openCmd('/',slashItems(q),'Commands');
  else if(info.kind==='@')openCmd('@',repoItems(q),'Repositories from findings');
  else if(info.kind==='#')openCmd('#',featureItems(q),'Requirements from findings');
  else hideCmd();
}
inputEl.addEventListener('input',refreshCmdPalette);
inputEl.addEventListener('click',refreshCmdPalette);
inputEl.addEventListener('keydown',e=>{
  if(cmdPalette.classList.contains('open')){
    if(e.key==='ArrowDown'){e.preventDefault();cmdIndex=Math.min(cmdItems.length-1,cmdIndex+1);renderCmdList();return}
    if(e.key==='ArrowUp'){e.preventDefault();cmdIndex=Math.max(0,cmdIndex-1);renderCmdList();return}
    if(e.key==='Enter'||e.key==='Tab'){
      const item=cmdItems[cmdIndex];
      if(item&&!item.disabled){e.preventDefault();chooseCmd(cmdIndex);return}
    }
    if(e.key==='Escape'){e.preventDefault();hideCmd();return}
  }
  if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();submit()}
});
document.addEventListener('click',e=>{
  if(!cmdPalette.contains(e.target)&&e.target!==inputEl)hideCmd();
});

messagesEl.addEventListener('click',e=>{
  if(e.target.classList.contains('copy-btn')){
    const code=e.target.closest('.codewrap')&&e.target.closest('.codewrap').querySelector('code');
    if(code&&navigator.clipboard){navigator.clipboard.writeText(code.textContent)}
    e.target.textContent='Copied';setTimeout(()=>e.target.textContent='Copy',1500);
  }
});

// ── intake actions ────────────────────────────────────────────────────────────
document.querySelectorAll('.examples .ex').forEach(btn=>{
  btn.onclick=()=>{ideaInput.value=btn.textContent.trim();ideaInput.focus()};
});
$('toTalkBtn').onclick=()=>{
  if(ideaInput.value.trim()){inputEl.value=ideaInput.value.trim()}
  inputEl.focus();
  if(window.innerWidth<=1100){
    document.querySelectorAll('#mobileTabs .mobile-tab').forEach(b=>b.classList.toggle('active',b.dataset.view==='conv'));
    workspaceEl.classList.add('show-conv');
  }
};
researchBtn.onclick=()=>{
  const text=ideaInput.value.trim();
  if(!text){ideaInput.focus();return}
  runLabResearch(text);
};

// ── submit: always the reuse-first agent ──────────────────────────────────────
function setBusy(v){
  sendBtn.disabled=v;researchBtn.disabled=v;
  if(v)setSpriteRunning();else setSpriteIdle();
}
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

async function runLabResearch(text, {implement=false}={}){
  if(!text||sendBtn.disabled)return;
  inputEl.value='';
  setBusy(true);
  appendUserMsg(text);recordUser(text);
  clearTrace();
  const {row,content,liveLog,llEntries}=appendAgentMsg();
  pushStage(implement?'implement':'discovery',implement?'Lab pipeline with implementation…':'Filling the Lab findings board…');
  addLiveLogEntry(llEntries,implement?'implement':'discovery','Deterministic reuse pipeline');
  try{
    const resp=await fetch('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({idea:text,implement:!!implement})});
    const data=await resp.json().catch(()=>({}));
    if(!resp.ok)throw new Error(data.error||'HTTP '+resp.status);
    liveLog.remove();
    content.classList.remove('pending');
    if(data.report){
      renderFindings(data.report);
      content.textContent='Lab findings ready. Ask the agent to refine the plan or implement the foundation.';
      pushVerdictBanner(data.report);
    }else{
      content.textContent='Pipeline finished with no report payload.';
    }
    markStep('verdict','Research complete');
    recordAssistant(content.textContent,{report:data.report||{}});
  }catch(err){
    liveLog.remove();
    content.classList.remove('pending');content.classList.add('error');
    content.textContent='Lab research failed: '+err.message;
    pushStage('error',err.message);
    recordAssistant(content.textContent,{});
  }finally{setBusy(false);inputEl.focus();refreshServerSessions()}
}

async function submit(){
  hideCmd();
  let text=inputEl.value.trim();if(!text||sendBtn.disabled)return;
  const slash=text.match(/^\/(research|implement|plan|new|clear)(?:\s+(.*))?$/i);
  if(slash){
    const cmd=slash[1].toLowerCase(), rest=(slash[2]||'').trim();
    if(cmd==='new'){inputEl.value='';startNewSession();return}
    if(cmd==='clear'){inputEl.value='';return}
    if(cmd==='research'){
      if(!rest){inputEl.value='/research ';return}
      await runLabResearch(rest);return;
    }
    if(cmd==='implement'){
      text=rest||'Implement the recommended foundation: clone it, adapt the gaps, and run tests.';
    }else if(cmd==='plan'){
      text=rest?('Plan only — do not implement yet. '+rest):'Explore and compare candidates; stop after the verdict and plan.';
    }
  }
  inputEl.value='';setBusy(true);
  appendUserMsg(text);recordUser(text);
  clearTrace();
  const {row,content,liveLog,llEntries}=appendAgentMsg();
  const tools=[];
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
}

sendBtn.addEventListener('click',submit);
ideaInput.addEventListener('keydown',e=>{if(e.key==='Enter'&&(e.metaKey||e.ctrlKey)){e.preventDefault();researchBtn.click()}});
fetch('/api/warmup').catch(()=>{});
</script>
</body>
</html>
"""
