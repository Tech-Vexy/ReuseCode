"""HTML/JS for the built-in ReuseCode chat UI served by ``reusecode web``.

Adopted from the upstream pipeline UI (research stages + chat).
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
*{box-sizing:border-box;margin:0;padding:0}
html,body{height:100%}
body{background:var(--bg);color:var(--text);font:14px/1.6 var(--sans);display:flex;flex-direction:column;height:100vh;height:100dvh;overflow:hidden}

/* ── top bar ── */
.topbar{height:48px;min-height:48px;border-bottom:1px solid var(--border);display:flex;align-items:center;gap:0;padding:0 16px;background:var(--surface)}
.logo{display:flex;align-items:center;gap:9px;font-weight:700;font-size:15px;letter-spacing:-.02em;padding-right:20px;border-right:1px solid var(--border)}
.logo-icon{width:26px;height:26px;border-radius:7px;background:var(--accent);color:#0d1a08;display:grid;place-items:center;font-size:12px;font-weight:900;flex-shrink:0}
.topbar-mid{flex:1;display:flex;align-items:center;gap:10px;padding:0 20px}
.sprite-badge{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--muted);border:1px solid var(--border2);border-radius:6px;padding:3px 9px}
.sprite-dot{width:6px;height:6px;border-radius:50%;background:var(--green);box-shadow:0 0 8px var(--green)}
.sprite-dot.idle{background:var(--dim);box-shadow:none}
.topbar-actions{display:flex;gap:8px}
.btn-ghost{background:none;border:1px solid var(--border2);color:var(--muted);border-radius:7px;padding:5px 12px;font:inherit;font-size:12px;cursor:pointer}
.btn-ghost:hover{border-color:#4a5368;color:var(--text)}

/* ── workspace split ── */
.workspace{flex:1;display:grid;grid-template-columns:300px 1fr;overflow:hidden;min-height:0;min-width:0}

/* ── pipeline panel (left) ── */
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
.stage-detail{font-size:11px;color:var(--muted);margin-top:1px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:230px}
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
.agent-content{font-size:14px;line-height:1.65;color:var(--text)}
.agent-content.error{color:var(--red)}
.agent-content.pending{color:var(--muted);font-style:italic}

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
.rc-foundation{font:12px var(--mono);color:var(--blue);background:var(--blue-bg);border:1px solid var(--blue-border);border-radius:6px;padding:5px 9px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.rc-summary{font-size:13px;color:#c8cedc;line-height:1.6}
.rc-section-label{font:600 10px var(--sans);text-transform:uppercase;letter-spacing:.1em;color:var(--muted);margin-bottom:5px}
.rc-list{list-style:none;display:flex;flex-direction:column;gap:3px}
.rc-list li::before{content:'→ ';color:var(--dim)}
.rc-list li{font-size:12px;color:#b0b8cc}
.cands-wrap{display:flex;flex-direction:column;gap:7px}
.cand-card{border:1px solid var(--border);border-radius:8px;padding:9px 11px;background:var(--panel)}
.cand-top{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:4px}
.cand-name{font:600 12px var(--mono);color:var(--text)}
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
.md h2,.md h3,.md h4{margin:12px 0 5px;font-weight:600;letter-spacing:-.01em}
.md p{margin-bottom:9px}
.md ul{margin:0 0 9px;padding-left:18px}
.md li{margin:2px 0}
.md code{font:12px var(--mono);background:#0d1017;border:1px solid var(--border2);border-radius:4px;padding:1px 5px}
.codewrap{position:relative;margin:8px 0}
.codewrap pre{margin:0;background:#08090e;border:1px solid var(--border);border-radius:9px;padding:12px;overflow-x:auto}
.codewrap code{background:none;border:none;padding:0;font:12px/1.55 var(--mono)}
.copy-btn{position:absolute;top:8px;right:8px;background:#1c2029;border:1px solid var(--border2);color:#8a94a8;border-radius:5px;font:11px var(--sans);padding:2px 8px;cursor:pointer}
.copy-btn:hover{color:var(--text)}

/* composer */
.composer-wrap{padding:16px 32px calc(20px + env(safe-area-inset-bottom, 0px));padding-left:max(32px, env(safe-area-inset-left, 0px) + 16px);padding-right:max(32px, env(safe-area-inset-right, 0px) + 16px);border-top:1px solid var(--border);background:var(--surface);flex-shrink:0}
.composer{background:var(--panel);border:1px solid var(--border2);border-radius:12px;overflow:hidden}
.composer:focus-within{border-color:#3d5236}
.composer textarea{display:block;width:100%;border:none;outline:none;background:transparent;color:var(--text);font:14px var(--sans);line-height:1.6;padding:12px 14px;resize:none;min-height:52px;max-height:200px}
.composer textarea::placeholder{color:var(--dim)}
.compose-bar{display:flex;align-items:center;justify-content:space-between;padding:6px 10px 8px;border-top:1px solid var(--border)}
.compose-hint{font-size:11px;color:var(--dim)}
.compose-actions{display:flex;gap:7px}
.btn-research{background:none;border:1px solid var(--border2);color:#8a94a8;border-radius:7px;padding:6px 13px;font:600 12px var(--sans);cursor:pointer}
.btn-research:hover{border-color:#4a5368;color:var(--text)}
.btn-research:disabled{opacity:.4;cursor:not-allowed}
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

@media(max-width:800px){
  .workspace{grid-template-columns:1fr}
  .pipeline-panel{display:none}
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
  <div class="logo">
    <span class="logo-icon">R</span>
    ReuseCode
  </div>
  <div class="topbar-mid">
    <div class="sprite-badge">
      <span class="sprite-dot idle" id="spriteDot"></span>
      <span id="spriteLabel">Sprite · idle</span>
    </div>
  </div>
  <div class="topbar-actions">
    <button class="btn-ghost" id="newBtn" type="button">New session</button>
  </div>
</div>

<div class="workspace">

  <!-- pipeline trace panel -->
  <div class="pipeline-panel">
    <div class="panel-head">
      <span class="panel-title">Pipeline trace</span>
      <button class="panel-clear" id="clearTrace" type="button">Clear</button>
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
          <span class="compose-hint">Enter to send · Shift+Enter for newline</span>
          <div class="compose-actions">
            <button class="btn-research" id="planBtn" type="button">Research plan</button>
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
const sendBtn=$('sendBtn'), planBtn=$('planBtn');
const pipelineBody=$('pipelineBody'), emptyPipeline=$('emptyPipeline');
const spriteDot=$('spriteDot'), spriteLabel=$('spriteLabel');

// ── session persistence ──────────────────────────────────────────────────────
function ss(k,fb){try{return sessionStorage.getItem(k)||fb}catch{return fb}}
function sw(k,v){try{sessionStorage.setItem(k,v)}catch{}}
let history_=ss('rc-hist','');
let transcript_;
try{transcript_=JSON.parse(ss('rc-tx','[]'));if(!Array.isArray(transcript_))transcript_=[]}catch{transcript_=[]}

// ── sprite status ────────────────────────────────────────────────────────────
function setSpriteRunning(){spriteDot.classList.remove('idle');spriteLabel.textContent='Sprite · running'}
function setSpriteIdle(){spriteDot.classList.add('idle');spriteLabel.textContent='Sprite · idle'}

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
      <div class="stage-detail" id="sd-${Date.now()}"></div>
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
    // tool calls accumulate as pills under the current agent stage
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
function mdInline(t){return esc(t).replace(/`([^`\n]+)`/g,'<code>$1</code>').replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>').replace(/\*([^*]+)\*/g,'<em>$1</em>')}
function md(src){
  const lines=String(src||'').replace(/\r\n/g,'\n').split('\n');
  let out='',inCode=false,buf=[],inList=false,lang='';
  const closeList=()=>{if(inList){out+='</ul>';inList=false}};
  for(const line of lines){
    const fence=line.match(/^\s*```(\w*)/);
    if(fence){
      if(inCode){
        out+=`<div class="codewrap"><button class="copy-btn" type="button">Copy</button><pre><code>${esc(buf.join('\n'))}</code></pre></div>`;
        buf=[];inCode=false;lang='';
      }else{closeList();inCode=true;lang=fence[1]}
      continue;
    }
    if(inCode){buf.push(line);continue}
    if(/^\s*[-*]\s+/.test(line)){if(!inList){out+='<ul>';inList=true}out+='<li>'+mdInline(line.replace(/^\s*[-*]\s+/,''))+'</li>';continue}
    closeList();
    const h=line.match(/^(#{1,4})\s+(.*)/);
    if(h){out+=`<h${h[1].length+1}>${mdInline(h[2])}</h${h[1].length+1}>`;continue}
    if(line.trim()==='')continue;
    out+='<p>'+mdInline(line)+'</p>';
  }
  if(inCode)out+=`<div class="codewrap"><pre><code>${esc(buf.join('\n'))}</code></pre></div>`;
  closeList();return out;
}

// ── report card ───────────────────────────────────────────────────────────────
function reportCard(r){
  r=r||{};
  const wrap=document.createElement('div');wrap.className='report-card';
  const verdict=(r.plan&&r.plan.recommended_verdict)||'InsufficientEvidence';
  const vc='v-'+verdict.toLowerCase().replace(/[^a-z]/g,'');
  const verdictColors={
    'v-use':'background:#0f1f10;border-color:#1e3d1e;color:#7bc96f',
    'v-fork':'background:#1f1a0e;border-color:#3d3010;color:#d4a843',
    'v-combine':'background:#0e1525;border-color:#1a2e50;color:#6b9ff0',
    'v-build':'background:#0e1525;border-color:#1a2a4a;color:#6b9ff0',
    'v-insufficientevidence':'background:#1e0f10;border-color:#3d1a1c;color:#e06c75',
  };
  const vs=verdictColors[vc]||'';
  // header
  const head=document.createElement('div');head.className='rc-head';
  const badge=document.createElement('span');badge.className='rc-verdict';badge.setAttribute('style',vs);badge.textContent=verdict;
  const title=document.createElement('span');title.className='rc-title';title.textContent=(r.spec&&r.spec.title)||'Reuse report';
  head.append(badge,title);wrap.append(head);
  // body
  const body=document.createElement('div');body.className='rc-body';
  const p=r.plan;
  if(p){
    if(p.recommended_repository){
      const repo=document.createElement('div');repo.className='rc-foundation';
      repo.textContent=p.recommended_repository+(p.recommended_commit?' @ '+String(p.recommended_commit).slice(0,10):'');
      body.append(repo);
    }
    if(p.summary){const s=document.createElement('div');s.className='rc-summary';s.textContent=p.summary;body.append(s)}
    if(p.next_steps&&p.next_steps.length){
      const sec=document.createElement('div');
      sec.innerHTML='<div class="rc-section-label">Next steps</div>';
      const ul=document.createElement('ul');ul.className='rc-list';
      p.next_steps.forEach(i=>{const li=document.createElement('li');li.textContent=i;ul.append(li)});
      sec.append(ul);body.append(sec);
    }
    if(p.risks&&p.risks.length){
      const sec=document.createElement('div');
      sec.innerHTML='<div class="rc-section-label">Risks</div>';
      const ul=document.createElement('ul');ul.className='rc-list';
      p.risks.forEach(i=>{const li=document.createElement('li');li.textContent=i;ul.append(li)});
      sec.append(ul);body.append(sec);
    }
  }
  const evals=(r.evaluations||[]).slice().sort((a,b)=>(b.score||0)-(a.score||0));
  if(evals.length){
    const sec=document.createElement('div');
    sec.innerHTML='<div class="rc-section-label">Candidates</div>';
    const cw=document.createElement('div');cw.className='cands-wrap';
    evals.forEach(ev=>{
      const c=document.createElement('div');c.className='cand-card';
      c.innerHTML=`<div class="cand-top"><span class="cand-name">${esc(ev.full_name||'unknown')}</span><span class="cand-score">${ev.score==null?'':ev.score}</span></div>
        <div class="cand-meta">${esc([ev.verdict,ev.license_spdx||'',ev.commit_sha?String(ev.commit_sha).slice(0,10):''].filter(Boolean).join(' · '))}</div>`;
      (ev.feature_breakdown||[]).forEach(f=>{
        const row=document.createElement('div');row.className='feat-row';
        const st=String(f.status||'').toLowerCase();
        const stClass=st==='covered'?'covered':st==='partial'?'partial':'missing';
        row.innerHTML=`<span class="feat-name">${esc(f.feature_name)}</span>
          <span class="feat-status ${stClass}">${esc(f.status)}</span>
          <span class="feat-ev">${esc(f.evidence_type+(f.evidence_location?' @ '+f.evidence_location:''))}</span>`;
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
function appendAgentMsg(){
  welcomeEl.hidden=true;
  const row=document.createElement('div');row.className='msg-agent';
  row.innerHTML=`<div class="agent-avatar">R</div>
    <div class="agent-body">
      <div class="agent-name">ReuseCode</div>
      <div class="agent-content pending" id="ac-${Date.now()}"></div>
    </div>`;
  messagesEl.append(row);
  const content=row.querySelector('.agent-content');
  const liveLog=document.createElement('div');liveLog.className='live-log';
  liveLog.innerHTML='<div class="live-log-head"><span style="color:var(--accent)">▶</span> Running…</div><div class="live-log-entries" id="ll-'+Date.now()+'"></div>';
  content.after(liveLog);
  row.scrollIntoView({behavior:'smooth',block:'end'});
  return {row,content,liveLog,llEntries:liveLog.querySelector('.live-log-entries')};
}
function addLiveLogEntry(el,stage,message){
  if(stage==='heartbeat')return;
  const e=document.createElement('div');e.className='log-entry';
  e.innerHTML=`<span class="log-stage">${esc(stage)}</span><span class="log-msg">${esc(message||'')}</span>`;
  el.append(e);el.scrollTop=el.scrollHeight;
}
function restoreTranscript(){
  transcript_.forEach(m=>{
    if(m.role==='user'){appendUserMsg(m.content)}
    else{
      welcomeEl.hidden=true;
      const row=document.createElement('div');row.className='msg-agent';
      row.innerHTML=`<div class="agent-avatar">R</div><div class="agent-body"><div class="agent-name">ReuseCode</div><div class="agent-content"></div></div>`;
      messagesEl.append(row);
      const c=row.querySelector('.agent-content');
      if(m.report){c.replaceChildren(reportCard(m.report))}
      else{c.classList.add('md');c.innerHTML=md(m.content)}
    }
  });
}
restoreTranscript();

// ── new session ──────────────────────────────────────────────────────────────
$('newBtn').onclick=()=>{
  transcript_=[];history_='';
  try{sessionStorage.removeItem('rc-tx');sessionStorage.removeItem('rc-hist')}catch{}
  messagesEl.innerHTML='';messagesEl.appendChild(welcomeEl);welcomeEl.hidden=false;
  clearTrace();setSpriteIdle();inputEl.value='';inputEl.focus();
};
$('clearTrace').onclick=clearTrace;

// ── suggestions ───────────────────────────────────────────────────────────────
document.querySelectorAll('.sug').forEach(b=>b.onclick=()=>{inputEl.value=b.textContent.trim();inputEl.focus()});

// ── copy buttons (delegated) ─────────────────────────────────────────────────
messagesEl.addEventListener('click',e=>{
  if(e.target.classList.contains('copy-btn')){
    const code=e.target.closest('.codewrap')&&e.target.closest('.codewrap').querySelector('code');
    if(code&&navigator.clipboard){navigator.clipboard.writeText(code.textContent)}
    e.target.textContent='Copied';setTimeout(()=>e.target.textContent='Copy',1500);
  }
});

// ── submit ────────────────────────────────────────────────────────────────────
function setBusy(v){sendBtn.disabled=v;planBtn.disabled=v;if(v)setSpriteRunning();else setSpriteIdle()}

async function submitChat(){
  const text=inputEl.value.trim();if(!text||sendBtn.disabled)return;
  inputEl.value='';setBusy(true);
  appendUserMsg(text);
  transcript_.push({role:'user',content:text});sw('rc-tx',JSON.stringify(transcript_));
  clearTrace();
  const {content,liveLog,llEntries}=appendAgentMsg();
  content.textContent='';
  let tools=[];
  try{
    const resp=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({message:text,message_history:history_})});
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
            liveLog.remove();
            const resp_text=ev.response||'';
            content.classList.remove('pending');
            content.classList.add('md');
            content.innerHTML=md(resp_text);
            history_=ev.message_history||history_;sw('rc-hist',history_);
            transcript_.push({role:'assistant',content:resp_text,tools});
            sw('rc-tx',JSON.stringify(transcript_));
          }
          if(ev.stage==='error'){
            liveLog.remove();
            content.classList.remove('pending');content.classList.add('error');
            content.textContent='Error: '+(ev.message||'unknown error');
            transcript_.push({role:'assistant',content:content.textContent});
            sw('rc-tx',JSON.stringify(transcript_));
          }
        }
      }
    }
  }catch(err){
    liveLog.remove();
    content.classList.remove('pending');content.classList.add('error');
    content.textContent='Could not reach the agent: '+err.message;
    transcript_.push({role:'assistant',content:content.textContent});
    sw('rc-tx',JSON.stringify(transcript_));
  }finally{setBusy(false);inputEl.focus()}
}

async function submitPlan(){
  const text=inputEl.value.trim();if(!text||planBtn.disabled)return;
  inputEl.value='';setBusy(true);
  appendUserMsg(text);
  transcript_.push({role:'user',content:text});sw('rc-tx',JSON.stringify(transcript_));
  clearTrace();
  pushStage('discovery','Running full research pipeline…');
  const {content,liveLog}=appendAgentMsg();
  content.textContent='';
  try{
    const resp=await fetch('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({idea:text,implement:false})});
    const data=await resp.json().catch(()=>({}));
    if(!resp.ok)throw new Error(data.error||'HTTP '+resp.status);
    liveLog.remove();
    content.classList.remove('pending');
    content.replaceChildren(reportCard(data.report||{}));
    if(data.report)pushVerdictBanner(data.report);
    finishStage(currentStageEl);currentStageEl=null;currentStageName='';
    transcript_.push({role:'assistant',content:'Research report',report:data.report||{}});
    sw('rc-tx',JSON.stringify(transcript_));
  }catch(err){
    liveLog.remove();
    content.classList.remove('pending');content.classList.add('error');
    content.textContent='Research failed: '+err.message;
    pushStage('error',err.message);
    transcript_.push({role:'assistant',content:content.textContent});
    sw('rc-tx',JSON.stringify(transcript_));
  }finally{setBusy(false);inputEl.focus()}
}

sendBtn.addEventListener('click',submitChat);
planBtn.addEventListener('click',submitPlan);
inputEl.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();submitChat()}});
</script>
</body>
</html>
"""
