"""HTML/JS for the built-in ReuseCode chat UI served by ``reusecode web``.

Kept in its own module so the page can grow without bloating ``main.py``.
Note: this is a plain (non-raw) triple-quoted string, so every backslash the
browser JS needs must be written doubled (``\\n``, ``\\s``, ``\\/``).
"""

CHAT_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<meta name="theme-color" content="#0e1013" />
<title>ReuseCode — reuse-first coding agent</title>
<style>
  :root{color-scheme:dark;--bg:#0e1013;--panel:#14161b;--line:#23262e;--muted:#8b93a3;--text:#eceef3;--accent:#b7f36b;--accent-ink:#17200d;--danger:#ff9d94;--code:#0b0d10}
  *{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.55 Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}
  .layout{min-height:100vh;display:grid;grid-template-columns:264px minmax(0,1fr)}
  aside{border-right:1px solid var(--line);padding:20px 14px;background:var(--panel);display:flex;flex-direction:column;gap:14px;position:sticky;top:0;height:100vh}
  .brand{display:flex;align-items:center;gap:11px;padding:4px 8px;font-weight:700;letter-spacing:-.03em;font-size:17px}
  .mark{width:28px;height:28px;border-radius:9px;background:var(--accent);color:var(--accent-ink);display:grid;place-items:center;font-weight:900}
  .new{background:#1e222b;border:1px solid #333947;color:var(--text);border-radius:10px;padding:10px 12px;text-align:left;font:inherit;cursor:pointer;transition:border-color .15s,background .15s}
  .new:hover{border-color:#5b6a4a;background:#222733}
  .side-label{padding:0 8px;color:var(--muted);font-size:11px;text-transform:uppercase;letter-spacing:.12em}
  .session-list{display:flex;flex-direction:column;gap:4px;overflow-y:auto;flex:1;min-height:0}
  .session{display:flex;align-items:center;gap:6px;border-radius:9px;padding:8px 9px;color:#cfd4de;font-size:13.5px;cursor:pointer;border:1px solid transparent}
  .session:hover{background:#1b1f27}.session.active{background:#20242e;border-color:#333947;color:var(--text)}
  .session .title{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .session .del{border:0;background:none;color:var(--muted);cursor:pointer;font-size:15px;padding:0 5px;opacity:0;line-height:1}
  .session:hover .del,.session.active .del{opacity:1}
  .session .del:hover{color:var(--danger)}
  .side-note{color:var(--muted);font-size:12px;padding:0 8px;line-height:1.55}
  main{min-width:0;display:flex;flex-direction:column;min-height:100vh}
  .top{height:62px;border-bottom:1px solid var(--line);display:flex;align-items:center;justify-content:space-between;padding:0 clamp(18px,4vw,54px);position:sticky;top:0;background:rgba(14,16,19,.85);backdrop-filter:blur(8px);z-index:5}
  .top-title{font-weight:600}.status{font-size:12px;color:#c8e7a1;display:flex;gap:8px;align-items:center}
  .dot{width:7px;height:7px;border-radius:50%;background:var(--accent);box-shadow:0 0 12px #b7f36680;animation:pulse 2.4s infinite}
  @keyframes pulse{0%,100%{opacity:1}50%{opacity:.45}}
  .conversation{width:min(880px,100%);margin:0 auto;flex:1;padding:30px 28px 20px;display:flex;flex-direction:column}
  .welcome{margin:auto 0;text-align:center;padding:40px 0 26px}
  .eyebrow{color:var(--accent);font-size:12px;font-weight:650;letter-spacing:.13em;text-transform:uppercase}
  .welcome h1{font-size:clamp(30px,5vw,46px);line-height:1.08;letter-spacing:-.055em;margin:14px 0 12px}
  .welcome p{color:var(--muted);max-width:560px;margin:0 auto 26px}
  .suggestions{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;max-width:700px;margin:0 auto}
  .suggestion{border:1px solid var(--line);background:#15181e;color:#dfe3ec;border-radius:12px;text-align:left;padding:13px 15px;font:13.5px/1.5 inherit;cursor:pointer;transition:border-color .15s,background .15s}
  .suggestion:hover{border-color:#596174;background:#1b1f27}
  #messages{display:flex;flex-direction:column;gap:20px;padding:8px 0 20px}
  .message{max-width:100%;display:flex;gap:12px;align-items:flex-start}
  .message.user{align-self:flex-end;max-width:min(78%,680px);background:#222734;border:1px solid #333a49;border-radius:17px 17px 4px 17px;padding:11px 15px}
  .avatar{flex:0 0 28px;height:28px;border-radius:9px;background:var(--accent);color:var(--accent-ink);display:grid;place-items:center;font-size:12px;font-weight:800}
  .bubble{min-width:0;flex:1;padding:3px 0;overflow-wrap:anywhere}
  .agent-name{font-size:12px;color:var(--muted);margin:0 0 5px}
  .md p{margin:0 0 10px}.md p:last-child{margin-bottom:0}
  .md h1,.md h2,.md h3,.md h4{margin:14px 0 8px;line-height:1.25;letter-spacing:-.02em}
  .md h1{font-size:20px}.md h2{font-size:17px}.md h3,.md h4{font-size:15px}
  .md ul,.md ol{margin:4px 0 10px;padding-left:22px}.md li{margin:3px 0}
  .md code{background:#0b0d10;border:1px solid var(--line);border-radius:5px;padding:1px 5px;font:12.5px/1.4 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:#cfe3a1}
  .md a{color:var(--accent)}
  .codeblock{position:relative;margin:8px 0 12px}
  .code-head{display:flex;justify-content:space-between;align-items:center;padding:5px 12px;background:#10131a;border:1px solid var(--line);border-bottom:0;border-radius:10px 10px 0 0;color:var(--muted);font:11px ui-monospace,monospace}
  .codeblock pre{background:var(--code);border:1px solid var(--line);border-radius:0 0 10px 10px;padding:12px 14px;overflow-x:auto;margin:0}
  .codeblock code{font:12.5px/1.55 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:#d7dce6}
  .copy{border:1px solid var(--line);background:#1b1f27;color:var(--muted);border-radius:6px;font:11px inherit;padding:3px 9px;cursor:pointer}
  .copy:hover{color:var(--text);border-color:#4a5264}
  .activity{font-size:12px;color:var(--muted);margin-top:10px;display:flex;flex-wrap:wrap;gap:6px;align-items:center}
  .chip{border:1px solid var(--line);border-radius:99px;padding:2px 9px;color:#c0c6d3;background:#171a20}
  .status-line{display:flex;align-items:center;gap:8px;color:var(--muted);font-size:12.5px}
  .status-line .spin{width:12px;height:12px;border:2px solid #3a4150;border-top-color:var(--accent);border-radius:50%;animation:rot .8s linear infinite;flex:0 0 auto}
  @keyframes rot{to{transform:rotate(360deg)}}
  .error{color:var(--danger)}
  .composer-wrap{position:sticky;bottom:0;background:linear-gradient(transparent,var(--bg) 22%);padding:18px 0 8px}
  .composer{background:#171a21;border:1px solid #2f3440;border-radius:16px;padding:10px 12px 8px;box-shadow:0 10px 35px #0003;transition:border-color .15s}
  .composer:focus-within{border-color:#5c6b47}
  .composer textarea{display:block;width:100%;resize:none;min-height:52px;max-height:220px;border:0;outline:0;background:transparent;color:var(--text);font:inherit;padding:6px;line-height:1.5}
  .composer textarea::placeholder{color:#6d7484}
  .compose-foot{display:flex;align-items:center;justify-content:space-between;padding:2px 3px 0 7px;color:var(--muted);font-size:11px}
  .send{border:0;border-radius:9px;background:var(--accent);color:var(--accent-ink);font:700 13px inherit;padding:8px 15px;cursor:pointer;transition:opacity .15s,filter .15s,transform .05s}
  .send:hover:not(:disabled){filter:brightness(1.06)}.send:active:not(:disabled){transform:translateY(1px)}
  .send:disabled{opacity:.5;cursor:wait}
  .footer-note{text-align:center;color:#6d7484;font-size:11px;padding:4px 0 8px}
  @media(max-width:780px){.layout{grid-template-columns:1fr}aside{display:none}.conversation{padding:20px 14px 14px}.top{padding:0 16px}.suggestions{grid-template-columns:1fr}.message.user{max-width:92%}}
</style>
</head>
<body>
<div class="layout">
  <aside>
    <div class="brand"><span class="mark">R</span> ReuseCode</div>
    <button class="new" id="newChat" type="button">＋&nbsp; New chat</button>
    <div class="side-label">Conversations</div>
    <div class="session-list" id="sessionList"></div>
    <div class="side-note">Research first. Build on proven code.<br><br>The agent and its model run inside your Fly Sprite through an OpenAI-compatible endpoint (NVIDIA NIM by default). GitHub access stays with the Sprite Connector.</div>
  </aside>
  <main>
    <header class="top"><div class="top-title">Coding workspace</div><div class="status"><span class="dot"></span> Sprite ready&nbsp; · &nbsp;OpenAI-compatible</div></header>
    <section class="conversation">
      <div id="welcome" class="welcome">
        <div class="eyebrow">Reuse before you build</div>
        <h1>What are we making?</h1>
        <p>Describe the project or coding task. ReuseCode researches GitHub implementations first, explains its evidence, then works in the Sprite when you ask it to build.</p>
        <div class="suggestions">
          <button class="suggestion" type="button">Find a solid Python + SQLite school management foundation, then add student enrollment and academic reports.</button>
          <button class="suggestion" type="button">Compare open-source issue trackers for a small team. Inspect their tests, licenses, and extension points.</button>
          <button class="suggestion" type="button">Build a small REST API for tracking inventory with audit logging, backed by a well-tested existing framework.</button>
        </div>
      </div>
      <div id="messages" aria-live="polite" aria-label="Conversation"></div>
      <div class="composer-wrap">
        <div id="form" class="composer" role="form">
          <textarea id="message" rows="2" placeholder="Ask ReuseCode to research a project or work on code…"></textarea>
          <div class="compose-foot"><span>Enter to send · Shift + Enter for a new line</span><button class="send" id="send" type="button">Send&nbsp; ↗</button></div>
        </div>
        <div class="footer-note">Research and code execution run in an isolated Fly.io Sprite.</div>
      </div>
    </section>
  </main>
</div>
<script>
(function(){
  "use strict";
  const messagesEl=document.getElementById('messages'),welcome=document.getElementById('welcome'),
        input=document.getElementById('message'),send=document.getElementById('send'),
        sessionList=document.getElementById('sessionList'),newChat=document.getElementById('newChat');
  const SKEY='reusecode-sessions-v1', AKEY='reusecode-active-v1';

  const esc=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
  function inline(s){
    s=esc(s);
    s=s.replace(/`([^`\\n]+)`/g,'<code>$1</code>');
    s=s.replace(/\\[([^\\]]+)\\]\\((https?:\\/\\/[^)\\s]+)\\)/g,'<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
    s=s.replace(/\\*\\*([^*]+)\\*\\*/g,'<strong>$1</strong>');
    s=s.replace(/(^|[\\s(])\\*([^*\\n]+)\\*/g,'$1<em>$2</em>');
    return s;
  }
  function mdBlocks(text){
    const lines=String(text).split('\\n');let html='',buf=[],list=null;
    const flushP=()=>{if(buf.length){html+='<p>'+inline(buf.join('\\n')).replace(/\\n/g,'<br>')+'</p>';buf=[]}};
    const flushL=()=>{if(list){html+='</'+list+'>';list=null}};
    for(const line of lines){
      const t=line.replace(/\\s+$/,'');
      if(!t.trim()){flushP();flushL();continue}
      const h=t.match(/^(#{1,4})\\s+(.*)/);
      const ul=t.match(/^\\s*[-*•]\\s+(.*)/);
      const ol=t.match(/^\\s*\\d+[.)]\\s+(.*)/);
      if(h){flushP();flushL();const l=h[1].length;html+='<h'+l+'>'+inline(h[2])+'</h'+l+'>';continue}
      if(ul||ol){flushP();const tag=ul?'ul':'ol';if(list!==tag){flushL();html+='<'+tag+'>';list=tag}html+='<li>'+inline((ul||ol)[1])+'</li>';continue}
      flushL();buf.push(t);
    }
    flushP();flushL();return html;
  }
  function md(src){
    const segs=String(src).split('```');let out='';
    for(let i=0;i<segs.length;i++){
      if(i%2){
        const m=segs[i].match(/^\\s*([a-zA-Z0-9_+#.\\-]*)\\s*\\n/);
        const lang=(m&&m[1])||'text';
        const code=(m?segs[i].slice(m[0].length):segs[i]).replace(/\\n$/,'');
        out+='<div class="codeblock"><div class="code-head"><span>'+esc(lang)+'</span><button class="copy" type="button">Copy</button></div><pre><code>'+esc(code)+'</code></pre></div>';
      }else{out+=mdBlocks(segs[i])}
    }
    return out;
  }

  // ---- sessions -------------------------------------------------------
  let sessions=[];
  try{const raw=JSON.parse(sessionStorage.getItem(SKEY)||'[]');if(Array.isArray(raw))sessions=raw}catch{}
  // migrate the previous single-transcript keys once
  if(!sessions.length){
    try{
      const tr=JSON.parse(sessionStorage.getItem('reusecode-transcript')||'[]');
      const hist=sessionStorage.getItem('reusecode-history')||'';
      if(Array.isArray(tr)&&tr.length)sessions=[{id:'legacy',title:String((tr.find(m=>m.role==='user')||{}).content||'Imported chat').slice(0,48),messages:tr,history:hist}];
    }catch{}
  }
  let activeId='';
  try{activeId=sessionStorage.getItem(AKEY)||''}catch{}
  const persist=()=>{try{sessionStorage.setItem(SKEY,JSON.stringify(sessions));sessionStorage.setItem(AKEY,activeId)}catch{}};
  const cur=()=>sessions.find(s=>s.id===activeId);
  function ensureSession(){
    let s=cur();
    if(!s){s={id:'s'+Date.now().toString(36)+Math.random().toString(36).slice(2,6),title:'',messages:[],history:''};sessions.unshift(s);activeId=s.id;persist()}
    return s;
  }

  function renderSidebar(){
    sessionList.replaceChildren();
    sessions.forEach(s=>{
      const row=document.createElement('div');
      row.className='session'+(s.id===activeId?' active':'');
      const title=document.createElement('span');title.className='title';
      title.textContent=s.title||'New conversation';
      const del=document.createElement('button');del.className='del';del.type='button';del.title='Delete chat';del.textContent='×';
      del.onclick=e=>{e.stopPropagation();sessions=sessions.filter(x=>x.id!==s.id);if(!sessions.length){activeId=''}else if(activeId===s.id){activeId=sessions[0].id}persist();renderAll()};
      row.append(title,del);
      row.onclick=()=>{activeId=s.id;persist();renderAll()};
      sessionList.appendChild(row);
    });
  }

  function scrollBottom(){const last=messagesEl.lastElementChild;if(last)last.scrollIntoView({behavior:'smooth',block:'end'})}

  function appendMessage(role,text,tools){
    const row=document.createElement('div');row.className='message '+(role==='user'?'user':'assistant');
    if(role==='assistant'){
      const av=document.createElement('div');av.className='avatar';av.textContent='R';row.appendChild(av);
      const body=document.createElement('div');body.className='bubble';
      const name=document.createElement('div');name.className='agent-name';name.textContent='ReuseCode';body.appendChild(name);
      const content=document.createElement('div');content.className='md';content.innerHTML=md(text);body.appendChild(content);
      if(tools&&tools.length){const act=document.createElement('div');act.className='activity';act.appendChild(chipLabel('Sprite tools'));tools.forEach(t=>act.appendChild(chip(t)));body.appendChild(act)}
      row.appendChild(body);
    }else{row.textContent=text}
    messagesEl.appendChild(row);scrollBottom();return row;
  }
  const chip=t=>{const c=document.createElement('span');c.className='chip';c.textContent=t;return c};
  const chipLabel=t=>{const c=document.createElement('span');c.textContent=t;c.style.color='var(--muted)';return c};

  function renderMessages(){
    messagesEl.replaceChildren();
    const s=cur();
    if(!s||!s.messages.length){welcome.hidden=false;return}
    welcome.hidden=true;
    s.messages.forEach(m=>appendMessage(m.role,m.content,m.tools||[]));
  }
  function renderAll(){renderSidebar();renderMessages();autoGrow()}

  function renderPending(){
    const row=document.createElement('div');row.className='message assistant';
    const av=document.createElement('div');av.className='avatar';av.textContent='R';row.appendChild(av);
    const body=document.createElement('div');body.className='bubble';
    const name=document.createElement('div');name.className='agent-name';name.textContent='ReuseCode';body.appendChild(name);
    const content=document.createElement('div');content.className='md';
    const status=document.createElement('div');status.className='status-line';
    const spin=document.createElement('span');spin.className='spin';
    const txt=document.createElement('span');txt.textContent='Connecting to your Sprite…';
    const timer=document.createElement('span');timer.textContent='0s';timer.style.marginLeft='auto';
    status.append(spin,txt,timer);content.appendChild(status);
    body.appendChild(content);row.appendChild(body);messagesEl.appendChild(row);scrollBottom();
    const started=Date.now();
    const tick=setInterval(()=>{timer.textContent=Math.round((Date.now()-started)/1000)+'s'},1000);
    return {content,statusTxt:txt,stop:()=>clearInterval(tick)};
  }

  async function submitMessage(){
    const text=input.value.trim();
    if(!text||send.disabled)return;
    const s=ensureSession();
    if(!s.title)s.title=text.length>48?text.slice(0,48)+'…':text;
    input.value='';autoGrow();send.disabled=true;renderSidebar();
    s.messages.push({role:'user',content:text});persist();
    appendMessage('user',text);welcome.hidden=true;
    const pend=renderPending();
    const tools=[];
    try{
      const resp=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:text,message_history:s.history||'',session_id:s.id})});
      if(!resp.ok)throw new Error((await resp.text())||('HTTP '+resp.status));
      const reader=resp.body.getReader(),dec=new TextDecoder();let buf='';
      for(;;){
        const part=await reader.read();if(part.done)break;
        buf+=dec.decode(part.value,{stream:true});
        let idx;while((idx=buf.indexOf('\\n\\n'))>=0){
          const chunk=buf.slice(0,idx);buf=buf.slice(idx+2);
          for(const line of chunk.split('\\n')){
            if(!line.startsWith('data: '))continue;
            let ev;try{ev=JSON.parse(line.slice(6))}catch{continue}
            if(ev.stage==='sprite'){pend.statusTxt.textContent='Syncing ReuseCode to your Sprite…'}
            else if(ev.stage==='heartbeat'){pend.statusTxt.textContent='Still working — the agent is researching repositories…'}
            else if(ev.stage==='tool'){tools.push(ev.message);pend.statusTxt.textContent='Running '+ev.message+'…'}
            else if(ev.stage==='done'){
              pend.stop();
              const reply=ev.response||'No response returned.';
              s.history=ev.message_history||s.history||'';
              s.messages.push({role:'assistant',content:reply,tools});persist();
              pend.content.innerHTML=md(reply);
              if(tools.length){const act=document.createElement('div');act.className='activity';act.appendChild(chipLabel('Sprite tools'));tools.forEach(t=>act.appendChild(chip(t)));pend.content.parentElement.appendChild(act)}
            }
            else if(ev.stage==='error'){pend.stop();const d=document.createElement('div');d.className='md error';d.textContent='Error: '+ev.message;pend.content.appendChild(d);s.messages.push({role:'assistant',content:'Error: '+ev.message,tools});persist()}
          }
        }
      }
    }catch(err){
      pend.stop();
      const d=document.createElement('div');d.className='md error';d.textContent='The agent could not finish this turn: '+err.message;
      pend.content.appendChild(d);s.messages.push({role:'assistant',content:'Error: '+err.message,tools});persist();
    }finally{send.disabled=false;input.focus()}
  }

  send.addEventListener('click',submitMessage);
  input.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();submitMessage()}});
  function autoGrow(){input.style.height='auto';input.style.height=Math.min(input.scrollHeight,220)+'px'}
  input.addEventListener('input',autoGrow);
  newChat.onclick=()=>{const s={id:'s'+Date.now().toString(36)+Math.random().toString(36).slice(2,6),title:'',messages:[],history:''};sessions.unshift(s);activeId=s.id;persist();renderAll();input.focus()};
  messagesEl.addEventListener('click',e=>{
    const b=e.target.closest('.copy');if(!b)return;
    const code=b.closest('.codeblock')&&b.closest('.codeblock').querySelector('code');
    if(code&&navigator.clipboard)navigator.clipboard.writeText(code.textContent).then(()=>{b.textContent='Copied';setTimeout(()=>b.textContent='Copy',1200)}).catch(()=>{});
  });
  document.querySelectorAll('.suggestion').forEach(b=>b.onclick=()=>{input.value=b.textContent;autoGrow();input.focus()});
  if(!sessions.length){sessions=[{id:'s'+Date.now().toString(36),title:'',messages:[],history:''}];activeId=sessions[0].id;persist()}
  if(!cur())activeId=sessions[0]&&sessions[0].id;
  renderAll();

  // Warm the Sprite on page load so the first message skips cold-start.
  const statusEl=document.querySelector('.status');
  if(statusEl&&window.fetch){
    statusEl.innerHTML='<span class="dot"></span> Waking Sprite…';
    fetch('/api/warmup',{cache:'no-store'})
      .then(r=>r.json())
      .then(j=>{statusEl.innerHTML='<span class="dot"></span> '+(j.ok?'Sprite ready':'Sprite unreachable')+' · OpenAI-compatible'})
      .catch(()=>{statusEl.innerHTML='<span class="dot"></span> Sprite unreachable · OpenAI-compatible'});
  }

  // Merge sessions stored inside the Sprite so chats survive a cleared browser.
  // Opening one sends an empty history; agent-chat falls back to stored history.
  if(window.fetch){
    fetch('/api/sessions',{cache:'no-store'})
      .then(r=>r.json())
      .then(j=>{
        (j.sessions||[]).forEach(e=>{
          if(e.id&&!sessions.some(s=>s.id===e.id)){
            sessions.push({id:e.id,title:e.title||'Sprite chat',messages:[],history:'',remote:true});
          }
        });
        persist();renderAll();
      })
      .catch(()=>{});
  }
})();
</script>
</body>
</html>
"""
