/* PODA home shell: Ask, Plan, Notion, Files & Agent, Privacy, System. Vanilla, local-only, no remote assets. */
(function () {
  'use strict';
  const { $, $$, el, api, ApiError, errorDetail, errorNode, toast, confirmDialog, promptDialog, skeleton, emptyState, pill, statusPill, route, renderRoute, navigate, registerCommand, openPalette, loadBuild, fmtTime, fmtBytes } = window.PODA;
  const rich = window.PODAChatRendering;

  // ---------- Navigation ----------
  $('#memoryBtn').addEventListener('click', () => { window.location.assign('/memory-viewer'); });
  $$('.nav-item').forEach((b) => { if (b.id !== 'memoryBtn') b.addEventListener('click', () => navigate(b.dataset.route)); });
  $('#paletteBtn').addEventListener('click', openPalette);
  const navMenu = $('#navMenu');
  const setMenu = (open) => {
    navMenu.setAttribute('aria-expanded', String(open));
    $('#nav').classList.toggle('menu-open', open);
  };
  navMenu.addEventListener('click', () => setMenu(navMenu.getAttribute('aria-expanded') !== 'true'));
  const showDetails = (open) => {
    $('#inspector').hidden = !open;
    $('.shell').classList.toggle('inspector-open', open);
    $('#inspectorToggle').setAttribute('aria-expanded', String(open));
  };
  $('#inspectorToggle').addEventListener('click', () => showDetails($('#inspector').hidden));
  $('#inspectorClose').addEventListener('click', () => { showDetails(false); $('#inspectorToggle').focus(); });
  document.addEventListener('poda:navigation', () => { setMenu(false); showDetails(false); });
  $('.skip-link').addEventListener('click', (event) => { event.preventDefault(); $('#view').focus(); });
  const masterApproval = $('#masterApproval');
  function renderMasterApproval(data) {
    const enabled=Boolean(data?.enabled);
    masterApproval.setAttribute('aria-checked',String(enabled));
    masterApproval.classList.toggle('btn-primary',enabled);
    masterApproval.classList.toggle('btn-ghost',!enabled);
    masterApproval.textContent='AUTO-APPROVE · '+(enabled?'ON':'OFF');
    masterApproval.disabled=false;
  }
  async function refreshMasterApproval() {
    try { renderMasterApproval(await api('/agent/master-approval')); }
    catch { masterApproval.disabled=true; masterApproval.textContent='AUTO-APPROVE · Unavailable'; }
  }
  masterApproval.addEventListener('click',async()=>{
    const enabled=masterApproval.getAttribute('aria-checked')!=='true';
    if(enabled && !await confirmDialog({title:'Enable master auto-approval?',body:'Automatically approve authorized local application access, explicitly requested project launchers and routine local actions across chats until you turn this off. Computer Use will continue without approval cards; unsupported or protected operations stop with an explanation. macOS permissions remain separate.',confirmLabel:'Enable auto-approval'}))return;
    masterApproval.disabled=true;
    try{
      renderMasterApproval(await api('/agent/master-approval',{method:'PUT',body:{enabled}}));
      toast(enabled?'Master auto-approval enabled.':'Master auto-approval disabled; new native actions require review.','ok');
    }catch(e){toast(errorDetail(e).message,'danger');await refreshMasterApproval();}
  });
  window.addEventListener('focus',refreshMasterApproval);
  // All desktop windows read the same server setting. It resets on restart.
  setInterval(refreshMasterApproval,5000);
  refreshMasterApproval();
  const developerToggle = $('#developerToggle');
  function applyDeveloperMode(enabled) {
    document.documentElement.classList.toggle('developer-mode', enabled);
    developerToggle.setAttribute('aria-pressed', String(enabled));
  }
  developerToggle.addEventListener('click', async () => {
    developerToggle.disabled = true;
    try {
      const saved = await api('/system/view-preferences', { method: 'PUT',
        body: { developer_mode: developerToggle.getAttribute('aria-pressed') !== 'true' } });
      applyDeveloperMode(saved.developer_mode);
      toast(saved.developer_mode ? 'Developer mode is on.' : 'Developer mode is off.', 'ok');
    } catch (err) { toast(errorDetail(err).message, 'danger'); }
    finally { developerToggle.disabled = false; }
  });
  api('/system/view-preferences').then(data => applyDeveloperMode(data.developer_mode)).catch(() => {});
  window.addEventListener('hashchange', renderRoute);
  window.addEventListener('unhandledrejection', (event) => {
    event.preventDefault();
    const detail = errorDetail(event.reason);
    toast(document.documentElement.classList.contains('developer-mode') ? detail.message : 'That action could not finish. Try again.', 'danger');
  });
  document.addEventListener('keydown', (e) => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const tag = document.activeElement?.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || document.activeElement?.isContentEditable) return;
    const map = { 0: 'daily', 1: 'ask', 2: 'memory', 3: 'projects', 4: 'notion', 5: 'mail', 6: 'files', 7: 'privacy', 8: 'system', 9: 'personalize' };
    if (map[e.key]) { e.preventDefault(); if (map[e.key] === 'memory') window.location.assign('/memory-viewer'); else navigate(map[e.key]); }
  });

  const screens = [['ask', 'Chat', '1'], ['personalize', 'Personalize', '9'], ['projects', 'Projects', '3'], ['notion', 'Calendar', '4'], ['mail', 'Mail', '5'], ['messages', 'Messages', ''], ['files', 'Files & access', '6'], ['addons', 'Add-ons', ''], ['privacy', 'Privacy', '7'], ['daily', 'Daily Automation', '0'], ['system', 'System', '8']];
  for (const [name, label, key] of screens) registerCommand({ label: `Go to ${label}`, kind: 'Screen', key, keywords: name === 'mail' ? 'email inbox gmail apple mail' : '', run: () => navigate(name) });
  registerCommand({ label: 'Open Brain', kind: 'Screen', key: '2', keywords: 'open3d 3d Brain', run: () => window.location.assign('/memory-viewer') });
  registerCommand({ label: 'Check capabilities', kind: 'Action', keywords: 'ledger status', run: async () => { const c = await api('/capabilities'); toast(`llama.cpp ${c.inference?.reachable ? 'reachable' : 'unreachable'} · Notion ${c.notion?.status || 'DISCONNECTED'} · ${c.filesystem?.granted_roots?.length || 0} path grants`); navigate('system'); } });
  registerCommand({ label: 'Create encrypted backup', kind: 'Action', keywords: 'privacy export', run: async () => { const r = await api('/privacy/backup', { method: 'POST' }); toast(`Backup written: ${r.path.split('/').pop()}`, 'ok'); } });
  registerCommand({ label: 'Toggle offline mode', kind: 'Action', keywords: 'network egress', run: async () => { const s = await api('/privacy/status'); const next = !s.egress?.offline_mode; await api('/privacy/offline', { method: 'POST', body: { enabled: next } }); toast(`Offline mode ${next ? 'enabled' : 'disabled'}`, 'ok'); } });
  registerCommand({ label: 'Refresh capability ledger', kind: 'Action', run: async () => { await api('/capabilities/ledger'); toast('Ledger refreshed from runtime', 'ok'); } });

  // ---------- Shared helpers ----------
  async function* chatEvents(runId, signal) {
    let cursor = 0, failures = 0;
    const path = '/chat/runs/' + encodeURIComponent(runId) + '/stream?after=';
    // The server emits a heartbeat every ten seconds, including while waiting
    // for the model. A sliding inactivity watchdog replaces the total deadline.
    while (!signal.aborted) {
      let reader, timer, timedOut = false;
      const connection = new AbortController();
      const combined = AbortSignal.any([signal, connection.signal]);
      const arm = () => {
        clearTimeout(timer);
        timer = setTimeout(() => { timedOut = true; connection.abort(); }, 60000);
      };
      try {
        arm();
        const res = await api(path + cursor, { signal: combined, raw: true, timeoutMs: null });
        if (!res.ok || !res.body) {
          const detail = await res.json().catch(() => null);
          throw new ApiError(res.status, detail?.detail || `HTTP ${res.status}`);
        }
        reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        for (;;) {
          arm();
          const { value, done } = await reader.read();
          clearTimeout(timer);
          if (done) break;
          if (!value?.length) continue;
          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split('\n\n');
          buffer = frames.pop() || '';
          for (const frame of frames) {
            let event = 'message', dataText = '', id = 0;
            for (const line of frame.split('\n')) {
              if (line.startsWith('event:')) event = line.slice(6).trim();
              else if (line.startsWith('data:')) dataText += line.slice(5).trim();
              else if (line.startsWith('id:')) id = Number(line.slice(3).trim());
            }
            if (!dataText || (id && id <= cursor)) continue;
            let data;
            try { data = JSON.parse(dataText); } catch { continue; }
            if (id) cursor = id;
            failures = 0;
            yield [event, data];
            if (event === 'done' || event === 'error' || (event === 'status' && data.message === 'cancelled')) return;
          }
        }
      } catch (err) {
        if (signal.aborted || (err instanceof ApiError && err.status < 500 && err.status !== 408)) throw err;
        if (err.name === 'AbortError' && !timedOut) throw err;
      } finally {
        clearTimeout(timer);
        connection.abort();
        await reader?.cancel().catch(() => {});
      }
      if (signal.aborted) throw new DOMException('Subscription stopped', 'AbortError');
      failures++;
      yield ['reconnecting', {}];
      // A successful heartbeat or token resets failures. Never stop a healthy
      // long-running server job just because the connection was dropped.
      if (failures >= 3) {
        const state = await api('/chat/runs/' + encodeURIComponent(runId), {signal, timeoutMs: 10000}).catch(() => null);
        if (state && ['running','completed','failed','cancelled'].includes(state.state) && (state.state === 'running' || state.last_event_id > cursor)) {
          failures = 0;
        } else if (failures >= 6 || state) {
          throw new Error('The live connection was lost. Your server-owned response may be saved; reopen the chat to recover it.');
        }
      }
      await new Promise(resolve => setTimeout(resolve, Math.min(4000, 400 * Math.max(1, failures))));
    }
    throw new DOMException('Subscription stopped', 'AbortError');
  }

  const chatPhase = {
    reading_attachments: 'Reading attached files',
    reading_images: 'Reading images',
    generating_reply: 'Generating reply',
    writing_archive: 'Writing files for your ZIP',
    saving_archive: 'Verifying and saving your ZIP',
    planning_tools: 'Planning tool steps',
    planner_ready: 'Planning tool steps',
    planner_fallback: 'Retrying tool planning with another model',
  };

  function sandboxDownloadLink(filename) {
    return el('a', { class: 'btn btn-sm', href: '/agent/sandbox/download/' + encodeURIComponent(filename),
      download: filename, 'data-chat-download': 'true' }, `Download ${filename}`);
  }
  function sandboxReceiptLink(receipt) {
    if (receipt.tool !== 'sandbox_write' || receipt.outcome !== 'succeeded') return null;
    try {
      const { filename } = JSON.parse(receipt.detail);
      return filename ? sandboxDownloadLink(filename) : null;
    } catch { return null; }
  }
  function section(title, meta, ...children) {
    return el('section', { class: 'card stack' }, el('div', { class: 'card-head' }, el('h2', {}, title), meta ? el('span', { class: 'meta' }, meta) : null), ...children);
  }
  function kv(pairs) {
    const dl = el('dl', { class: 'kv' });
    for (const [k, v] of pairs) { dl.append(el('dt', {}, k), el('dd', {}, v === null || v === undefined || v === '' ? el('span', { class: 'faint' }, 'none') : (v instanceof Node ? v : String(v)))); }
    return dl;
  }
  function yesNo(v) { return pill(v ? 'yes' : 'no', v ? 'ok' : 'danger'); }
  function jsonBox(obj) { return el('pre', { class: 'json dev-only' }, JSON.stringify(obj, null, 2)); }
  async function load(target, fn) {
    target.innerHTML = ''; target.appendChild(skeleton(3, true));
    try { const node = await fn(); target.innerHTML = ''; if (node) target.appendChild(node.tagName === 'TABLE' ? el('div', { class: 'table-scroll', tabindex: 0 }, node) : node); }
    catch (err) { target.innerHTML = ''; target.appendChild(errorNode(err)); }
  }

  // =====================================================================
  // ASK
  // =====================================================================
  // Each explicit New chat starts a fresh session. Only session/run IDs persist through
  // hard navigation; the transcript is restored from PODA's encrypted local store.
  const askState = {
    sessionId: sessionStorage.getItem('poda_session_id') || null,
    workDiscussion: !!sessionStorage.getItem('poda_session_id'),
    runId: sessionStorage.getItem('poda_active_run') || null,
    discussionMode: '', mode: 'auto', thinking: 'balanced', useMemory: true,
    controller: null, transcript: []
  };
  // Only opaque identifiers go in browser storage. Full conversations remain in encrypted SQLite.
  const persistSession = () => {
    if (askState.sessionId && askState.workDiscussion) sessionStorage.setItem('poda_session_id', askState.sessionId);
    else sessionStorage.removeItem('poda_session_id');
    if (askState.runId && askState.workDiscussion) sessionStorage.setItem('poda_active_run', askState.runId);
    else sessionStorage.removeItem('poda_active_run');
  };

  async function refreshWorkDiscussions() {
    const links = $('#workDiscussionLinks');
    if (!links) return;
    const [data, active] = await Promise.all([api('/chat/sessions').catch(() => null),api('/chat/runs').catch(() => null)]);
    if (!data) return;
    const running = new Set((active?.runs || []).map(run=>run.session_id));
    const projects = (await api('/project-manager/projects').catch(()=>null))?.projects || [];
    const groups = await Promise.all(projects.map(async p=>({p,detail:await api('/project-manager/projects/'+encodeURIComponent(p.id)).catch(()=>null)})));
    const filed=new Set();
    const link=item=>el('a',{href:'#/ask?session='+encodeURIComponent(item.session_id),title:item.title||item.label,'aria-current':item.session_id===askState.sessionId?'page':'false'},(item.title||item.label)+(running.has(item.session_id)?' · Running':''));
    const sections=groups.map(({p,detail})=>{
      const chats=[...(detail?.chats||[]),...(detail?.tasks||[]).flatMap(t=>t.chats||[])];
      const unique=chats.filter(c=>{if(filed.has(c.session_id))return false;filed.add(c.session_id);return true;});
      const create=el('button',{class:'btn btn-sm',type:'button',onclick:async()=>{
        try{
          const h=await api('/chat/work',{method:'POST'});
          await api('/chat/session/'+encodeURIComponent(h.session_id)+'/filing',{method:'PUT',body:{project_id:p.id,task_id:null}});
          location.hash='#/ask?session='+encodeURIComponent(h.session_id);
          refreshWorkDiscussions();
        }catch(e){toast(errorDetail(e).message,'danger');}
      }},'+ New chat');
      return el('details',{open:true,class:'sidebar-project'},el('summary',{},p.name),create,...unique.map(link));
    });
    links.replaceChildren(...sections,...(data.sessions||[]).filter(c=>!filed.has(c.session_id)).map(link));
  }
  refreshWorkDiscussions();

  $('#nav [data-route="ask"]')?.addEventListener('click', () => {
    if (!askState.workDiscussion) return;
    askState.controller?.abort();
    Object.assign(askState, {sessionId:null, workDiscussion:false, discussionMode:'', runId:null, transcript:[], controller:null});
    persistSession();
  });

  route('ask', async ({ view, inspector, setTitle, setInspectorTitle }) => {
    const requestedSession = new URLSearchParams(location.hash.split('?')[1] || '').get('session');
    if (requestedSession && requestedSession !== askState.sessionId) {
      askState.controller?.abort();
      askState.controller = null;
      askState.sessionId = requestedSession;
      askState.workDiscussion = true;
      askState.discussionMode = '';
      askState.runId = null;
      askState.transcript = [];
      persistSession();
    }
    setTitle('Chat'); setInspectorTitle('Chat details');
    refreshWorkDiscussions();
    $('#viewCrumb').textContent = 'Grounded local chat';
    const messages = el('div', { class: 'messages', id: 'messages', 'aria-live': 'polite' });
    const textarea = el('textarea', { placeholder: 'Ask PODA. Shift+Enter for a new line.', rows: 1, 'aria-label': 'Message' });
    const sendBtn = el('button', { class: 'btn btn-primary', type: 'submit' }, 'Send');
    const stopBtn = el('button', { class: 'btn btn-danger', type: 'button', hidden: true }, 'Stop');
    const statusLine = el('div', { class: 'status-line', role: 'status' });
    const fileInput = el('input', { type: 'file', multiple: true, hidden: true, 'aria-label': 'Choose chat attachments' });
    const attachBtn = el('button', { class: 'btn btn-ghost btn-sm', type: 'button', title: 'Attach files or drop them into this chat' }, 'Attach files');
    const draftAttachments = el('div', { class: 'chat-files', 'aria-label': 'Files for this message', hidden: true });
    const draftFiles = [];
    function drawDraftFiles() {
      draftAttachments.replaceChildren(...draftFiles.map((file, index) => {
        const remove = el('button', { class: 'btn btn-sm btn-ghost', type: 'button', 'aria-label': 'Remove ' + file.name }, '×');
        remove.onclick = () => { draftFiles.splice(index, 1); drawDraftFiles(); };
        return el('span', { class: 'chat-file' }, el('span', {}, file.name), remove);
      }));
      draftAttachments.hidden = !draftFiles.length;
    }
    function addFiles(files) {
      if (askState.controller) { toast('Wait for the current reply before adding files.', 'warn'); return; }
      let skipped = false;
      for (const file of files) {
        if (!file.size || file.size > 16 * 1024 * 1024 || draftFiles.length >= 4
            || file.size + draftFiles.reduce((size, item) => size + item.size, 0) > 32 * 1024 * 1024) {
          skipped = true;
          continue;
        }
        if (!draftFiles.some((item) => item.name === file.name && item.size === file.size && item.lastModified === file.lastModified)) {
          draftFiles.push(file);
        }
      }
      drawDraftFiles();
      if (skipped) toast('Attach up to four files, 16 MiB each and 32 MiB total. Empty files are skipped.', 'warn');
      textarea.focus();
    }
    attachBtn.onclick = () => fileInput.click();
    fileInput.onchange = () => { addFiles([...fileInput.files]); fileInput.value = ''; };
    textarea.addEventListener('paste', (event) => {
      const files = [...(event.clipboardData?.files || [])];
      if (files.length) { event.preventDefault(); addFiles(files); }
    });
    const seg = (name, options, value, onChange) => {
      const wrap = el('div', { class: 'seg', role: 'group', 'aria-label': name });
      for (const [val, label] of options) {
        const b = el('button', { type: 'button', 'aria-pressed': val === value ? 'true' : 'false' }, label);
        b.onclick = () => { $$('button', wrap).forEach((x) => x.setAttribute('aria-pressed', 'false')); b.setAttribute('aria-pressed', 'true'); onChange(val); };
        wrap.appendChild(b);
      }
      return wrap;
    };
    const memoryToggle = el('label', { class: 'check' }, el('input', { type: 'checkbox', checked: askState.useMemory, onchange: (e) => { askState.useMemory = e.target.checked; } }), 'Use memory');
    const slashMenu = window.PODAChatCommands?.mount(textarea, () => askState.sessionId);
    const voiceInput=el('input',{type:'file',accept:'.wav,audio/wav',hidden:true});
    const voiceBtn=el('button',{type:'button',class:'btn btn-ghost btn-sm',hidden:true,title:'Transcribe a local 16 kHz PCM WAV recording'},'Voice file');
    const voiceState=api('/connections/voice').then(state=>{voiceBtn.hidden=!state.transcribe;return state;}).catch(()=>null);
    voiceBtn.onclick=()=>voiceInput.click();
    voiceInput.onchange=async()=>{
      const audio=voiceInput.files?.[0];voiceInput.value='';
      if(!audio||askState.controller)return;
      const form=new FormData();form.append('file',audio,audio.name);voiceBtn.disabled=true;
      try{const result=await api('/connections/voice/transcribe',{method:'POST',body:form,timeoutMs:240000});textarea.value+=(textarea.value?' ':'')+result.text;textarea.focus();toast('Local transcript ready. Review before sending.','ok');}
      catch(e){toast(errorDetail(e).message,'danger');}finally{voiceBtn.disabled=false;}
    };
    function addSpeak(row,content){
      if(!content||row.querySelector('[data-speak]'))return;
      const label=content.length>16000?'Read first 16,000 characters':'Read aloud';
      const button=el('button',{type:'button',class:'btn btn-ghost btn-sm','data-speak':'1',onclick:async()=>{
        button.disabled=true;button.textContent='Speaking…';
        try{await api('/connections/voice/speak',{method:'POST',body:{text:content.slice(0,16000)},timeoutMs:200000});}
        catch(e){toast(errorDetail(e).message,'danger');}finally{button.disabled=false;button.textContent=label;}
      }},label);
      button.hidden=true;
      voiceState.then(state=>{button.hidden=!state?.speak;});
      row.append(button);
    }
    const composer = el('form', { class: 'composer' }, fileInput, voiceInput, draftAttachments, slashMenu?.field || textarea,
      el('div', { class: 'composer-bar' }, attachBtn, voiceBtn, slashMenu?.trigger, slashMenu?.pluginTrigger,
        seg('Model', [['auto', 'Auto'], ['fast', 'Fast'], ['advanced', 'Advanced'], ['deep', 'Deep']], askState.mode, (v) => { askState.mode = v; }),
        (() => { const w = seg('Thinking', [['fast', 'Quick'], ['balanced', 'Balanced'], ['deep', 'Deep think']], askState.thinking, (v) => { askState.thinking = v; }); const deep = $$('button', w)[2]; if (deep) deep.title = 'Also reads in-depth memory (the full question and answer pairs behind each surface memory)'; return w; })(),
        memoryToggle, el('span', { class: 'spacer' }), el('button', { class: 'btn btn-ghost', type: 'button', title: 'Start a fresh conversation. Nothing is deleted: this chat stays in your memory web and can be recalled later.', onclick: () => newChat() }, 'New chat'), stopBtn, sendBtn));
    const chatScreen = el('div', { class: 'screen ask' }, messages, el('div', { class: 'stack-sm' }, statusLine, composer));
    view.appendChild(chatScreen);
    chatScreen.addEventListener('dragover', (event) => {
      if (!event.dataTransfer?.types.includes('Files')) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = 'copy';
      composer.classList.add('file-drop');
    });
    chatScreen.addEventListener('dragleave', (event) => {
      if (!chatScreen.contains(event.relatedTarget)) composer.classList.remove('file-drop');
    });
    chatScreen.addEventListener('drop', (event) => {
      composer.classList.remove('file-drop');
      if (!event.dataTransfer?.files.length) return;
      event.preventDefault();
      addFiles([...event.dataTransfer.files]);
    });

    // Inspector
    const recallBox = el('div', { class: 'stack-sm' }, el('p', { class: 'faint small' }, 'Send a message to see which memories were recalled and why.'));
    const sessionBox = el('div', { class: 'stack-sm' });
    inspector.append(el('div', { class: 'stack-sm' }, el('h3', {}, 'Why was this recalled?'), recallBox), el('div', { class: 'divider' }), el('div', { class: 'stack-sm' }, el('h3', {}, 'Last response'), sessionBox));
    const checkpointBox = el('div', { class: 'stack-sm', hidden: true }, el('h3', {}, 'Workflow checkpoints'));
    inspector.append(checkpointBox);
    const nativeLog=el('div',{class:'stack-sm'});
    const nativePermissions=el('p',{class:'small muted',role:'status'},'Native permissions have not been checked.');
    const showNativePermissions=(driver)=>{nativePermissions.textContent=driver?.helper_path?'Accessibility: '+(driver.trusted?'allowed':'not allowed')+' · Screen Recording: '+(driver.screen_recording?'allowed':'not allowed')+' · Input events: '+(driver.post_events?'allowed':'not allowed'):'Native helper unavailable.';};
    const nativePanel=el('section',{class:'stack-sm',hidden:true},el('h3',{},'Computer Use · Live activity'),el('p',{class:'small muted'},'Background control is the default. Input delivery is verified by subsequent observations.'),nativePermissions,
      el('div',{class:'row'},el('button',{type:'button',class:'btn btn-sm',onclick:async()=>{try{showNativePermissions((await api('/computer-use')).driver);}catch(e){nativePermissions.textContent=errorDetail(e).message;}}},'Check permissions'),
      el('button',{type:'button',class:'btn btn-sm',onclick:async()=>{try{showNativePermissions(await api('/computer-use/permissions/request',{method:'POST'}));}catch(e){nativePermissions.textContent=errorDetail(e).message;}}},'Request missing permissions')),nativeLog,
      el('button',{type:'button',class:'btn btn-danger btn-sm',onclick:async()=>{
        try{await api('/computer-use/stop-all',{method:'POST'});nativeActivity('Stopped · authorization revoked');refreshMasterApproval();}
        catch(e){toast(errorDetail(e).message,'danger');}
      }},'Stop Computer Use'));
    const vdjPort=el('input',{class:'input',type:'number',min:'1',max:'65535',value:'80','aria-label':'VirtualDJ local port'});
    const vdjToken=el('input',{class:'input',type:'password',placeholder:'Optional authentication string','aria-label':'VirtualDJ authentication'});
    const vdjStatus=el('p',{class:'small muted'},'Optional local adapter is off.');
    const vdjConnect=el('button',{class:'btn btn-sm',type:'button'},'Verify & enable');
    const vdjDisable=el('button',{class:'btn btn-sm btn-ghost',type:'button'},'Disable');
    async function vdjUpdate(enabled){
      vdjConnect.disabled=vdjDisable.disabled=true;
      try{
        const body={enabled,port:Number(vdjPort.value)};
        if(vdjToken.value)body.token=vdjToken.value;
        const result=await api('/computer-use/adapters/virtualdj',{method:'PUT',body});
        vdjStatus.textContent=result.enabled?'Verified local adapter enabled'+(result.version?' · '+result.version:''):'Local adapter disabled';
      }catch(e){vdjStatus.textContent=errorDetail(e).message;}
      finally{vdjToken.value='';vdjConnect.disabled=vdjDisable.disabled=false;}
    }
    vdjConnect.onclick=()=>vdjUpdate(true);vdjDisable.onclick=()=>vdjUpdate(false);
    const vdjDetails=el('details',{class:'stack-sm'},el('summary',{},'VirtualDJ · direct local control'),
      el('p',{class:'small muted'},'Optional: enable VirtualDJ’s Network Control extension (Pro license required), enter its port and authentication string. PODA connects only to 127.0.0.1. The adapter can load a selected local track to an empty deck and verify playback without graphical input.'),
      el('label',{class:'field'},el('span',{class:'label'},'Loopback port'),vdjPort),vdjToken,
      el('div',{class:'row'},vdjConnect,vdjDisable),vdjStatus);
    vdjDetails.addEventListener('toggle',async()=>{if(vdjDetails.open){try{const result=await api('/computer-use/adapters/virtualdj');vdjPort.value=String(result.port);vdjStatus.textContent=result.enabled?'Local adapter enabled':'Local adapter disabled';}catch(e){vdjStatus.textContent=errorDetail(e).message;}}});
    nativePanel.append(vdjDetails);
    inspector.prepend(nativePanel);
    function nativeActivity(message){
      if(nativePanel.hidden){nativePanel.hidden=false;showDetails(true);}
      nativeLog.prepend(el('p',{class:'small',role:'status'},message));
      while(nativeLog.children.length>35)nativeLog.lastElementChild.remove();
    }
    const proposalCards = new Map();
    const proposalMessages = new Map();
    const checklistPanel = el('div');
    inspector.prepend(checklistPanel);
    const workControl = el('button', {class:'btn btn-sm', type:'button', 'aria-pressed':'false'}, 'Work mode');
    const rename = el('button', {class:'btn btn-sm btn-ghost', type:'button'}, 'Rename');
    const project = el('select', {class:'input', 'aria-label':'Project'});
    const task = el('select', {class:'input', 'aria-label':'Task'});
    const filing = el('div', {class:'chat-filing', hidden:true},
      el('label', {}, 'Project', project), el('label', {}, 'Task', task), rename);
    const modeStatus = el('span', {class:'chat-mode-badge', hidden:true, role:'status'});
    const diagnosticToggle=el('input',{type:'checkbox'});
    const diagnosticLabel=el('label',{class:'check',title:'Opt in to locally storing emitted thought and workflow events for subsequent diagnostic export. May contain private information.'},diagnosticToggle,'Record diagnostics');
    diagnosticToggle.onchange=async()=>{
      if(diagnosticToggle.checked&&!await confirmDialog({title:'Record detailed chat diagnostics?',body:'For subsequent requests, PODA stores emitted local-model thought text, replies and workflow events locally. This may contain private information. Records are bounded and can be cleared; no data is uploaded automatically.',confirmLabel:'Enable recording'}))diagnosticToggle.checked=false;
    };
    const exportChat=el('button',{class:'btn btn-sm',type:'button',onclick:async()=>{
      if(!askState.sessionId)return toast('Send a message before exporting this chat.','warn');
      if(askState.controller)return toast('Stop or finish the current response before exporting.','warn');
      if(!await confirmDialog({title:'Export chat diagnostics?',body:'The JSON report contains chat text, local paths, recorded tool arguments, receipts and available model-emitted thought text. It can contain private information even after best-effort redaction. Review it before sharing with another AI.',confirmLabel:'Export JSON'}))return;
      try{
        const visible_transcript=askState.transcript.map(m=>({role:m.role,content:m.content,at:m.at,id:m.id,activity:m.activity,emitted_thought_text:m.emittedThoughtText}));
        const report=await api('/chat/session/'+encodeURIComponent(askState.sessionId)+'/diagnostics',{method:'POST',body:{visible_transcript}});
        const blob=new Blob([JSON.stringify(report,null,2)],{type:'application/json'});
        const url=URL.createObjectURL(blob);const a=el('a',{href:url,download:'poda-chat-diagnostics-'+askState.sessionId.slice(0,8)+'.json'});a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
      }catch(e){toast(errorDetail(e).message,'danger');}
    }},'Export chat');
    const clearTrace=el('button',{class:'btn btn-sm btn-ghost',type:'button',onclick:async()=>{
      if(!askState.sessionId||askState.controller)return;
      if(!await confirmDialog({title:'Clear recorded diagnostics?',body:'Delete this chat’s optional recorded runs. Existing messages and ordinary execution receipts are not deleted.',confirmLabel:'Clear records'}))return;
      try{await api('/chat/session/'+encodeURIComponent(askState.sessionId)+'/diagnostics',{method:'DELETE'});diagnosticToggle.checked=false;toast('Diagnostic records cleared.','ok');}catch(e){toast(errorDetail(e).message,'danger');}
    }},'Clear diagnostics');
    inspector.prepend(el('div',{class:'stack-sm'},el('h3',{},'Chat diagnostics'),diagnosticLabel,clearTrace));
    const branchStatus=el('span',{class:'small muted',hidden:true,role:'status'});
    const toolbar = el('div', {class:'chat-work-toolbar', role:'group', 'aria-label':'Chat organization'},
      filing, modeStatus,branchStatus,exportChat);
    chatScreen.prepend(toolbar);

    let workHeader, projects, headerRevision = 0;
    function showMode() {
      const mode = askState.discussionMode;
      modeStatus.hidden = !mode;
      modeStatus.textContent = mode ? mode[0].toUpperCase() + mode.slice(1) + ' mode · /' + mode + 'off' : '';
    }
    function setWorkControls() {
      workControl.setAttribute('aria-pressed', String(askState.workDiscussion));
      filing.hidden = !askState.workDiscussion;
      showMode();
    }
    async function refreshHeader(data) {
      const revision = ++headerRevision;
      const session = askState.sessionId;
      setWorkControls();
      branchStatus.hidden=true;
      if (!session || !askState.workDiscussion) return;
      const path = '/chat/session/' + encodeURIComponent(session);
      try {
        const [header, choices] = await Promise.all([
          data || api(path + '/header'),
          projects || api('/project-manager/projects').then(value => value.projects || []),
        ]);
        if (session !== askState.sessionId || revision !== headerRevision) return;
        workHeader = header;
        projects = choices;
        setTitle(header.title || 'Chat');
        if(header.branch_origin){
          const source=header.branch_origin;
          branchStatus.textContent='Branch from experience '+source.source_event_id.slice(0,8)+' (#'+source.source_sequence+')'+(source.source_state==='deleted'?' · source forgotten':'');
          branchStatus.hidden=false;
        }
        const projectId = header.folder?.project_id || '';
        const taskId = header.folder?.task_id || '';
        project.replaceChildren(el('option', {value:''}, 'No project'),
          ...choices.map(item => el('option', {value:item.id}, item.name)));
        project.value = projectId;
        task.disabled = true;
        task.replaceChildren(el('option', {value:''}, 'No task'));
        if (projectId) {
          const detail = await api('/project-manager/projects/' + encodeURIComponent(projectId));
          if (session !== askState.sessionId || revision !== headerRevision) return;
          for (const item of detail.tasks || []) task.append(el('option', {value:item.id}, item.title));
          task.value = taskId;
          task.disabled = false;
        }
      } catch (error) {
        if (session === askState.sessionId && revision === headerRevision) toast(error.message, 'warn');
      }
    }
    async function saveFiling(projectId, taskId) {
      if (askState.controller) {
        toast('Wait for the current response to finish before changing its task.', 'warn');
        await refreshHeader(workHeader);
        return;
      }
      const session = askState.sessionId;
      try {
        const header = await api('/chat/session/' + encodeURIComponent(session) + '/filing',
          {method:'PUT', body:{project_id:projectId || null, task_id:taskId || null}});
        if (session !== askState.sessionId) return;
        await refreshHeader(header);
        checklistPanel.replaceChildren();
        if (header.folder?.task_id) window.PODALearning?.checklist(session, checklistPanel);
        slashMenu?.reset();
        refreshWorkDiscussions();
      } catch (error) { toast(error.message, 'warn'); refreshHeader(workHeader); }
    }
    project.onchange = () => saveFiling(project.value, '');
    task.onchange = () => saveFiling(project.value, task.value);
    rename.onclick = async () => {
      const session = askState.sessionId;
      const title = await promptDialog({title:'Rename chat', label:'Discussion title', value:workHeader?.title || ''});
      if (!title?.trim() || session !== askState.sessionId) return;
      try {
        const result = await api('/chat/session/' + encodeURIComponent(session) + '/title', {method:'PATCH', body:{title}});
        if (session !== askState.sessionId) return;
        setTitle(result.title);
        if (workHeader) workHeader.title = result.title;
        refreshWorkDiscussions();
      } catch (error) { toast(error.message, 'warn'); }
    };
    workControl.onclick = async () => {
      if (askState.controller) { toast('Wait for the current response to finish.', 'warn'); return; }
      workControl.disabled = true;
      try {
        if (askState.workDiscussion) {
          await newChat({keepDraft:true});
        } else {
          const suffix = askState.sessionId ? '?session_id=' + encodeURIComponent(askState.sessionId) : '';
          const header = await api('/chat/work' + suffix, {method:'POST'});
          askState.sessionId = header.session_id;
          askState.workDiscussion = true;
          history.replaceState(null, '', '#/ask?session=' + encodeURIComponent(header.session_id));
          persistSession();
          await refreshHeader(header);
          refreshWorkDiscussions();
        }
      } catch (error) { toast(error.message, 'warn'); }
      finally { workControl.disabled = false; }
    };
    refreshHeader();
    if (askState.workDiscussion) window.PODALearning?.checklist(askState.sessionId, checklistPanel);
    const practice = (text, ref) => {
      if (askState.controller) return false;
      if (askState.discussionMode !== 'teach') {
        toast('Use /teach to answer practice questions.', 'warn');
        return false;
      }
      send(text, null, null, false, [], ref);
      return true;
    };
    function renderLearning(wrap, metaRow, message) {
      if (!window.PODALearning || !(message.sources?.length || message.widgets?.length)) return;
      const region = el('div', {class:'chat-learning-region'});
      wrap.insertBefore(region, metaRow);
      window.PODALearning.sources(message.sources, region);
      window.PODALearning.mount(message.widgets, region, practice, checklistPanel, askState.sessionId,
        message.id, askState.transcript.filter(m => m.practice?.message_id === message.id));
      if (!region.children.length) region.remove();
    }

    textarea.addEventListener('input', () => { textarea.style.height = 'auto'; textarea.style.height = Math.min(textarea.scrollHeight, 180) + 'px'; });
    textarea.addEventListener('keydown', (e) => {
      if (e.isComposing || slashMenu?.handleKey(e)) return;
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); composer.requestSubmit(); }
    });

    let stickToLatest = true;
    let lastAutoScroll = 0;
    function scrollToLatest() {
      if (!stickToLatest) return;
      messages.scrollTop = messages.scrollHeight;
      lastAutoScroll = messages.scrollTop;
    }
    messages.addEventListener('scroll', () => {
      if (Math.abs(messages.scrollTop - lastAutoScroll) < 1) return;
      stickToLatest = messages.scrollHeight - messages.clientHeight - messages.scrollTop < 56;
    });
    messages.addEventListener('poda:preview-ready', scrollToLatest);

    function addMessage(role, content, meta, attachments = []) {
      const wrap = el('div', { class: `msg msg-${role}` });
      const bubble = el('div', { class: 'bubble' });
      const metaRow = el('div', { class: 'msg-meta' }, el('span', {}, role === 'user' ? 'You' : 'PODA'), meta ? el('span', {}, fmtTime(meta)) : null);
      if (attachments.length) {
        wrap.append(el('div', { class: 'chat-files', 'aria-label': 'Attached files' },
          ...attachments.map((name) => el('span', { class: 'chat-file' }, name))));
      }
      wrap.append(bubble, metaRow);
      messages.appendChild(wrap);
      if (role === 'user') bubble.textContent = content;
      else rich.renderInto(bubble, content || '');
      scrollToLatest();
      return { wrap, bubble, metaRow };
    }
    messages.addEventListener('click', async (event) => {
      const link = event.target.closest('a[data-chat-download]');
      if (!link || !/\.md$/i.test(link.getAttribute('download') || '')) return;
      event.preventDefault();
      if (link.dataset.exporting) return;
      link.dataset.exporting = 'true';
      try { await rich.downloadMarkdownWithDiagrams(link.href, link.getAttribute('download')); }
      catch (error) { toast('Could not export diagrams: ' + error.message, 'danger'); }
      finally { delete link.dataset.exporting; }
    });
    function addTraceFeedback(row, traceId) {
      if(!traceId||row.querySelector('[data-trace-feedback]'))return;
      const label=el('span',{class:'small muted',role:'status'},'Rate response:');
      const buttons=[];
      const rate=async helpful=>{
        buttons.forEach(b=>b.disabled=true);
        try{
          await api('/system/adaptive-routing/'+encodeURIComponent(traceId)+'/feedback',{method:'PUT',body:{helpful}});
          label.textContent=helpful?'Marked helpful':'Marked not helpful';
          buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===Number(!helpful))));
        }catch(e){label.textContent='Feedback unavailable';}
        finally{buttons.forEach(b=>b.disabled=false);}
      };
      buttons.push(el('button',{type:'button',class:'btn btn-ghost btn-sm','aria-label':'Helpful response',onclick:()=>rate(true)},'Helpful'),
        el('button',{type:'button',class:'btn btn-ghost btn-sm','aria-label':'Unhelpful response',onclick:()=>rate(false)},'Not helpful'));
      row.append(el('span',{'data-trace-feedback':'1',class:'row'},label,...buttons));
    }
    function addDownload(row, download, sessionId) {
      if (!download?.message_id || !sessionId || row.querySelector('[data-chat-download]')) return;
      if (download.error) row.append(el('span', { class: 'small', role: 'status' }, download.error));
      if (download.sandbox_file) {
        const filename = download.sandbox_file;
        row.append(sandboxDownloadLink(filename));
        if (/\.png$/i.test(filename)) row.append(el('button', { class: 'btn btn-sm', onclick: async () => {
          try {
            const response = await fetch('/agent/sandbox/download/' + encodeURIComponent(filename), { credentials: 'same-origin' });
            if (!response.ok) throw new Error('Image unavailable');
            const png = new Blob([await response.arrayBuffer()], { type: 'image/png' });
            await navigator.clipboard.write([new ClipboardItem({ 'image/png': png })]); toast('Image copied.', 'ok');
          } catch { toast('Could not copy the image. Download the PNG instead.', 'danger'); }
        } }, 'Copy image'));
        const alreadyShown = [...row.parentElement.querySelectorAll('.chat-visual-inline')]
          .some((node) => node.dataset.filename === filename);
        const preview = alreadyShown ? null : rich.attachmentPreview(filename);
        if (preview) row.before(preview);
        return;
      }
      const url = `/chat/session/${encodeURIComponent(sessionId)}/messages/${encodeURIComponent(download.message_id)}/download`;
      row.append(el('a', { class: 'btn btn-sm', href: url, download: download.filename,
        'data-chat-download': 'true' }, download.filename === 'poda-response.md' ? 'Download reply' : `Download ${download.filename}`));
    }
    function workflowActivity(wrap) {
      const activity = el('ol', { class: 'small' });
      const title = el('summary', {}, 'Workflow activity');
      const trace = el('details', { class: 'thought-panel', hidden: true }, title, activity);
      wrap.append(trace);
      return (text) => {
        trace.hidden = false;
        activity.append(el('li', {}, text));
        if (activity.children.length > 81) activity.children[1].remove();
        title.textContent = `Workflow activity · ${activity.children.length}`;
      };
    }
    function recallActivity(relationships, memories, elapsed) {
      const timing = Number.isFinite(elapsed) ? ` · graph ${elapsed} ms` : '';
      return `Recalled ${relationships} relationships and ${memories} memories${timing}`;
    }
    function restoreActivity(wrap, entries) {
      if (!entries?.length) return;
      const add = workflowActivity(wrap);
      for (const entry of entries) {
        if (entry.event === 'status') {
          add([entry.message?.replaceAll('_', ' '), entry.model, entry.profile, entry.detail].filter(Boolean).join(' · '));
          if(entry.message==='native_computer_access')wrap.append(el('div',{class:'native-chat-notice'},'Computer Use · '+entry.detail));
        }
        if (entry.event === 'recall') add(recallActivity(entry.relationships, entry.memories, entry.graph_ms));
        if (entry.event === 'tool') add([entry.name, entry.outcome, entry.receipt_id ? '#' + entry.receipt_id.slice(0, 8) : ''].filter(Boolean).join(' · '));
        if (entry.event === 'proposal') {
          add(`Proposed ${entry.actions} actions for review`);
          proposalMessages.set(entry.proposal_id, wrap);
        }
        if (entry.event === 'done') add('Response finished · ' + entry.model);
      }
    }
    function showEmpty() {
      const suggestions = ['What can you do with files?', 'What is on my Notion calendar this week?', 'Summarize what you remember about my projects', 'Rank my current projects'];
      messages.appendChild(el('div', { class: 'hero-empty' },
        el('h2', {}, 'Private, grounded, local.'),
        el('p', { class: 'muted', style: { maxWidth: '54ch' } }, 'PODA answers from a verified runtime ledger, your visible memory graph, and tools you have explicitly authorized. Connected services and their permissions control what can leave this computer.'),
        el('p', { class: 'faint small', style: { maxWidth: '54ch' } }, 'PODA remembers the last several turns in this active chat without graph search. Older turns graduate into the visible memory web for selective long-term recall.'),
        el('div', { class: 'suggest' }, ...suggestions.map((s) => el('button', { class: 'btn btn-sm', type: 'button', onclick: () => { textarea.value = s; composer.requestSubmit(); } }, s)))));
    }

    // Restore only THIS local session from PODA's encrypted store after a full page navigation.
    // We intentionally do not save conversation text to browser localStorage/sessionStorage.
    let savedWorkflows = [];
    const readHistory = m => ({role:m.role, content:m.content, at:m.created_at, activity:m.workflow_activity,
      download:m.download, attachments:m.attachments, widgets:m.learning_widgets, sources:m.source_excerpts,
      practice:m.practice, id:m.id,traceId:m.trace_id});
    function restoreMessage(m) {
      const {wrap, metaRow} = addMessage(m.role, m.content, m.at, m.attachments);
      restoreActivity(wrap, m.activity);
      renderLearning(wrap, metaRow, m);
      if (!m.content && (m.widgets?.length || m.sources?.length)) $('.bubble', wrap)?.setAttribute('hidden', '');
      addDownload(metaRow, m.download, askState.sessionId);
      if(m.role==='assistant'){addTraceFeedback(metaRow,m.traceId);addSpeak(metaRow,m.content);}
      return wrap;
    }
    let earlier;
    if (askState.sessionId && askState.workDiscussion) {
      try {
        const history = await api('/chat/session/' + encodeURIComponent(askState.sessionId) + '/messages?limit=120');
        if (history.work_discussion === false) {
          askState.sessionId = null;
          askState.workDiscussion = false;
          askState.runId = null;
          historyReplaceChat();
          persistSession();
          setWorkControls();
          setTitle('Chat');
        }
        askState.discussionMode = history.discussion_mode || '';
        showMode();
        savedWorkflows = history.workflows || [];
        askState.transcript = (history.messages || []).filter((m) => m.role === 'user' || m.role === 'assistant')
          .map(readHistory);
        if (history.materials?.length) {
          inspector.append(el('details', {class:'stack-sm'}, el('summary', {}, 'Discussion materials'),
            ...history.materials.map(material => el('a', {
              href:'/chat/session/' + encodeURIComponent(askState.sessionId) + '/materials/' + encodeURIComponent(material.id),
              download:material.name
            }, material.name))));
        }
        if (history.interrupted) {
          askState.runId = null;
          persistSession();
          inspector.prepend(el('section', {class:'notice stack-sm'}, el('strong', {}, 'Interrupted by restart'),
            el('span', {}, history.interrupted.phase.replaceAll('_', ' ')),
            el('button', {type:'button', class:'btn btn-sm', onclick:() => {
              textarea.value = 'Continue the prior request. Review the saved actions and verify current state before repeating any changes. Earlier request: ' +
                history.interrupted.prompt;
              textarea.focus();
            }}, 'Continue from checkpoint')));
        }
        if (history.next_before) {
          let before = history.next_before;
          earlier = el('button', {type:'button', class:'btn btn-sm btn-ghost', onclick:async () => {
            earlier.disabled = true;
            try {
              const page = await api('/chat/session/' + encodeURIComponent(askState.sessionId) + '/messages?limit=120&before=' + before);
              const turns = (page.messages || []).map(readHistory);
              const beforeNode = earlier.nextSibling;
              for (const m of turns) messages.insertBefore(restoreMessage(m), beforeNode);
              askState.transcript.unshift(...turns);
              before = page.next_before;
              if (!before) earlier.remove();
            } catch (error) { toast(error.message, 'warn'); }
            finally { earlier.disabled = false; }
          }}, 'Load earlier messages');
        }
        if (!askState.runId) {
          const active = await api('/chat/runs').catch(() => null);
          askState.runId = (active?.runs || []).find(run=>run.session_id===askState.sessionId)?.run_id || null;
          persistSession();
        }
        if (askState.runId) {
          const run = await api('/chat/runs/' + encodeURIComponent(askState.runId)).catch(() => null);
          if (!run || (run.state !== 'running' && askState.transcript.at(-1)?.role === 'assistant')) {
            askState.runId = null; persistSession();
          }
        }
      } catch { /* Server might have restarted; active run status will report that accurately. */ }
    }
    if (askState.transcript.length) askState.transcript.forEach(restoreMessage);
    else showEmpty();
    if (earlier) messages.prepend(earlier);
    for (const workflow of savedWorkflows) {
      const parent = proposalMessages.get(workflow.id) || checkpointBox;
      if (parent === checkpointBox) checkpointBox.hidden = false;
      renderProposal(parent, { ...workflow, proposal_id: workflow.id });
    }
    scrollToLatest();
    function historyReplaceChat() { window.history.replaceState(null, '', '#/ask'); }
    async function newChat({keepDraft = false} = {}) {
      slashMenu?.reset();
      // Work Discussions run independently of this view. Explicit Stop cancels.
      if (askState.runId && !askState.workDiscussion) await api('/chat/runs/' + encodeURIComponent(askState.runId) + '/cancel', { method: 'POST' }).catch(() => {});
      const oldSubscriber=askState.controller; askState.controller=null; oldSubscriber?.abort();
      // Finalize rolling short-term turns into visible second-brain memories.
      if (askState.sessionId && !askState.workDiscussion) await api('/chat/session/' + encodeURIComponent(askState.sessionId) + '/flush', { method: 'POST' }).catch(() => {});
      historyReplaceChat();
      askState.workDiscussion = false; askState.discussionMode = ''; workHeader = null;
      setWorkControls(); branchStatus.hidden=true; checklistPanel.replaceChildren(); setTitle('Chat');
      askState.sessionId = null; askState.runId = null; askState.transcript = [];
      if (!keepDraft) { textarea.value = ''; draftFiles.length = 0; drawDraftFiles(); }
      proposalCards.clear(); proposalMessages.clear();
      checkpointBox.replaceChildren(el('h3', {}, 'Workflow checkpoints')); checkpointBox.hidden = true;
      persistSession();
      refreshWorkDiscussions();
      messages.innerHTML = ''; showEmpty(); statusLine.innerHTML = ''; recallBox.innerHTML = ''; sessionBox.innerHTML = '';
      recallBox.appendChild(el('p', { class: 'faint small' }, 'Send a message to see which memories were recalled and why.'));
      toast('Fresh conversation started', 'ok'); textarea.focus();
    }

    function tierPill(r) {
      const tier = String(r.tier || (r.node_type === 'surface' ? 'surface' : r.memory_kind === 'durable' ? 'durable' : 'in-depth')).replace(/_/g, '-');
      return pill(tier, tier === 'surface' ? 'lav' : tier === 'durable' ? 'ok' : 'accent');
    }
    function recallItem(r, max) {
      const f = r.factors || {};
      const go = () => window.location.assign(`/memory-viewer#focus=${encodeURIComponent(r.id)}`);
      return el('div', { class: `recall-item ${r.tier === 'surface' ? 'is-surface' : ''}`, role: 'button', tabindex: 0, onclick: go, onkeydown: (e) => { if (e.key === 'Enter') go(); } },
        el('div', { class: 'row-between' }, el('div', { class: 't' }, r.title || 'Untitled'), tierPill(r)),
        el('div', { class: 'score-bar' + (r.tier === 'surface' ? ' lav' : ''), style: { '--w': `${Math.round((r.score / max) * 100)}%` } }, el('i')),
        el('div', { class: 'chips' },
          el('span', { class: 'chip' }, 'score ', el('b', {}, Number(r.score).toFixed(3))),
          el('span', { class: 'chip' }, 'text ', el('b', {}, Number(f.text_cosine ?? 0).toFixed(2))),
          el('span', { class: 'chip' }, 'lexical ', el('b', {}, Number(f.lexical_bm25 ?? 0).toFixed(2))),
          el('span', { class: 'chip' }, 'geometry ', el('b', {}, Number(f.geometry_cosine ?? 0).toFixed(2))),
          f.unified_context !== undefined && f.unified_context !== null ? el('span', { class: 'chip chip-lav', title: 'Unified context: this memory’s own cosine blended with its surface memory’s score' }, 'unified ', el('b', {}, Number(f.unified_context).toFixed(2))) : null,
          f.surface_score !== undefined && f.surface_score !== null && r.tier !== 'surface' ? el('span', { class: 'chip', title: 'Score of the surface memory this belongs to' }, 'surface ', el('b', {}, Number(f.surface_score).toFixed(2))) : null,
          f.trigger_boost ? el('span', { class: 'chip' }, 'trigger ', el('b', {}, `+${Number(f.trigger_boost).toFixed(2)}`)) : null,
          f.superseded ? pill('stale', 'warn') : null,
          r.member_count ? el('span', { class: 'chip' }, el('b', {}, r.member_count), ' memories') : null),
        el('div', { class: 'faint small' }, r.provenance || r.memory_kind || ''));
    }
    function renderRecall(data) {
      recallBox.innerHTML = '';
      const results = data.results || [];
      const depth = data.depth_used || 'auto';
      const facts = data.knowledge_facts || [];
      if (facts.length) {
        recallBox.append(el('div', { class: 'recall-group' }, el('span', { class: 'recall-group-title' }, 'Knowledge relationships')));
        for (const fact of facts) {
          recallBox.append(el('div', { class: 'recall-item' },
            el('strong', {}, `${fact.subject_name} → ${fact.predicate.replaceAll('_', ' ')} → ${fact.object_name}`),
            fact.qualifier ? el('div', { class: 'small' }, fact.qualifier) : null,
            el('a', { class: 'small', href: `/memory-viewer#focus=${encodeURIComponent(fact.memory_id)}` },
              `${fact.source_title} · hop ${fact.hop}`)));
        }
      }
      const surfacesRead = (data.surfaces || []).length ? data.surfaces : results.filter((r) => r.tier === 'surface');
      recallBox.appendChild(el('div', { class: 'row small faint' },
        el('span', {}, `mode ${data.mode || 'hybrid'}`),
        data.weights ? el('span', {}, `· text ${Math.round(data.weights.text * 100)}% / geometry ${Math.round(data.weights.geometry * 100)}%`) : null,
        pill(`Deep dive: ${depth === 'deep' ? 'on' : 'off'}`, depth === 'deep' ? 'lav' : 'muted')));
      if (!results.length && !surfacesRead.length) { recallBox.appendChild(el('p', { class: 'faint small' }, 'No memories scored above zero for this prompt.')); return; }
      const max = Math.max(...results.map((r) => r.score || 0), ...surfacesRead.map((r) => r.score || 0), 0.0001);
      if (surfacesRead.length) {
        recallBox.appendChild(el('div', { class: 'recall-group' }, el('span', { class: 'recall-group-title' }, 'Surface memories read first'), el('span', { class: 'faint small' }, 'distilled core meanings')));
        for (const sm of surfacesRead) {
          const full = results.find((r) => r.id === sm.id) || { ...sm, tier: 'surface', factors: sm.factors || {} };
          recallBox.appendChild(recallItem({ ...full, tier: 'surface', member_count: sm.member_count ?? full.member_count }, max));
        }
      }
      const rest = results.filter((r) => r.tier !== 'surface' && !surfacesRead.some((sm) => sm.id === r.id));
      if (rest.length) {
        recallBox.appendChild(el('div', { class: 'recall-group' }, el('span', { class: 'recall-group-title' }, depth === 'deep' ? 'In-depth and durable memories (deep dive)' : 'In-depth and durable memories'), el('span', { class: 'faint small' }, 'full question and answer pairs behind the surfaces')));
        for (const r of rest) recallBox.appendChild(recallItem(r, max));
      }
    }

    async function send(text, continuationOf, resumeId = null, resumeWorkflow = false, files = [], practiceReply = null) {
      if (askState.controller) return;
      if (!askState.workDiscussion && !resumeId) {
        try {
          const suffix = askState.sessionId ? '?session_id=' + encodeURIComponent(askState.sessionId) : '';
          const header = await api('/chat/work' + suffix, {method:'POST'});
          askState.sessionId = header.session_id;
          askState.workDiscussion = true;
          history.replaceState(null, '', '#/ask?session=' + encodeURIComponent(header.session_id));
          persistSession();
          await refreshHeader(header);
          refreshWorkDiscussions();
        } catch(error) { toast(errorDetail(error).message,'danger'); return; }
      }
      stickToLatest = true;
      let userWrap;
      if (!continuationOf && !resumeId) {
        const at = new Date().toISOString();
        const attachments = files.map((file) => file.name);
        userWrap = addMessage('user', text, at, attachments).wrap;
        askState.transcript.push({ role: 'user', content: text, at, attachments, practice:practiceReply });
      }
      const empty = $('.hero-empty', messages); if (empty) empty.remove();
      const { wrap, bubble, metaRow } = addMessage('assistant', '', null);
      bubble.classList.add('streaming');
      const thoughts = el('details', { class: 'thought-panel', hidden: true }, el('summary', {}, el('span', { class: 'live' }), 'Thought stream'), el('pre'));
      const badges = el('div', { class: 'msg-badges' });
      wrap.insertBefore(thoughts, bubble); wrap.append(badges);
      const addActivity = workflowActivity(wrap);
      let full = '', thoughtText = '', raf = 0, finished = false, responseError, ownedRunId = resumeId;
      let phase = '';
      const paint = () => { raf = 0; rich.renderInto(bubble, full.split(/^```poda-(?:quiz|question|graph|plot|checklist)/m)[0].replace(/\[(?:source:\s*)?D\d{1,3}\]/ig, ''), { streaming: true }); scrollToLatest(); };
      const schedule = () => { if (!raf) raf = requestAnimationFrame(paint); };
      const setStatus = (text, live, elapsed = 0) => {
        if (!elapsed) phase = text;
        const time = elapsed ? ` · ${Math.floor(elapsed / 60)}m ${elapsed % 60}s elapsed` : '';
        statusLine.replaceChildren(...(live ? [el('span', { class: 'live' })] : []), el('span', {}, text + time));
      };
      const subscription = new AbortController();
      askState.controller = subscription;
      sendBtn.disabled = attachBtn.disabled = true; stopBtn.hidden = false;
      setStatus(files.length ? 'Uploading files locally…' : 'Contacting PODA…', true);
      const body = { message: text, mode: askState.mode, thinking_level: askState.thinking, use_memory: askState.useMemory, session_id: askState.sessionId, record_diagnostics:diagnosticToggle.checked };
      if (practiceReply) body.practice = practiceReply;
      if (continuationOf) body.continuation_of = continuationOf;
      if (resumeWorkflow) body.resume_workflow = true;
      try {
        if (!resumeId) {
          const form = files.length ? new FormData() : null;
          if (form) {
            form.set('prompt', JSON.stringify(body));
            for (const file of files) form.append('files', file, file.name);
          }
          const started = await api(form ? '/chat/runs/with-files' : '/chat/runs',
            { method: 'POST', body: form || body, signal: subscription.signal });
          if (files.length) { draftFiles.length = 0; drawDraftFiles(); }
          ownedRunId = started.run_id;
          if(askState.controller!==subscription) return;
          askState.runId = started.run_id;
          askState.sessionId = started.session_id || askState.sessionId;
          persistSession();
        } else {
          askState.runId = resumeId;
        }
        // This subscriber can reconnect while generation remains owned by the server.
        for await (const [event, data] of chatEvents(ownedRunId, subscription.signal)) {
          if(askState.controller!==subscription) break;
            switch (event) {
              case 'session':
                if (data.session_id) {
                  askState.sessionId = data.session_id;
                  askState.workDiscussion = Boolean(data.work_discussion);
                  askState.discussionMode = data.discussion_mode || '';
                  setWorkControls();
                  if (askState.workDiscussion) {
                    history.replaceState(null, '', '#/ask?session=' + encodeURIComponent(data.session_id));
                    if (!workHeader) refreshHeader();
                  }
                  persistSession();
                }
                break;
              case 'status': {
                const label = data.message==='native_computer_access' ? data.detail : chatPhase[data.message] || String(data.message || '').replaceAll('_', ' ');
                if(data.message==='native_computer_access') {
                  let notice=wrap.querySelector('.native-chat-notice');
                  if(!notice){notice=el('div',{class:'native-chat-notice',role:'status'});wrap.insertBefore(notice,bubble);}
                  notice.textContent='Computer Use · '+data.detail;
                  nativeActivity(data.detail);
                }
                addActivity([String(data.message || '').replaceAll('_', ' '), data.model, data.detail].filter(Boolean).join(' · '));
                if (data.message === 'cancelled') finished = true;
                const text = data.message === 'routing' ? `Preparing ${data.model}…` :
                  data.message === 'recalling' ? 'Recalling memories…' :
                  data.message === 'cancelled' ? 'Cancelled' : `${label}${data.model ? ' · ' + data.model : ''}`;
                setStatus(text, !finished);
                break;
              }
              case 'heartbeat': setStatus(phase || 'PODA is working', true, data.elapsed_seconds || 0); break;
              case 'reconnecting': setStatus('Reconnecting to your running task…', true); break;
              case 'archive_progress': setStatus(`Writing files for your ZIP · ${data.characters.toLocaleString()} characters generated`, true); break;
              case 'attachment_warning':
                wrap.insertBefore(el('p', { class: 'notice small chat-input-warning', role: 'status' }, data.message), bubble);
                break;
              case 'recall': addActivity(recallActivity(data.knowledge_facts?.length || 0, data.results?.length || 0, data.graph_ms)); renderRecall(data); badges.appendChild(pill(`${(data.surfaces || (data.results || []).filter((r) => r.tier === 'surface')).length ? `${(data.surfaces || (data.results || []).filter((r) => r.tier === 'surface')).length} surface · ` : ''}${(data.results || []).filter((r) => r.tier !== 'surface').length} memories recalled`, 'lav')); if (data.depth_used === 'deep') badges.appendChild(pill('deep dive', 'lav')); break;
              case 'brain_context': {
                const details = el('details', {class:'thought-panel'}, el('summary',{},`Brain context · ${data.event_ids?.length || 0} experiences`), el('pre',{class:'json'},JSON.stringify(data,null,2)));
                wrap.append(details); break;
              }
              case 'thought': thoughtText += data.token || ''; thoughts.hidden = false; $('pre', thoughts).textContent = thoughtText.slice(-6000); break;
              case 'token': full += data.token || ''; schedule(); break;
              case 'tool': {
                addActivity([data.name, data.outcome, data.verification].filter(Boolean).join(' · '));
                const ok = ['success', 'succeeded', 'verified'].includes(String(data.outcome || ''));
                if(String(data.name||'').startsWith('desktop_native_'))nativeActivity((data.outcome==='succeeded'&&['desktop_native_point','desktop_native_action'].includes(data.name)?'Dispatched · effect not yet verified':data.outcome||'')+' · '+(data.error||data.verification||data.args_summary||data.name));
                if (data.name === 'memory_dive') { badges.appendChild(el('span', { class: 'receipt-chip dive', title: data.args_summary || '' }, pill(ok ? 'read' : (data.outcome || 'ran'), ok ? 'lav' : 'danger'), el('span', {}, `Read in-depth memory: ${data.surface_title || data.args_summary || 'surface'}`), data.receipt_id ? el('span', { class: 'mono' }, `#${String(data.receipt_id).slice(0, 8)}`) : null)); break; }
                badges.appendChild(el('span', { class: 'receipt-chip', title: data.args_summary || '' }, pill(data.outcome || 'ran', ok ? 'ok' : data.outcome === 'failed' ? 'danger' : 'accent'), el('span', {}, data.name), (data.error||data.verification) ? el('span', { class: 'mono' }, data.error||data.verification) : null, data.receipt_id ? el('span', { class: 'mono' }, `#${String(data.receipt_id).slice(0, 8)}`) : null)); break;
              }
              case 'receipt': badges.appendChild(el('span', { class: 'receipt-chip' }, pill(data.outcome || 'receipt', data.outcome === 'success' ? 'ok' : 'accent'), el('span', {}, data.tool || 'action'), el('span', { class: 'mono' }, `#${String(data.id || data.receipt_id || '').slice(0, 8)}`))); break;
              case 'native_choices': {
                const chooser=el('div',{class:'proposal native-chat-proposal'},el('strong',{},'Select a '+data.app+' window'));
                for(const w of data.windows||[])chooser.append(el('button',{type:'button',class:'btn btn-sm',onclick:async()=>{
                  if(askState.controller){toast('Wait for the current response to finish first.','warn');return;}
                  chooser.remove();await send(data.objective+' [window: '+w.id+']');
                }},w.title+(w.width&&w.height?` · ${w.width}×${w.height}`:'')+(w.onscreen===false?' · Offscreen':'')+` · ${w.id}`));
                wrap.append(chooser);break;
              }
              case 'proposal':
                addActivity('Waiting for approval of ' + (data.steps || []).length + ' actions');
                if (!proposalCards.has(data.proposal_id)) renderProposal(wrap, data, addActivity);
                if (resumeWorkflow) proposalCards.get(continuationOf)?.querySelector('[data-resume-workflow]')?.remove();
                break;
              case 'done': {
                if (raf) { cancelAnimationFrame(raf); raf = 0; }
                addActivity('Response finished · ' + (data.model || 'PODA'));
                finished = true;
                const tps = data.eval_count && data.eval_duration_ms ? (data.eval_count / (data.eval_duration_ms / 1000)).toFixed(1) : null;
                metaRow.append(el('span', {}, fmtTime(new Date().toISOString())), pill(data.model || 'PODA', data.profile === 'gate' || data.profile === 'ledger' ? 'accent' : 'muted'), tps ? el('span', { class: 'mono' }, `${tps} tok/s`) : null);
                badges.prepend(pill(data.profile === 'gate' ? 'Action gate' : data.profile === 'ledger' ? 'Capability ledger' : `Model · ${data.profile || 'auto'}`, 'accent'));
                sessionBox.innerHTML = ''; sessionBox.appendChild(kv([['Model', data.model || ''], ['Profile', data.profile || ''], ['Output tokens', data.eval_count ?? 'n/a'], ['Speed', tps ? `${tps} tok/s` : 'n/a'], ['Prompt tokens', data.prompt_eval_count ?? 'n/a'], ['Speculation', data.speculation || 'off'], ['Session', askState.sessionId ? askState.sessionId.slice(0, 8) : 'new']]));
                setStatus(`Done · ${data.model || ''}`, false);
                if (typeof data.answer === 'string') full = data.answer;
                rich.renderInto(bubble, full);
                renderLearning(wrap, metaRow, {widgets:data.learning_widgets, sources:data.source_excerpts,
                  id:data.download?.message_id});
                if (!full && (data.learning_widgets?.length || data.source_excerpts?.length)) bubble.hidden = true;
                if (data.checklist_changed) {
                  checklistPanel.replaceChildren();
                  window.PODALearning?.checklist(askState.sessionId, checklistPanel);
                }
                if (data.diagram_image && data.download?.message_id) {
                  const imageStatus = el('span', { class: 'small muted', role: 'status' }, 'Preparing PNG…');
                  metaRow.append(imageStatus);
                  try {
                    const png = await rich.diagramPNG(data.diagram_image);
                    const form = new FormData(); form.append('file', png, 'diagram.png');
                    const saved = await api(`/chat/session/${encodeURIComponent(askState.sessionId)}/messages/${encodeURIComponent(data.download.message_id)}/diagram-image`, { method: 'POST', body: form });
                    data.download.sandbox_file = data.download.filename = saved.filename;
                    imageStatus.remove();
                    addDownload(metaRow, data.download, askState.sessionId);
                  } catch (error) { imageStatus.textContent = `Could not create PNG: ${error.message}`; addDownload(metaRow, data.download, askState.sessionId); }
                } else addDownload(metaRow, data.download, askState.sessionId);
                addTraceFeedback(metaRow,data.trace_id);
                addSpeak(metaRow,full);
                askState.transcript.push({ role: 'assistant', content: full, at: new Date().toISOString(), download: data.download, widgets:data.learning_widgets, sources:data.source_excerpts,
                  id:data.download?.message_id,traceId:data.trace_id,emittedThoughtText:thoughtText });
                break;
              }
              case 'error': responseError = data; setStatus('Error', false); finished = true; break;
              default: break;
            }
        }
        if (raf) cancelAnimationFrame(raf);
        if (full) rich.renderInto(bubble, full);
        if (responseError) {
          bubble.appendChild(el('div', { class: 'notice notice-danger chat-input-warning' },
            el('p', {}, responseError.message || 'PODA error'),
            responseError.code === 'model_setup_required'
              ? el('button', { class: 'btn btn-sm', type: 'button', onclick: () => navigate('system') }, 'Set up a chat model')
              : null));
        }
        if (!finished) setStatus('Stream ended', false);
      } catch (err) {
        if (err.name === 'AbortError') {
          if (full) rich.renderInto(bubble, full);
          else bubble.replaceChildren(el('p', { class: 'faint' }, 'Cancelled.'));
          setStatus('Cancelled', false);
        }
        else {
          if (err instanceof ApiError && err.status === 404) finished = true;
          if (full) rich.renderInto(bubble, full);
          if (files.length && !askState.runId && userWrap) {
            userWrap.remove();
            askState.transcript.pop();
            if (!textarea.value) textarea.value = text;
          }
          bubble.appendChild(errorNode(err)); setStatus('Failed', false);
        }
      } finally {
        if (raf) cancelAnimationFrame(raf);
        bubble.classList.remove('streaming'); if (askState.controller === subscription) askState.controller = null; sendBtn.disabled = attachBtn.disabled = false; stopBtn.hidden = true; scrollToLatest();
        if (finished && askState.controller === null && view.contains(messages) && askState.runId === ownedRunId) {
          askState.runId = null; persistSession(); refreshWorkDiscussions();
          if (workHeader?.title === 'New work discussion') refreshHeader();
        }
        if (!thoughtText) thoughts.remove(); else $('.live', thoughts)?.remove();
      }
    }

    function renderProposal(wrap, data, addActivity = () => {}) {
      const status = data.status || 'pending';
      const nativeStep=(data.steps||[]).find(step=>step.tool.startsWith('desktop_native_'));
      const nativeAccess=['desktop_native_connect','desktop_native_launch','desktop_native_launch_script'].includes(nativeStep?.tool);
      const card = el('div', { class: 'proposal'+(nativeStep?' native-chat-proposal':''), role: 'group', 'aria-label': nativeStep?'Local computer use approval':'Workflow proposal' },
        el('div', { class: 'row-between' }, el('strong', {}, status === 'pending' ? (nativeAccess?'PODA requests application access':nativeStep?'PODA requests a local action':'PODA proposes these actions') : 'Workflow checkpoint'),
          pill(status === 'pending' ? 'needs approval' : status==='executed'&&nativeStep ? (nativeAccess?'access approved':'action dispatched') : status, status === 'executed'&&!nativeStep ? 'ok' : 'lav')),
        data.rationale ? el('p', { class: 'small muted' }, data.rationale) : null,
        el('ol', {}, ...(data.steps || []).map((step) =>
          el('li', {}, step.summary || step.tool, ' ', step.requires_confirmation ? pill('confirm', 'warn') : null))),
        ...(data.receipts || []).map((receipt) =>
          el('span', { class: 'receipt-chip', title: receipt.verification || '' },
            pill(receipt.outcome, receipt.outcome === 'succeeded' ? 'ok' : 'warn'), receipt.tool,
            el('span', { class: 'mono' }, '#' + receipt.id.slice(0, 8)))),
        ...(data.receipts || []).flatMap((receipt) => {
          const link = sandboxReceiptLink(receipt);
          return link ? [rich.attachmentPreview(link.download), link] : [];
        }));
      const proposalUrl = '/agent/proposals/' + encodeURIComponent(data.proposal_id);
      const autoOk=el('input',{type:'checkbox'});
      const foregroundOk=el('input',{type:'checkbox'});
      const continueOk=el('input',{type:'checkbox',checked:true});
      const localApproval=el('select',{class:'input'},el('option',{value:'once'},'Approve once'),el('option',{value:'15m'},'Remember same operation and folders for 15 minutes'),el('option',{value:'chat'},'Remember same operation and folders for this chat until revoked'));
      if (status === 'pending') {
        if(nativeStep){
          const args=nativeStep.args||{};
          card.append(el('p',{class:'small muted'},nativeAccess?'Approval allows this exact application operation only. A window session lasts 15 minutes and is bound to this chat; authorizing another window replaces the previous scope. Other apps may independently sync data.':'Review the exact operation. Background capture and input do not request focus. Foreground input requires separate approval. No screenshot is sent outside PODA.'));
          if(nativeStep.tool==='desktop_native_action'&&args.action_name==='set_text')card.append(el('pre',{},args.text||''));
          if(nativeStep.tool==='desktop_native_point'&&args.gesture==='type')card.append(el('pre',{},args.text||''));
          if(nativeStep.tool==='desktop_native_point'&&args.gesture==='key')card.append(el('p',{class:'small'},'Key: '+(args.key||'')));
          if(nativeStep.tool==='desktop_native_point'){
            const preview=el('div',{class:'native-point-preview'},el('p',{class:'small muted'},'Loading the exact local preview…'));
            card.append(preview);
            api('/computer-use/sessions/'+encodeURIComponent(args.scope)+'/preview/'+encodeURIComponent(args.visual_id)).then(shot=>{
              const image=el('img',{src:'data:image/png;base64,'+shot.image,alt:'Window at time of proposed action'});
              const mark=el('span',{class:'native-point-marker',style:{left:(args.x*100)+'%',top:(args.y*100)+'%'},title:args.reason||'Proposed click'});
              const end=args.gesture==='drag'?el('span',{class:'native-point-marker native-end-marker',style:{left:(args.x2*100)+'%',top:(args.y2*100)+'%'},title:'Drag destination'}):null;
              preview.replaceChildren(el('div',{class:'native-point-frame'},image,mark,end),el('p',{class:'small muted'},(args.gesture||'click').replaceAll('_',' ')+' · '+(args.reason||'')+(args.gesture==='scroll'?' · '+args.delta+' lines':'')));
              approve.disabled=false;
            }).catch(()=>{preview.textContent='Preview expired. Reject and request a fresh observation.';approve.disabled=true;});
          }
        }
        const approve = el('button', { class: 'btn btn-primary btn-sm',disabled:nativeStep?.tool==='desktop_native_point' }, nativeAccess?'Allow access and continue':nativeStep?'Approve local action':'Approve and run');
        const reject = el('button', { class: 'btn btn-ghost btn-sm' }, 'Reject');
        if(nativeStep && !['desktop_native_launch','desktop_native_launch_script'].includes(nativeStep.tool) && nativeStep.args?.mode!=='observe')card.append(el('label',{class:'check'},autoOk,'Auto-OK routine actions for this chat and authorized window (15 min idle expiry). Risky or ambiguous actions still require review. Delegated graphical control may not work in every app.'));
        if(nativeStep?.tool==='desktop_native_point'&&nativeStep.foreground_required)card.append(el('label',{class:'check'},foregroundOk,'Allow foreground input for this one recovery action only (may interrupt your current app).'));
        if(!nativeStep&&(data.steps||[]).length===1&&['fs_move','fs_trash'].includes(data.steps[0].tool))card.append(el('label',{class:'field'},el('span',{class:'label'},'Approval duration (Broad local access only)'),localApproval));
        if(!nativeStep)card.append(el('label',{class:'check'},continueOk,'Continue the original task after this approved checkpoint. Further protected actions still require approval.'));
        async function decide(approved) {
          if(approved&&nativeStep?.foreground_required&&!foregroundOk.checked){toast('Explicitly allow foreground input for this retry, or reject.','warn');return;}
          if(askState.controller){toast('Wait for the current response to finish first.','warn');return;}
          const sessionId = askState.sessionId;
          approve.disabled = reject.disabled = true;
          if(nativeStep&&approved) {
            approve.textContent=nativeAccess?'Accessing authorized application…':'Executing approved local action…';
          }
          try {
            const result = await api(proposalUrl + (approved ? '/approve?auto_ok='+Boolean(nativeStep&&autoOk.checked)+'&foreground='+Boolean(nativeStep&&foregroundOk.checked)+'&local_approval='+encodeURIComponent(localApproval.value) : '/reject'), { method: 'POST' });
            if(result.delegation_granted)nativeActivity('Auto-OK enabled for this chat and window.');
            if(nativeStep && approved && autoOk.checked && !result.delegation_granted)nativeActivity('Auto-OK not granted; supervised approval remains active.');
            const nextStatus = result.proposal?.status || result.status;
            addActivity('Proposal · ' + nextStatus);
            renderProposal(wrap, { ...data, status: nextStatus, receipts: result.receipts || [] }, addActivity);
            if (approved && cardSessionIsOpen(sessionId) && ['executed', 'failed'].includes(nextStatus)) {
              if((nativeStep||continueOk.checked) && (nextStatus==='executed'||(nativeStep&&result.recoverable_preflight))) {
                await send('Continue the original request.',data.proposal_id,null,true);
              } else {
                await send('Report the outcome using the receipts.', data.proposal_id);
              }
            }
          } catch (err) {
            card.append(errorNode(err));
            approve.disabled = reject.disabled = false;
          }
        }
        approve.onclick = () => decide(true);
        reject.onclick = () => decide(false);
        card.append(el('div', { class: 'row' }, approve, reject));
        if(nativeStep)card.append(el('button',{class:'btn btn-ghost btn-sm',type:'button',onclick:async()=>{
          try{
            await api('/computer-use/stop-all',{method:'POST'});
            approve.disabled=true;reject.disabled=true;
            try{await api(proposalUrl+'/reject',{method:'POST'});renderProposal(wrap,{...data,status:'rejected'},addActivity);}catch{}
            toast('Computer Use stopped.','ok');refreshMasterApproval();
          }catch(e){toast(errorDetail(e).message,'danger');}
        }},'Stop Computer Use'));
      } else if (['executed', 'failed'].includes(status) && !data.has_followup) {
        const next = el('button', { class: 'btn btn-sm', type: 'button', 'data-resume-workflow': '1' }, 'Continue original workflow');
        next.onclick = async () => {
          if (askState.controller) { toast('Wait for the current response to finish first.', 'warn'); return; }
          next.disabled = true;
          try { await send('Continue the original request.', data.proposal_id, null, true); }
          finally { next.disabled = false; }
        };
        card.append(next);
      } else if (status === 'interrupted') {
        card.append(el('p', { class: 'small muted' }, 'Execution stopped before verification finished. Check the target and recorded receipts before requesting another action.'));
      } else if (status === 'running') {
        card.append(el('button', { class: 'btn btn-sm', type: 'button', onclick: renderRoute }, 'Refresh checkpoint'));
      }
      const existing = proposalCards.get(data.proposal_id);
      if (existing) existing.replaceWith(card);
      else wrap.append(card);
      proposalCards.set(data.proposal_id, card);
    }

    function cardSessionIsOpen(sessionId) {
      return sessionId === askState.sessionId && view.contains(messages);
    }

    composer.addEventListener('submit', (event) => {
      event.preventDefault();
      if (askState.controller) return;
      const text = textarea.value.trim() || (draftFiles.length ? 'Review the attached files.' : '');
      if (!text) return;
      slashMenu?.reset();
      textarea.value = '';
      textarea.style.height = 'auto';
      send(text, null, null, false, [...draftFiles]);
    });
    stopBtn.addEventListener('click', async () => {
      if (!askState.runId) { askState.controller?.abort(); return; }
      try { await api('/chat/runs/' + encodeURIComponent(askState.runId) + '/cancel', { method: 'POST' }); }
      catch (err) { toast(errorDetail(err).message, 'danger'); }
    });
    if (askState.runId) send('', null, askState.runId);
    textarea.focus();
    return { teardown: () => { const subscriber = askState.controller; askState.controller = null; subscriber?.abort(); } }; // Detaches the viewer, not llama.cpp.
  });

  // =====================================================================
  // PERSONALIZE / IMPORT LLM HISTORY
  // =====================================================================
  route('personalize', async ({ view, inspector, setTitle, setInspectorTitle }) => {
    setTitle('Personalize'); setInspectorTitle('Import privacy');
    $('#viewCrumb').textContent = 'Memory and work preferences';

    const fileInput = el('input', { class: 'input', type: 'file', accept: '.zip,.json,application/zip,application/json', 'aria-label': 'ChatGPT or Claude export' });
    const profileToggle = el('input', { type: 'checkbox', checked: true });
    const importBtn = el('button', { class: 'btn btn-primary', type: 'button' }, 'Import into PODA');
    let importController = null;
    const cancelImportBtn = el('button', { class: 'btn', type: 'button', disabled: true,
      onclick: () => importController?.abort() }, 'Cancel import');
    const resultBox = el('div', { class: 'stack-sm' });
    const historyBox = el('div', { class: 'stack-sm' });

    const refreshHistory = async () => {
      historyBox.innerHTML = '';
      try {
        const r = await api('/imports/history');
        const items = r.imports || [];
        if (!items.length) { historyBox.appendChild(el('p', { class: 'faint small' }, 'No LLM archives imported yet.')); return; }
        const table = el('table', { class: 'table' }, el('thead', {}, el('tr', {}, ...['Provider','Archive','Conversations','Memories','Imported'].map((h) => el('th', {}, h)))));
        const body = el('tbody');
        for (const item of items) body.appendChild(el('tr', {}, el('td', {}, item.provider || ''), el('td', {}, item.source_filename || ''), el('td', {}, String(item.conversation_count || 0)), el('td', {}, String(item.memory_count || 0)), el('td', {}, fmtTime(item.created_at))));
        table.appendChild(body); historyBox.appendChild(table);
      } catch (err) { historyBox.appendChild(errorNode(err)); }
    };

    importBtn.onclick = async () => {
      const file = fileInput.files?.[0];
      if (!file) { toast('Choose a ChatGPT or Claude ZIP or JSON export first.', 'danger'); return; }
      if (file.size > 10_000_000_000) { toast('Exports can be up to 10 GB.', 'danger'); return; }
      if (!(await confirmDialog({ title: 'Import this private conversation archive?', body: 'PODA will add these conversations and saved memories to your Single Brain timeline and graph. Processing stays on this computer.', confirmLabel: 'Import locally' }))) return;
      importController = new AbortController();
      cancelImportBtn.disabled = false;
      importBtn.disabled = true; importBtn.textContent = 'IMPORTING…'; resultBox.innerHTML = '';
      const params = new URLSearchParams({ filename: file.name, apply_profile: String(profileToggle.checked) });
      try {
        const res = await fetch('/imports/llm-export?' + params, { method: 'POST', body: file, credentials: 'same-origin', cache: 'no-store', signal: importController.signal });
        const text = await res.text(); let data = null; try { data = text ? JSON.parse(text) : {}; } catch { data = { detail: text }; }
        if (!res.ok) throw new ApiError(res.status, data?.detail ?? data);
        if (data.status === 'already_imported') {
          resultBox.appendChild(el('div', { class: 'notice notice-warn' }, `This exact archive was already imported. Existing import: ${data.conversations || 0} conversations, ${data.memories || 0} memories.`));
        } else {
          resultBox.appendChild(el('div', { class: 'notice notice-ok' }, `Processed ${data.conversations} conversations. Added ${data.memories} Brain memories, updated ${data.details.updated} existing messages, and skipped ${data.details.duplicates} duplicates.`));
          if (data.details.conflicting_versions) resultBox.appendChild(el('div', { class: 'notice notice-warn' }, `${data.details.conflicting_versions} conflicting revisions had no newer verified timestamp. Existing versions were kept.`));
          if (data.profile?.summary) resultBox.appendChild(section('Personalization learned', data.profile.source || '', el('p', {}, data.profile.summary), el('p', { class: 'faint small' }, 'This derived profile is visible in the Brain and is supplied to PODA as fallible personalization context.')));
          resultBox.appendChild(el('div', { class: 'row' }, el('button', { class: 'btn', onclick: () => window.location.assign('/memory-viewer') }, 'Open Brain')));
          toast('LLM history imported locally', 'ok');
        }
        await refreshHistory();
      } catch (err) {
        if (err.name === 'AbortError') resultBox.appendChild(el('div', { class: 'notice notice-warn' }, 'Cancellation requested. Check import history to confirm whether the transaction committed before cancellation.'));
        else resultBox.appendChild(errorNode(err));
      }
      finally { importController = null; cancelImportBtn.disabled = true; importBtn.disabled = false; importBtn.textContent = 'Import into PODA'; }
    };

    view.appendChild(el('div', { class: 'screen stack' },
      section('Import your main AI data export', 'ChatGPT · Claude',
        el('div', { class: 'import-hero' },
          el('div', {}, el('h3', {}, 'Turn old AI conversations into your PODA Brain'), el('p', { class: 'muted' }, 'Choose a ZIP or JSON export up to 10 GB. Conversations and saved memories appear in your Brain with their original sources.')),
          el('div', { class: 'field' }, el('label', { class: 'label' }, 'Data export (ZIP or JSON)'), fileInput),
          el('label', { class: 'check' }, profileToggle, 'Use user-authored history to personalize workflow and response style'),
          el('div', { class: 'row' }, importBtn, cancelImportBtn))),
      resultBox,
      section('Import history', 'local metadata only', historyBox)));

    inspector.append(
      el('div', { class: 'notice notice-ok' }, 'Local processing only. Temporary upload storage is released after processing.'),
      el('div', { class: 'stack-sm' }, el('h3', {}, 'What becomes memory'),
        el('p', { class: 'small muted' }, 'Each retained turn becomes a chronological experience and a visible graph memory. Assistant text remains contextual rather than authoritative. Imported profile claims are derived only from user-authored messages.')),
      el('div', { class: 'stack-sm' }, el('h3', {}, 'Supported exports'),
        el('p', { class: 'small muted' }, 'ChatGPT and Claude conversation JSON, exported saved-memory text, and ZIPs containing them. Binary attachments are skipped.')));
    await refreshHistory();
    const maintenanceBox = el('div',{class:'stack-sm'});
    view.querySelector('.screen')?.append(section('Memory freshness','Brain maintenance',maintenanceBox));
    async function refreshMaintenance(){
      await load(maintenanceBox,async()=>{
        const state=await api('/memory/surfaces/status');
        const toggle=el('input',{type:'checkbox',checked:state.enabled});
        toggle.onchange=async()=>{try{await api('/memory/surfaces/maintenance',{method:'PUT',body:{enabled:toggle.checked}});await refreshMaintenance();}catch(e){toast(errorDetail(e).message,'danger');}};
        const refresh=el('button',{class:'btn btn-sm',type:'button',onclick:async()=>{refresh.disabled=true;try{const result=await api('/memory/surfaces/maintenance',{method:'POST'});toast('Memory maintenance: '+result.state,'ok');}catch(e){toast(errorDetail(e).message,'danger');}finally{await refreshMaintenance();}}},'Refresh one stale memory now');
        return el('div',{class:'stack-sm'},el('label',{class:'check'},toggle,'Refresh stale surface memories automatically during idle time'),kv([['Stale surfaces',String(state.stale)],['Total surfaces',String(state.surfaces)],['Last attempt',state.last_attempt?fmtTime(state.last_attempt):'Not run yet'],['Latest result',state.last_result?.state||'-']]),refresh,el('p',{class:'small muted'},'Uses the local model in bounded batches, preserves user-edited surfaces and source exchanges, and does not run a full graph rebuild.'));
      });
    }
    refreshMaintenance();
    if (window.PODAPace?.mount) await window.PODAPace.mount(view, inspector);
  });

  // =====================================================================
  // PLAN
  // =====================================================================
  route('plan', async ({ view, inspector, setTitle, setInspectorTitle }) => {
    setTitle('Plan'); setInspectorTitle('How ranking works'); $('#viewCrumb').textContent = 'Explainable priorities';
    inspector.append(el('p', { class: 'small muted' }, 'Scores combine deadline pressure, importance, effort, estimated completion time, and progress. They are recommendations with a rationale, not objective truth. Nothing is scheduled or changed automatically.'),
      el('p', { class: 'small faint' }, 'Live Notion data joins the ranking only after read access is verified. Email-derived deadlines stay unconfirmed until you accept them.'));
    const rankBox = el('div', { class: 'stack-sm' });
    const tableBox = el('div');
    const form = el('form', { class: 'stack-sm' });
    const f = (name, label, type = 'text', extra = {}) => { const input = el('input', { class: 'input', name, type, ...extra }); return el('div', { class: 'field' }, el('label', { class: 'label', for: `p-${name}` }, label), Object.assign(input, { id: `p-${name}` })); };
    form.append(f('name', 'Project name', 'text', { required: true, placeholder: 'e.g. Thesis draft' }),
      el('div', { class: 'grid-3' }, f('importance', 'Importance (1-10)', 'number', { min: 1, max: 10, value: 5 }), f('difficulty', 'Difficulty (1-10)', 'number', { min: 1, max: 10, value: 5 }), f('hours_remaining', 'Hours remaining', 'number', { min: 0, step: 0.5, value: 5 })),
      el('div', { class: 'grid-2' }, f('deadline', 'Deadline', 'date'), f('progress', 'Progress %', 'number', { min: 0, max: 100, value: 0 })),
      el('div', { class: 'field' }, el('label', { class: 'label', for: 'p-notes' }, 'Notes'), el('textarea', { class: 'input', name: 'notes', id: 'p-notes', rows: 2 })),
      el('div', { class: 'row' }, el('button', { class: 'btn btn-primary', type: 'submit' }, 'Add project')));
    const modeInput = form.elements.mode;
    const expiry = form.elements.ttl_minutes;
    const syncGrantMode = () => {
      expiry.closest('.field').hidden = modeInput.value !== 'temp';
      form.elements.allow_execute.disabled = modeInput.value === 'read';
      if (modeInput.value === 'read') form.elements.allow_execute.checked = false;
    };
    modeInput.addEventListener('change', syncGrantMode);
    syncGrantMode();
    form.addEventListener('submit', async (e) => {
      e.preventDefault(); const fd = new FormData(form);
      try {
        await api('/projects', { method: 'POST', body: { name: fd.get('name'), importance: +fd.get('importance'), difficulty: +fd.get('difficulty'), hours_remaining: +fd.get('hours_remaining'), deadline: fd.get('deadline') || null, progress: +fd.get('progress'), notes: fd.get('notes') || '' } });
        form.reset(); toast('Project added', 'ok'); refresh();
      } catch (err) { toast(errorDetail(err).message, 'danger'); }
    });
    view.appendChild(el('div', { class: 'screen grid-main-side' }, el('div', { class: 'stack' }, section('Recommended order', 'ranked by the local planner', rankBox), section('Projects', null, tableBox)), section('Add a project', null, form)));

    async function refresh() {
      await Promise.all([
        load(rankBox, async () => {
          const r = await api('/projects/prioritize'); const ranked = r.ranked || [];
          if (!ranked.length) return emptyState('No projects yet', 'Add a project to see an explainable ranking.');
          return el('div', { class: 'stack-sm' }, ...ranked.map((p) => el('div', { class: `rank-item ${p.rank === 1 ? 'top' : ''}` }, el('div', { class: 'rank-n' }, `#${p.rank}`),
            el('div', { class: 'stack-sm' },
              el('div', { class: 'row-between' }, el('strong', {}, p.name), el('div', { class: 'row' }, pill(p.recommendation, p.rank === 1 ? 'accent' : 'muted'), el('span', { class: 'chip' }, 'score ', el('b', {}, p.score)))),
              el('div', { class: 'small muted' }, p.rationale),
              el('div', { class: 'row small faint' }, el('span', {}, `~${p.estimated_duration_hours}h`), p.days_left !== null && p.days_left !== undefined ? el('span', {}, `· ${p.days_left} days left`) : null, el('span', {}, `· ${p.data_source}`)),
              el('div', { class: 'row', style: { alignItems: 'center' } }, el('span', { class: 'faint small' }, 'confidence'), el('div', { class: 'meter', style: { flex: '1', maxWidth: '180px', '--w': `${Math.round((p.confidence || 0) * 100)}%` } }, el('i')), el('span', { class: 'mono small' }, `${Math.round((p.confidence || 0) * 100)}%`))))));
        }),
        load(tableBox, async () => {
          const r = await api('/projects'); const projects = r.projects || [];
          if (!projects.length) return emptyState('No project records', 'Projects are stored locally in the encrypted database.');
          const table = el('table', { class: 'table' }, el('thead', {}, el('tr', {}, ...['Name', 'Imp', 'Diff', 'Hours', 'Deadline', 'Progress', ''].map((h) => el('th', {}, h)))));
          const body = el('tbody');
          for (const p of projects) {
            body.appendChild(el('tr', {}, el('td', {}, el('strong', {}, p.name), p.notes ? el('div', { class: 'faint small' }, p.notes) : null), el('td', { class: 'num' }, p.importance), el('td', { class: 'num' }, p.difficulty), el('td', { class: 'num' }, p.hours_remaining), el('td', {}, p.deadline || el('span', { class: 'faint' }, 'none')), el('td', { class: 'num' }, `${p.progress}%`),
              el('td', {}, el('div', { class: 'row' },
                el('button', { class: 'btn btn-sm btn-ghost', onclick: async () => { const v = await promptDialog({ title: 'Update progress', label: `Progress % for ${p.name}`, value: String(p.progress) }); if (v === null) return; try { await api(`/projects/${p.id}`, { method: 'PUT', body: { ...p, progress: Math.max(0, Math.min(100, +v || 0)) } }); refresh(); } catch (err) { toast(errorDetail(err).message, 'danger'); } } }, 'Edit'),
                el('button', { class: 'btn btn-sm btn-ghost', onclick: async () => { if (!(await confirmDialog({ title: `Delete ${p.name}?`, body: 'This removes the local project record.', confirmLabel: 'Delete', danger: true }))) return; await api(`/projects/${p.id}`, { method: 'DELETE' }); refresh(); } }, 'Delete')))));
          }
          table.appendChild(body); return table;
        }),
      ]);
    }
    refresh();
  });

  // =====================================================================
  // NOTION
  // =====================================================================
  route('notion', async ({ view, inspector, setTitle, setInspectorTitle }) => {
    setTitle('Calendar'); setInspectorTitle('Calendar details'); $('#viewCrumb').textContent = 'Synced with Notion';
    const providerState = await api('/calendar/status');
    if (!view.isConnected) return;
    const selectedProvider = providerState.config.provider;
    const providerUI = window.PODACalendar.setup(providerState);
    $('#viewCrumb').textContent = ({notion:'Synced with Notion',local:'Stored on this computer',google:'Synced with Google Calendar'})[selectedProvider];
    const statusHead = el('div', { class: 'stack-sm' });
    const stepsBar = el('div', { class: 'steps' });
    const tokenBox = el('div', { class: 'stack-sm' });
    const sourceBox = el('div', { class: 'stack-sm' });
    const schemaBox = el('div', { class: 'stack-sm' });
    const writeBox = el('div', { class: 'stack-sm' });
    const mapperBox = el('div', { class: 'stack-sm' });
    const previewBox = el('div', { class: 'stack-sm' });
    const rowsBox = el('div', { class: 'stack-sm' });
    const calendarBox = el('div', { class: 'stack-sm' });
    const calDetail = el('div', { class: 'stack-sm' });
    inspector.append(statusHead, el('div', { class: 'divider' }), el('div', { class: 'stack-sm' }, el('h3', {}, 'Selected calendar entry'), calDetail));
    calDetail.appendChild(el('p', { class: 'faint small' }, 'Click an entry in the calendar to see its properties here.'));
    const connection = el('details', { class: 'disclosure card', open: true },
      el('summary', {}, 'Connect or manage Notion'),
      el('div', { class: 'stack disclosure-body' },
        el('p', { class: 'muted' }, 'In Notion, open the original database and share it with your PODA integration under Connections.'),
        stepsBar,
        el('div', { class: 'grid-2' }, section('1. Add an integration token', null, tokenBox),
          section('2. Pick the calendar database', null, sourceBox)),
        el('div', { class: 'grid-2' }, section('3. Check database fields', null, schemaBox),
          section('4. Verify calendar changes', null, writeBox)),
        section('Match your calendar fields', null, mapperBox, previewBox)));
    const liveRows = el('details', { class: 'disclosure card dev-only', ontoggle: () => { if (liveRows.open) drawRows(); } },
      el('summary', {}, 'Live Notion rows'), el('div', { class: 'disclosure-body' }, rowsBox));
    view.appendChild(el('div', { class: 'screen stack' },
      providerUI.element, section('Calendar', null, calendarBox), selectedProvider==='notion'?providerUI.defaults:null, connection, liveRows));
    connection.hidden = selectedProvider!=='notion'; liveRows.hidden = selectedProvider!=='notion';

    let status = null;
    function drawSteps(st) {
      const tokenOk = !!(st?.token_present ?? st?.capability?.token_storage);
      const connected = (st?.status || st?.capability?.status) === 'CONNECTED' || (st?.status || st?.capability?.status) === 'DEGRADED';
      const writeOk = !!(st?.capability?.can_insert_content && st?.capability?.can_update_content);
      const mapOk = !!(st?.capability?.mapping_active || st?.mapping);
      const steps = [['Token', tokenOk], ['Source', connected], ['Write test', writeOk], ['Mapping', mapOk]];
      stepsBar.innerHTML = '';
      let activeSet = false;
      steps.forEach(([t, done], i) => { const active = !done && !activeSet; if (active) activeSet = true; stepsBar.appendChild(el('div', { class: `step ${done ? 'done' : ''} ${active ? 'active' : ''}` }, el('span', { class: 'n' }, done ? 'done' : `step ${i + 1}`), el('span', { class: 't' }, t))); });
    }
    async function refreshStatus(verify = false) {
      if(selectedProvider!=='notion'){status={capability:providerState.capability};statusHead.replaceChildren(el('strong',{},providerState.capability.database_title));drawCalendar();return;}
      try { status = await api(`/notion/status${verify ? '?verify=true' : ''}`); }
      catch (err) { status = { error: err }; }
      const cap = status?.capability || {};
      const st = status?.status || cap.status || 'DISCONNECTED';
      statusHead.innerHTML = '';
      statusHead.append(el('div', { class: 'row' }, statusPill(st), cap.workspace_name ? pill(cap.workspace_name, 'muted') : null),
        el('p', { class: 'small muted' }, status?.status_detail || cap.status_detail || (status?.error ? errorDetail(status.error).message : 'No Notion database is connected.')),
        kv([['Database', cap.database_title || cap.database_id], ['Data source', cap.data_source_name || cap.data_source_id], ['Read', yesNo(cap.can_read_content)], ['Insert', yesNo(cap.can_insert_content)], ['Update', yesNo(cap.can_update_content)], ['Mapping', yesNo(cap.mapping_active)], ['API version', cap.api_version], ['Last verified', fmtTime(status?.last_verified_at || status?.config?.last_verified_at)]]),
        el('div', { class: 'row' }, el('button', { class: 'btn btn-sm', onclick: () => refreshStatus(true) }, 'Verify now'), el('button', { class: 'btn btn-sm btn-danger', onclick: disconnect }, 'Disconnect')));
      providerUI.drawDefaults();
      drawSteps(status);
      drawCalendar(); drawToken(); drawSource(); drawSchema(); drawWrite(); drawMapper();
      connection.open = !status?.capability?.connected;
      if (liveRows.open) drawRows();
    }
    async function disconnect() {
      if (!(await confirmDialog({ title: 'Disconnect Notion?', body: 'The stored token is deleted from the operating system credential store and PODA loses all Notion capabilities immediately.', confirmLabel: 'Disconnect', danger: true }))) return;
      try { await api('/notion/disconnect', { method: 'POST' }); toast('Notion disconnected and token revoked', 'ok'); refreshStatus(); } catch (err) { toast(errorDetail(err).message, 'danger'); }
    }

    // ----- Calendar (month / week / agenda) over GET /notion/calendar -----
    const calState = (() => { try { return JSON.parse(sessionStorage.getItem('poda_notion_cal') || '{}'); } catch { return {}; } })();
    calState.view = calState.view || 'month';
    calState.cursor = calState.cursor ? new Date(calState.cursor) : new Date();
    const requestedDay = new URLSearchParams(location.hash.split('?')[1] || '').get('day');
    if (requestedDay && /^\d{4}-\d{2}-\d{2}$/.test(requestedDay)) {
      const day = new Date(requestedDay + 'T00:00:00');
      if (Number.isFinite(day.getTime())) { calState.cursor = day; calState.view = 'agenda'; }
    }
    const dayKey = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
    const startOfWeek = (d) => { const x = new Date(d); x.setHours(0, 0, 0, 0); x.setDate(x.getDate() - x.getDay()); return x; };
    const parseWhen = (iso) => { if (!iso) return null; if (!String(iso).includes('T')) { const [y, m, d] = String(iso).split('-').map(Number); return new Date(y, m - 1, d); } return new Date(iso); };
    const fmtClock = (d) => d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
    const typeClass = (() => { const seen = new Map(); return (t) => { const key = String(t || 'untyped'); if (!seen.has(key)) seen.set(key, seen.size % 8); return `t${seen.get(key)}`; }; })();
    function calRange() {
      const c = calState.cursor;
      if (calState.view === 'week') { const s = startOfWeek(c); return { start: s, end: addDays(s, 6), label: `${s.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })} – ${addDays(s, 6).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })}` }; }
      if (calState.view === 'agenda') { const s = new Date(c); s.setHours(0, 0, 0, 0); return { start: s, end: addDays(s, 13), label: `${s.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })} – ${addDays(s, 13).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })}` }; }
      const first = new Date(c.getFullYear(), c.getMonth(), 1); const last = new Date(c.getFullYear(), c.getMonth() + 1, 0);
      return { start: startOfWeek(first), end: addDays(startOfWeek(last), 6), label: c.toLocaleDateString(undefined, { month: 'long', year: 'numeric' }), month: c.getMonth() };
    }
    function showEvent(ev) {
      showDetails(true);
      calDetail.innerHTML = '';
      const s = parseWhen(ev.start); const e = parseWhen(ev.end);
      const when = ev.all_day ? `${s.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })}${e && dayKey(e) !== dayKey(s) ? ` → ${e.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })}` : ''} · all day`
        : `${s.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })} · ${fmtClock(s)}${e ? ` – ${fmtClock(e)}` : ''}`;
      calDetail.append(el('div', { class: 'row' }, el('strong', {}, ev.title), ev.type ? el('span', { class: `cal-type ${typeClass(ev.type)}` }, ev.type) : null),
        kv([['When', when], ['Status', ev.status], ['Kind', ev.task_kind || ev.event_kind], ['Commitment', ev.commitment], ['Area', (ev.area || []).join(', ')], ['Source', ev.source], ['Notes', ev.notes], ['Edited', fmtTime(ev.last_edited_time)]]),
        el('div', { class: 'row' }, ev.url ? el('a', { class: 'btn btn-sm', href: ev.url, target: '_blank', rel: 'noopener' }, selectedProvider==='google'?'Open in Google Calendar':'Open in Notion') : null, ev.source_url ? el('a', { class: 'btn btn-sm btn-ghost', href: ev.source_url, target: '_blank', rel: 'noopener' }, 'Open source') : null));
      if (ev.project_task_id) calDetail.append(el('a', {class:'btn', href:'#/projects?project='+encodeURIComponent(ev.project_id)+'&task='+encodeURIComponent(ev.project_task_id)}, 'Open project task'));
      else if(status?.capability?.can_update_content)calDetail.append(window.PODACalendar.editor(ev,selectedProvider,drawCalendar,window.podaCalendarFields||{}));
      calDetail.append(el('details', { class: 'dev-only disclosure' }, el('summary', {}, 'Raw calendar entry'), jsonBox(ev)));
      const options = (window.podaCalendarFields?.commitment_options || []);
      if (selectedProvider==='notion' && !ev.is_deadline && ev.page_id && options.length) {
        const selection = el('select', { class: 'input', 'aria-label': 'Commitment level' },
          el('option', { value: '' }, 'Not set'),
          ...options.map(v => el('option', { value: v, selected: v === ev.commitment }, v)));
        selection.value = ev.commitment || '';
        const save = el('button', { class: 'btn btn-primary btn-sm', type: 'button', onclick: async () => {
          save.disabled = true;
          try {
            const result = await api('/notion/calendar/' + encodeURIComponent(ev.page_id) + '/commitment',
              { method: 'POST', body: { commitment: selection.value || null,
                expected_last_edited_time: ev.last_edited_time } });
            ev.commitment = result.commitment; ev.last_edited_time = result.last_edited_time;
            toast('Commitment synced with Notion', 'ok'); drawCalendar();
          } catch (err) { toast(errorDetail(err).message, 'danger'); }
          finally { save.disabled = false; }
        } }, 'Save commitment');
        calDetail.append(el('div', { class: 'stack-sm' }, el('label', { class: 'label' }, 'Update commitment in PODA'), selection, save));
      }
    }
    function eventNode(ev, compact) {
      const s = parseWhen(ev.start);
      const node = el('button', { class: `cal-ev ${typeClass(ev.type)} ${ev.done ? 'done' : ''}`, type: 'button', title: `${ev.title}${ev.type ? ' · ' + ev.type : ''}${ev.commitment ? ' · ' + ev.commitment : ''}`, onclick: () => showEvent(ev) },
        ev.all_day ? null : el('span', { class: 'cal-time' }, fmtClock(s)), el('span', { class: 'cal-title' }, ev.title));
      if (!compact && (ev.status || ev.commitment)) node.appendChild(el('span', { class: 'cal-sub' }, [ev.status, ev.commitment].filter(Boolean).join(' · ')));
      return node;
    }
    function drawCalendar() {
      calendarBox.innerHTML = '';
      const cap = status?.capability || {};
      if (!cap.connected) {
        calendarBox.appendChild(emptyState('Connect your calendar', 'Choose the Notion database that holds your events.',
          el('button', { class: 'btn btn-primary', type: 'button', onclick: () => {
            connection.open = true;
            connection.scrollIntoView({ block: 'start' });
            connection.querySelector('summary').focus({ preventScroll: true });
          } }, 'Set up Notion')));
      }
      if(cap.can_insert_content)calendarBox.append(window.PODACalendar.newEvent(drawCalendar,text=>{calDetail.replaceChildren(el('p',{},text));showDetails(true);}));
      const range = calRange();
      const nav = el('div', { class: 'cal-nav' },
        el('div', { class: 'row' },
          el('button', { class: 'btn btn-sm', type: 'button', 'aria-label': 'Previous', onclick: () => { calState.cursor = calState.view === 'month' ? new Date(calState.cursor.getFullYear(), calState.cursor.getMonth() - 1, 1) : addDays(calState.cursor, calState.view === 'week' ? -7 : -14); persist(); drawCalendar(); } }, '‹'),
          el('button', { class: 'btn btn-sm', type: 'button', onclick: () => { calState.cursor = new Date(); persist(); drawCalendar(); } }, 'Today'),
          el('button', { class: 'btn btn-sm', type: 'button', 'aria-label': 'Next', onclick: () => { calState.cursor = calState.view === 'month' ? new Date(calState.cursor.getFullYear(), calState.cursor.getMonth() + 1, 1) : addDays(calState.cursor, calState.view === 'week' ? 7 : 14); persist(); drawCalendar(); } }, '›'),
          el('h3', { class: 'cal-label' }, range.label)),
        el('div', { class: 'row' },
          (() => { const wrap = el('div', { class: 'seg', role: 'group', 'aria-label': 'Calendar view' }); for (const [v, l] of [['month', 'Month'], ['week', 'Week'], ['agenda', 'Agenda']]) { const b = el('button', { type: 'button', 'aria-pressed': calState.view === v ? 'true' : 'false', onclick: () => { calState.view = v; persist(); drawCalendar(); } }, l); wrap.appendChild(b); } return wrap; })(),
          el('button', { class: 'btn btn-sm btn-ghost', type: 'button', onclick: () => drawCalendar() }, 'Refresh')));
      const body = el('div');
      calendarBox.append(nav, body);
      function persist() { try { sessionStorage.setItem('poda_notion_cal', JSON.stringify({ view: calState.view, cursor: calState.cursor.toISOString() })); } catch { /* ignore */ } }
      load(body, async () => {
        const r = await api(`/calendar/events?start=${dayKey(range.start)}&end=${dayKey(range.end)}`);
        window.podaCalendarFields = r.fields || {};
        const events = r.events || [];
        const byDay = new Map();
        for (const ev of events) {
          const s = parseWhen(ev.start); const e = ev.end ? parseWhen(ev.end) : s;
          for (let d = new Date(s.getFullYear(), s.getMonth(), s.getDate()); d <= e && d <= range.end; d = addDays(d, 1)) { const k = dayKey(d); if (!byDay.has(k)) byDay.set(k, []); byDay.get(k).push(ev); }
        }
        const todayKey = dayKey(new Date());
        const legendTypes = [...new Set(events.map((e) => e.type).filter(Boolean))];
        const legend = el('div', { class: 'cal-legend row' },
          el('span', { class: 'small muted' }, `${events.length} ${events.length === 1 ? 'entry' : 'entries'} · ${Intl.DateTimeFormat().resolvedOptions().timeZone}`),
          el('span', { class: 'small faint dev-only' }, `Date field ${r.fields?.date || 'unknown'} · ${r.mapping_version ? 'mapping v' + r.mapping_version : 'inferred mapping'}`),
          ...legendTypes.map((t) => el('span', { class: `cal-type ${typeClass(t)}` }, t)));
        if (calState.view === 'month') {
          const grid = el('div', { class: 'cal-grid' }, ...['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map((d) => el('div', { class: 'cal-dow' }, d)));
          for (let d = new Date(range.start); d <= range.end; d = addDays(d, 1)) {
            const k = dayKey(d); const list = byDay.get(k) || [];
            const cell = el('div', { class: `cal-day ${d.getMonth() !== range.month ? 'other' : ''} ${k === todayKey ? 'today' : ''}` }, el('div', { class: 'cal-num' }, d.getDate() === 1 ? d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) : String(d.getDate())));
            list.slice(0, 4).forEach((ev) => cell.appendChild(eventNode(ev, true)));
            if (list.length > 4) cell.appendChild(el('button', { class: 'cal-more', type: 'button', onclick: () => { calState.view = 'agenda'; calState.cursor = new Date(d); persist(); drawCalendar(); } }, `+${list.length - 4} more`));
            grid.appendChild(cell);
          }
          return el('div', { class: 'stack-sm' }, legend, grid);
        }
        if (calState.view === 'week') {
          const grid = el('div', { class: 'cal-grid week' });
          for (let d = new Date(range.start); d <= range.end; d = addDays(d, 1)) {
            const k = dayKey(d); const list = byDay.get(k) || [];
            const cell = el('div', { class: `cal-day tall ${k === todayKey ? 'today' : ''}` }, el('div', { class: 'cal-dow' }, d.toLocaleDateString(undefined, { weekday: 'short' })), el('div', { class: 'cal-num' }, String(d.getDate())));
            if (!list.length) cell.appendChild(el('span', { class: 'faint small' }, 'nothing'));
            list.forEach((ev) => cell.appendChild(eventNode(ev, false)));
            grid.appendChild(cell);
          }
          return el('div', { class: 'stack-sm' }, legend, grid);
        }
        const agenda = el('div', { class: 'cal-agenda' });
        let any = false;
        for (let d = new Date(range.start); d <= range.end; d = addDays(d, 1)) {
          const k = dayKey(d); const list = byDay.get(k) || [];
          if (!list.length) continue;
          any = true;
          agenda.appendChild(el('div', { class: `cal-agenda-day ${k === todayKey ? 'today' : ''}` }, el('div', { class: 'cal-agenda-date' }, el('strong', {}, d.toLocaleDateString(undefined, { weekday: 'long' })), el('span', { class: 'faint' }, d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' }))), el('div', { class: 'stack-sm' }, ...list.map((ev) => eventNode(ev, false)))));
        }
        if (!any) agenda.appendChild(emptyState('Nothing scheduled', 'No pages fall in these two weeks.'));
        return el('div', { class: 'stack-sm' }, legend, agenda);
      });
    }

    function drawToken() {
      tokenBox.innerHTML = '';
      const present = !!(status?.token_present ?? status?.capability?.token_storage);
      const input = el('input', { class: 'input', type: 'password', placeholder: 'ntn_… or secret_…', autocomplete: 'off', 'aria-label': 'Notion integration token' });
      const out = el('div');
      const btn = el('button', { class: 'btn btn-primary' }, present ? 'Replace token' : 'Validate and store');
      btn.onclick = async () => {
        const token = input.value.trim(); if (!token) return; btn.disabled = true; out.innerHTML = '';
        try { const r = await api('/notion/token', { method: 'POST', body: { token } }); input.value = ''; out.appendChild(el('div', { class: 'notice notice-ok' }, `Token valid. Workspace ${r.workspace_name || 'unknown'} · bot ${r.bot_name || r.bot_id || ''}. Stored in Keychain.`)); refreshStatus(); }
        catch (err) { out.appendChild(errorNode(err)); } finally { btn.disabled = false; }
      };
      tokenBox.append(el('div', { class: 'row' }, present ? pill('token in credential store', 'ok') : pill('no token', 'danger')),
        el('div', { class: 'field' }, el('label', { class: 'label' }, 'Internal integration token'), input, el('div', { class: 'help' }, 'Validated against the Notion identity endpoint. Only workspace and bot names are displayed; the token itself is never echoed or logged.')),
        el('div', { class: 'row' }, btn, present ? el('button', { class: 'btn btn-ghost', onclick: async () => { try { await api('/notion/token', { method: 'DELETE' }); toast('Token revoked', 'ok'); refreshStatus(); } catch (err) { toast(errorDetail(err).message, 'danger'); } } }, 'Revoke token') : null), out);
    }

    function drawSource() {
      sourceBox.innerHTML = '';
      const present = !!(status?.token_present ?? status?.capability?.token_storage);
      if (!present) { sourceBox.appendChild(emptyState('Store a token first', 'Discovery and diagnosis require a validated token.')); return; }
      const search = el('input', { class: 'input', placeholder: 'Search accessible data sources by name', 'aria-label': 'Search data sources' });
      const list = el('div', { class: 'stack-sm' });
      const url = el('input', { class: 'input', placeholder: 'Paste a Notion database URL, data source ID, or the ID from an error message', 'aria-label': 'Notion URL or ID' });
      const diag = el('div', { class: 'stack-sm' });
      async function discover() {
        await load(list, async () => {
          const r = await api(`/notion/discover?query=${encodeURIComponent(search.value.trim())}`);
          const items = r.data_sources || r.results || [];
          if (!items.length) return emptyState('No accessible data sources', 'Share the original database with the PODA connection, then search again.');
          return el('div', { class: 'stack-sm' }, ...items.map((ds) => el('div', { class: 'cand', role: 'button', tabindex: 0, onclick: () => connect(ds.id, ds.database_id), onkeydown: (e) => { if (e.key === 'Enter') connect(ds.id, ds.database_id); } },
            el('div', { class: 'stack-sm', style: { gap: '2px', minWidth: 0 } }, el('strong', {}, ds.name || ds.title || 'Untitled source'), el('span', { class: 'mono' }, `${ds.database_title ? ds.database_title + ' · ' : ''}${ds.id}`)), el('span', { style: { marginLeft: 'auto' } }, pill('data source', 'accent')))),
            r.has_more ? el('p', { class: 'faint small' }, 'More results exist; refine the search.') : null);
        });
      }
      async function diagnose() {
        const value = url.value.trim(); if (!value) return;
        await load(diag, async () => {
          const parsed = await api('/notion/parse-url', { method: 'POST', body: { value } });
          const d = await api('/notion/diagnose', { method: 'POST', body: { value } });
          const out = el('div', { class: 'stack-sm' });
          out.appendChild(el('div', { class: 'row' }, ...(parsed.candidates || []).map((c) => el('span', { class: 'chip', title: c.hint || '' }, pill(c.kind, c.kind === 'view_id' ? 'warn' : 'accent'), el('b', {}, c.id)))));
          for (const w of parsed.warnings || []) out.appendChild(el('div', { class: 'notice notice-warn' }, w));
          for (const item of d.diagnosis || []) out.appendChild(el('div', { class: `diag sev-${item.severity || 'info'}` }, el('span', { class: 'code' }, item.code || ''), el('div', {}, item.message), item.remedy ? el('div', { class: 'remedy' }, item.remedy) : null));
          if (d.resolved?.data_source_id) out.appendChild(el('div', { class: 'row' }, el('button', { class: 'btn btn-primary', onclick: () => connect(d.resolved.data_source_id, d.resolved.database_id) }, 'Connect to resolved source'), el('span', { class: 'mono small' }, d.resolved.data_source_id)));
          if (!(d.diagnosis || []).length) out.appendChild(el('p', { class: 'faint small' }, 'No diagnosis returned.'));
          return out;
        });
      }
      async function connect(dataSourceId, databaseId) {
        try { toast('Connecting and verifying read access…'); const r = await api('/notion/connect', { method: 'POST', body: { data_source_id: dataSourceId, database_id: databaseId || null } }); toast(`Connected to ${r.data_source_name || r.database_title || 'data source'}`, 'ok'); refreshStatus(); }
        catch (err) { const d = errorDetail(err); toast(d.message, 'danger'); diag.innerHTML = ''; diag.appendChild(errorNode(err)); }
      }
      search.addEventListener('keydown', (e) => { if (e.key === 'Enter') discover(); });
      url.addEventListener('keydown', (e) => { if (e.key === 'Enter') diagnose(); });
      sourceBox.append(el('div', { class: 'field' }, el('label', { class: 'label' }, 'Discover by name'), el('div', { class: 'row' }, search, el('button', { class: 'btn', onclick: discover }, 'Search'))), list,
        el('div', { class: 'divider' }),
        el('div', { class: 'field' }, el('label', { class: 'label' }, 'Or diagnose a pasted URL or ID'), el('div', { class: 'row' }, url, el('button', { class: 'btn', onclick: diagnose }, 'Diagnose')), el('div', { class: 'help' }, 'Distinguishes the path ID from a view ID (?v=), block fragments, and data source IDs, then checks what the token can actually reach.')), diag);
      discover();
    }

    function drawSchema() {
      schemaBox.innerHTML = '';
      const cap = status?.capability || {};
      if (!cap.connected) { schemaBox.appendChild(emptyState('Not connected', 'Connect a data source to load its live property schema.')); return; }
      load(schemaBox, async () => {
        const s = await api('/notion/schema');
        const props = s.properties || s.schema || {};
        const related = s.related || status?.config?.related || [];
        const table = el('table', { class: 'table' }, el('thead', {}, el('tr', {}, el('th', {}, 'Property'), el('th', {}, 'Type'), el('th', {}, 'Relation target'))));
        const body = el('tbody');
        for (const [name, p] of Object.entries(props)) {
          const rel = p.relation || p.relation_target || null;
          body.appendChild(el('tr', {}, el('td', {}, name), el('td', {}, el('span', { class: 'chip' }, p.type || '')), el('td', {}, rel ? el('span', { class: 'row' }, el('span', { class: 'mono small' }, rel.data_source_id || rel.database_id || rel.target || ''), p.relation_accessible === false ? pill('not shared', 'danger') : p.relation_accessible ? pill('accessible', 'ok') : null) : el('span', { class: 'faint' }, ''))));
        }
        table.appendChild(body);
        const out = el('div', { class: 'stack-sm' }, el('div', { class: 'row' }, el('span', { class: 'chip' }, 'fingerprint ', el('b', {}, String(s.fingerprint || cap.schema_fingerprint || '').slice(0, 12))), s.changed_since_connect ? pill('schema changed since connect', 'warn') : pill('schema unchanged', 'ok')), table);
        for (const r of related) if (r.accessible === false) out.appendChild(el('div', { class: 'notice notice-warn' }, `Related database for "${r.property}" is not shared with PODA. Relation values will be IDs only until you share the original related database.`));
        return out;
      });
    }

    function drawWrite() {
      writeBox.innerHTML = '';
      const cap = status?.capability || {};
      if (!cap.connected) { writeBox.appendChild(emptyState('Not connected', 'Read access must be verified before any write test.')); return; }
      const out = el('div');
      const btn = el('button', { class: 'btn btn-primary' }, 'Run safe write test');
      btn.onclick = async () => {
        if (!(await confirmDialog({ title: 'Create and archive one test page?', body: 'PODA creates a clearly named test page in the connected data source, re-reads it, then archives it. Real pages are never touched. If cleanup fails, the leftover page ID is shown here.', confirmLabel: 'Run test' }))) return;
        btn.disabled = true; out.innerHTML = '';
        try { const r = await api('/notion/verify-write', { method: 'POST' }); out.appendChild(el('div', { class: `notice ${r.write_verified ? 'notice-ok' : 'notice-warn'}` }, `Insert ${r.insert_verified ? 'verified' : 'failed'} · update ${r.update_verified ? 'verified' : 'failed'} · test page ${r.test_page_archived ? 'archived' : 'NOT archived'} (${r.test_page_id || 'no id'})`)); refreshStatus(); }
        catch (err) { out.appendChild(errorNode(err)); } finally { btn.disabled = false; }
      };
      writeBox.append(el('div', { class: 'row' }, pill(`insert ${cap.can_insert_content ? 'verified' : 'unverified'}`, cap.can_insert_content ? 'ok' : 'warn'), pill(`update ${cap.can_update_content ? 'verified' : 'unverified'}`, cap.can_update_content ? 'ok' : 'warn')), el('div', { class: 'row' }, btn), out);
      load(el('div'), async () => null);
      const leftovers = el('div');
      writeBox.appendChild(leftovers);
      load(leftovers, async () => { const r = await api('/notion/test-pages'); const pages = (r.pages || r.test_pages || []).filter((p) => !p.archived); return pages.length ? el('div', { class: 'notice notice-warn' }, `${pages.length} leftover test page(s): ${pages.map((p) => p.page_id).join(', ')}. Remove them in Notion.`) : el('p', { class: 'faint small' }, 'No leftover test pages.'); }).catch(() => {});
    }

    function drawMapper() {
      mapperBox.innerHTML = ''; previewBox.innerHTML = '';
      const cap = status?.capability || {};
      if (!cap.connected) { mapperBox.appendChild(emptyState('Not connected', 'The mapper reads the live schema of the connected data source.')); return; }
      load(mapperBox, async () => {
        const [schema, mapping] = await Promise.all([api('/notion/schema'), api('/notion/mapping').catch(() => ({}))]);
        const props = schema.properties || schema.schema || {};
        const current = mapping?.active?.mapping || mapping?.inferred || {};
        const currentVersion = mapping?.active?.version;
        const names = Object.keys(props);
        const byType = (types) => names.filter((n) => !types || types.includes(props[n].type));
        const select = (key, label, options, allowNone = true) => {
          const s = el('select', { class: 'input', name: key, 'aria-label': label });
          if (allowNone) s.appendChild(el('option', { value: '' }, 'none'));
          for (const o of options) s.appendChild(el('option', { value: o, selected: current[key] === o }, `${o} (${props[o]?.type || ''})`));
          return el('div', { class: 'field' }, el('label', { class: 'label' }, label), s);
        };
        const form = el('form', { class: 'stack-sm' },
          el('div', { class: 'grid-3' }, select('title', 'Title property', byType(['title']), false), select('date', 'Event date property', byType(['date'])), select('status', 'Status property', byType(['status', 'select'])),
            select('completed', 'Completion checkbox', byType(['checkbox'])), select('task_kind', 'Task kind property', byType(['select'])), select('event_kind', 'Event kind property', byType(['select'])), select('type', 'Type property', byType(['select', 'multi_select', 'status'])), select('project_relation', 'Project Domain relation', byType(['relation'])), select('class_relation', 'Class relation', byType(['relation']))),
          el('div', { class: 'field' }, el('label', { class: 'label' }, 'External ID properties (comma separated)'), el('input', { class: 'input', name: 'external_ids', value: Object.values(current.external_ids || {}).join(', '), placeholder: 'Canvas Assignment ID, External Event ID' })),
          el('div', { class: 'field' }, el('label', { class: 'label' }, 'Status values that mean done (comma separated)'), el('input', { class: 'input', name: 'done_values', value: (current.status_done_values || []).join(', '), placeholder: 'Done, Complete' })),
          el('div', { class: 'row' }, el('button', { class: 'btn btn-primary', type: 'submit' }, 'Save mapping version'), currentVersion ? el('span', { class: 'chip' }, 'version ', el('b', {}, currentVersion)) : pill('no mapping saved', 'warn')));
        form.addEventListener('submit', async (e) => {
          e.preventDefault(); const fd = new FormData(form);
          const body = { ...current, task_kind: fd.get('task_kind') || null, event_kind: fd.get('event_kind') || null, completed: fd.get('completed') || null, title: fd.get('title'), date: fd.get('date') || null, status: fd.get('status') || null, type: fd.get('type') || null, project_relation: fd.get('project_relation') || null, class_relation: fd.get('class_relation') || null,
            external_ids: Object.fromEntries(String(fd.get('external_ids') || '').split(',').map((s) => s.trim()).filter(Boolean).map((name) => [Object.entries(current.external_ids || {}).find(([, property]) => property === name)?.[0]
              || (name === 'External Event ID' ? 'ics_event_id' : name), name])), status_done_values: String(fd.get('done_values') || '').split(',').map((s) => s.trim()).filter(Boolean) };
          try { await api('/notion/mapping', { method: 'POST', body }); toast('Mapping saved', 'ok'); refreshStatus(); drawCalendar(); } catch (err) { toast(errorDetail(err).message, 'danger'); }
        });
        const preset = el('button', {class:'btn btn-primary', type:'button'}, "Use Kaden's BestNDS");
        const presetStatus = el('p', {class:'small', role:'status'});
        preset.addEventListener('click', async () => {
          preset.disabled=true;
          presetStatus.textContent = 'Checking the connected database…';
          try {
            await api('/notion/mapping/bestnds',{method:'POST',body:{}});
            presetStatus.textContent = 'BestNDS mapping saved. Calendar uses Date.';
            toast(presetStatus.textContent,'ok');
            refreshStatus();
          } catch(err) {
            presetStatus.textContent = errorDetail(err).message;
          }
          finally { preset.disabled=false; }
        });
        const file = el('input',{type:'file',accept:'.json,application/json','aria-label':'Import mapping JSON',class:'input'});
        file.addEventListener('change',async () => {
          const selected=file.files?.[0]; if(!selected) return;
          try {
            if(selected.size>65536) throw new Error('Mapping files must be at most 64 KB.');
            const document=JSON.parse(await selected.text());
            await api('/notion/mapping/import',{method:'POST',body:document});
            toast('Mapping imported and validated against this database','ok'); refreshStatus();
          } catch(err) { toast(err.message || errorDetail(err).message,'danger'); }
          finally { file.value=''; }
        });
        const download=el('button',{class:'btn',type:'button'},'Export mapping');
        download.addEventListener('click',async () => {
          try {
            const value=await api('/notion/mapping/export');
            const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));
            const a=el('a',{href:url,download:'poda-notion-mapping.json'}); a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
          } catch(err) { toast(errorDetail(err).message,'danger'); }
        });
        return el('div',{class:'stack-sm'},el('p',{class:'small muted'},"BestNDS uses Date for calendar times and due dates, Completed for check-offs, and Commitment only for events. Connect Schedule & Tasks, then apply the preset. Custom mappings remain available below."),el('div',{class:'row'},preset,download),presetStatus,el('label',{},'Import a saved mapping',file),form);
      });
      load(previewBox, async () => {
        const r = await api('/notion/mapping/preview?n=5');
        const pages = r.pages || [];
        if (!pages.length) return el('p', { class: 'faint small' }, 'Save a mapping to preview how five real pages would be interpreted.');
        const table = el('table', { class: 'table' }, el('thead', {}, el('tr', {}, ...['Title', 'Start', 'End', 'All day', 'Status', 'Type', 'Relations', 'External IDs'].map((h) => el('th', {}, h)))));
        const body = el('tbody');
        for (const p of pages) { const i = p.interpreted || {}; body.appendChild(el('tr', {}, el('td', {}, i.title || p.title), el('td', { class: 'mono' }, i.date_start || ''), el('td', { class: 'mono' }, i.date_end || ''), el('td', {}, i.all_day ? 'yes' : 'no'), el('td', {}, i.status || ''), el('td', {}, i.type || ''), el('td', { class: 'mono small' }, `${(i.project_ids || []).length} project · ${(i.class_ids || []).length} class`), el('td', { class: 'mono small' }, Object.entries(i.external_ids || {}).map(([k, v]) => `${k}=${v}`).join(' ')))); }
        table.appendChild(body); return el('div', { class: 'stack-sm' }, el('p', { class: 'small muted' }, 'Preview of the active mapping'), el('div', { class: 'table-scroll', tabindex: 0 }, table));
      });
    }

    function drawRows() {
      rowsBox.innerHTML = '';
      if (!status?.capability?.connected) { rowsBox.appendChild(emptyState('Not connected', 'Live rows appear after read access is verified.')); return; }
      load(rowsBox, async () => {
        const r = await api('/notion/calendar/items?limit=50'); const items = r.results || [];
        if (!items.length) return emptyState('No pages returned', 'The data source may be empty or filtered.');
        return el('div', { class: 'stack-sm' }, ...items.map(p =>
          el('details', { class: 'disclosure' },
            el('summary', {}, p.title || 'Untitled row'),
            p.url ? el('a', { href: p.url, target: '_blank', rel: 'noopener' }, selectedProvider==='google'?'Open in Google Calendar':'Open in Notion') : null,
            jsonBox(p))));
      });
    }
    refreshStatus(false);
  });

  // =====================================================================
  // FILES & AGENT
  // =====================================================================
  async function renderFileAccess({ view, inspector, setTitle, setInspectorTitle }) {
    setTitle('Access'); setInspectorTitle('Access details'); $('#viewCrumb').textContent = 'Sandbox files and shared folders';
    inspector.append(el('p', { class: 'small muted' }, 'PODA Sandbox has its own file access. External files and folders use grants. A file grant covers that file alone. Edit mode also creates and edits files with hash-validated patches and backups. Temporary grants expire automatically. Execution is a separate flag.'),
      el('p', { class: 'small faint' }, 'Revoking a grant removes the capability from the ledger immediately. Every write produces a receipt; a failed write never produces a success receipt.'));
    const grantsBox = el('div'); const toolsBox = el('div'); const receiptsBox = el('div'); const proposalsBox = el('div');
    const pathInput = el('input', { class: 'input', id: 'g-path', name: 'root_path', placeholder: '~/Desktop/PODA-sandbox', required: true });
    const choose = (kind, title) => el('button', { class: 'btn btn-sm', type: 'button', onclick: async () => {
      try {
        const chosen = await window.podaDesktop.chooseGrantPath(kind);
        if (chosen) {
          pathInput.value = chosen;
          if (kind === 'file') form.elements.allow_execute.checked = false;
        }
      } catch (err) { toast(errorDetail(err).message, 'danger'); }
    } }, title);
    const form = el('form', { class: 'stack-sm' },
      el('div', { class: 'field' }, el('label', { class: 'label', for: 'g-path' }, 'File or folder path'), pathInput,
        window.podaDesktop ? el('div', { class: 'row' }, choose('file', 'Choose file…'), choose('directory', 'Choose folder…')) : null,
        el('div', { class: 'help' }, 'Choose an existing file or folder on the computer running PODA. A file grant does not include its parent folder.')),
      el('div', { class: 'grid-3 grant-grid' },
        el('div', { class: 'field' }, el('label', { class: 'label', for: 'g-mode' }, 'Mode'), el('select', { class: 'input', id: 'g-mode', name: 'mode' }, el('option', { value: 'read' }, 'Read only'), el('option', { value: 'edit' }, 'Persistent edit'), el('option', { value: 'temp' }, 'Temporary edit'))),
        el('div', { class: 'field' }, el('label', { class: 'label', for: 'g-label' }, 'Label'), el('input', { class: 'input', id: 'g-label', name: 'label', placeholder: 'optional' })),
        el('div', { class: 'field' }, el('label', { class: 'label', for: 'g-ttl' }, 'Expires after (minutes)'), el('input', { class: 'input', id: 'g-ttl', name: 'ttl_minutes', type: 'number', min: 5, value: 60 }))),
      el('label', { class: 'check' }, el('input', { type: 'checkbox', name: 'allow_execute' }), 'Allow running Python inside this folder (edit or temp mode only)'),
      el('div', { class: 'row' }, el('button', { class: 'btn btn-primary', type: 'submit' }, 'Grant access')));
    form.addEventListener('submit', async (e) => {
      e.preventDefault(); const fd = new FormData(form);
      try { await api('/agent/grants', { method: 'POST', body: { root_path: fd.get('root_path'), mode: fd.get('mode'), label: fd.get('label') || null, allow_execute: fd.get('allow_execute') === 'on', ttl_minutes: +fd.get('ttl_minutes') || null } }); form.reset(); syncGrantMode(); toast('Access granted.', 'ok'); refresh(); }
      catch (err) { toast(errorDetail(err).message, 'danger'); }
    });
    const githubBox = el('div'); const desktopAccessBox = el('div');
    async function drawDesktopAccess(){
      await load(desktopAccessBox,async()=>{
        const state=await api('/connections/desktop');
        if(!state.supported)return el('p',{class:'small muted'},'Native accessibility interaction is available only on macOS.');
        const enabled=el('input',{type:'checkbox',checked:state.enabled});
        const apps=el('textarea',{class:'input',rows:3,placeholder:'Calendar\nMail\nSafari'},(state.apps||[]).join('\n'));
        const save=el('button',{type:'button',class:'btn btn-primary',onclick:async()=>{
          if(enabled.checked&&!(await confirmDialog({title:'Allow native app inspection?',body:'PODA may inspect named UI elements of the selected apps. Every click, field change and app open still requires interactive confirmation. macOS may request Accessibility and Automation permissions.',confirmLabel:'Save scoped access'})))return;
          try{await api('/connections/desktop',{method:'PUT',body:{enabled:enabled.checked,apps:apps.value.split('\n').map(s=>s.trim()).filter(Boolean)}});toast('Desktop scope saved','ok');drawDesktopAccess();}catch(e){toast(errorDetail(e).message,'danger');}
        }},'Save desktop access');
        return el('div',{class:'stack-sm'},el('label',{class:'check'},enabled,'Allow native desktop interaction'),el('label',{class:'field'},el('span',{class:'label'},'Exact application names (one per line)'),apps),el('p',{class:'small muted'},'Named accessibility controls only. Bring the intended app and window to the foreground before approving an action. No background control, password fields, arbitrary scripts, or global clicks.'),save);
      });
    }
    drawDesktopAccess();
    const voiceBox=el('div');
    async function drawVoice(){
      await load(voiceBox,async()=>{
        const state=await api('/connections/voice');
        const model=el('input',{class:'input',value:state.model_path||'',placeholder:'~/Models/ggml-base.en.bin'});
        const save=el('button',{type:'button',class:'btn btn-primary',onclick:async()=>{try{await api('/connections/voice',{method:'PUT',body:{model_path:model.value}});toast('Local voice settings saved','ok');drawVoice();}catch(e){toast(errorDetail(e).message,'danger');}}},'Save voice settings');
        return el('div',{class:'stack-sm'},kv([['Native read aloud',state.speak?'Available':'Unavailable'],['Whisper CLI',state.whisper_installed?'Installed':'Install whisper.cpp locally'],['Transcription',state.transcribe?'Ready':'Model needed']]),el('label',{class:'field'},el('span',{class:'label'},'Local Whisper GGML model path'),model),save,el('p',{class:'small muted'},'No cloud speech service. In Chat, use Voice file to transcribe a 16 kHz PCM WAV recording and review its text before sending. Read aloud uses the installed macOS voice. No passive microphone capture.'));
      });
    }
    drawVoice();
    const webBox = el('div');
    function connectorForms() {
      return Promise.all([
        load(githubBox, async () => {
          const state = await api('/connections/github');
          const form = el('form', {class:'stack-sm'},
            el('p', {class:'small muted'}, 'Use a fine-grained GitHub token for one selected repository. Enable Contents and Pull requests write permissions if you want PODA to publish a draft PR.'),
            el('label', {}, 'Repository', el('input', {class:'input', name:'repo', value:state.repo, placeholder:'owner/name', required:true})),
            el('label', {}, 'GitHub token', el('input', {class:'input', type:'password', name:'token', required:true, autocomplete:'off'})),
            el('label', {class:'check'}, el('input', {type:'checkbox', name:'write', checked:state.write}), 'Allow approval-based publishing'),
            el('div', {class:'row'}, el('button', {class:'btn btn-primary', type:'submit'}, 'Connect repository'),
              state.repo ? el('button', {class:'btn btn-sm', type:'button', onclick:async () => {
                try { await api('/connections/github', {method:'DELETE'}); connectorForms(); }
                catch (err) { toast(errorDetail(err).message, 'danger'); }
              }}, 'Disconnect') : null));
          form.onsubmit = async event => {
            event.preventDefault();
            const data = new FormData(form);
            try {
              await api('/connections/github', {method:'PUT', body:{repo:data.get('repo'), token:data.get('token'), write:data.has('write')}});
              toast('GitHub repository verified.', 'ok'); connectorForms();
            } catch (err) { toast(errorDetail(err).message, 'danger'); }
            finally { form.elements.token.value = ''; }
          };
          return form;
        }),
        load(webBox, async () => {
          const state = await api('/connections/web');
          const form = el('form', {class:'stack-sm'},
            el('label', {class:'check'}, el('input', {type:'checkbox', name:'enabled', checked:state.enabled}), 'Read public web pages and PDFs'),
            el('label', {class:'check'}, el('input', {type:'checkbox', name:'automatic', checked:state.automatic!==false}), 'Automatically use public web when helpful (no @web needed)'),
            el('label',{class:'field'},el('span',{class:'label'},'Public discovery provider'),el('select',{class:'input',name:'provider'},
              ...[['free','Free public sources (Wikipedia / GitHub)'],['searxng','Local SearXNG (general web)'],['brave','Optional Brave key']].map(([value,label])=>el('option',{value,selected:state.provider===value},label)))),
            el('label',{class:'field'},el('span',{class:'label'},'Local SearXNG port (127.0.0.1 only)'),el('input',{class:'input',type:'number',min:1024,max:65535,name:'searxng_port',value:state.searxng_port||8888})),
            el('label', {}, state.search ? 'Replace saved Brave Search API key' : 'Brave Search API key (optional)',
              el('input', {class:'input', type:'password', name:'search_key', autocomplete:'off'})),
            el('p', {class:'small muted'}, 'Free public sources require no key but are limited to Wikipedia and repository search. For broad search, run your own SearXNG with JSON enabled. Only short public terms from your current request are sent; public sites still see your IP. Brave is optional. All inference stays local.'),
            el('div', {class:'row'}, el('button', {class:'btn btn-primary', type:'submit'}, 'Save web settings'),
              state.search ? el('button', {class:'btn btn-sm', type:'button', onclick:async () => {
                try { await api('/connections/web', {method:'PUT', body:{enabled:form.elements.enabled.checked, automatic:form.elements.automatic.checked, search_key:''}}); connectorForms(); }
                catch (err) { toast(errorDetail(err).message, 'danger'); }
              }}, 'Remove search key') : null));
          form.onsubmit = async event => {
            event.preventDefault();
            const data = new FormData(form);
            const body = {enabled:data.has('enabled'),automatic:data.has('automatic'),provider:data.get('provider'),searxng_port:Number(data.get('searxng_port'))};
            if (data.get('search_key')) body.search_key = data.get('search_key');
            try { await api('/connections/web', {method:'PUT', body}); toast('Web settings saved.', 'ok'); connectorForms(); }
            catch (err) { toast(errorDetail(err).message, 'danger'); }
            finally { form.elements.search_key.value = ''; }
          };
          return form;
        })
      ]);
    }
    connectorForms();
    const sandboxBox = el('div');
    const dataBox = el('div');
    const upload = el('input', { type: 'file', class: 'input', 'aria-label': 'Import file into PODA Sandbox' });
    const uploadButton = el('button', { class: 'btn btn-sm', type: 'button' }, 'Import a copy');
    uploadButton.onclick = async () => {
      const file = upload.files[0];
      if (!file) return toast('Choose a file to import.', 'warn');
      uploadButton.disabled = true;
      try {
        const body = new FormData(); body.append('file', file);
        const response = await fetch('/agent/sandbox/upload', { method: 'POST', body });
        const result = await response.json();
        if (!response.ok) throw new ApiError(response.status, result.detail);
        toast(`Imported ${result.filename} into PODA Sandbox.`, 'ok');
        upload.value = '';
        refreshSandbox();
      } catch (err) { toast(errorDetail(err).message, 'danger'); }
      finally { uploadButton.disabled = false; }
    };
    function refreshSandbox() {
      return load(sandboxBox, async () => {
        const { files } = await api('/agent/sandbox');
        if (!files.length) return emptyState('No sandbox files', 'Ask PODA to create a file or import a copy to work on.');
        return el('div', { class: 'stack-sm' }, ...files.map(file => el('div', { class: 'row-between' },
          el('span', {}, file.filename, ' ', el('span', { class: 'faint small' }, fmtBytes(file.bytes))),
          sandboxDownloadLink(file.filename))));
      });
    }
    view.appendChild(el('div', { class: 'screen stack' },
      section('PODA Data', 'local memory and app files', dataBox),
      section('PODA Sandbox', 'writable workspace · no grant required',
        el('p', { class: 'small muted' }, 'Files created in chat are saved here. Import a copy of a file and ask PODA to revise it by name. Download a copy to your computer when you’re ready.'),
        el('div', { class: 'row' }, upload, uploadButton), sandboxBox),
      el('div', { class: 'grid-main-side' }, section('File and path grants', 'scoped access to your files', grantsBox), section('Grant access', null, form)),
      el('div', { class: 'grid-2' }, section('GitHub workspace', null, githubBox), section('Web research', null, webBox)),
      section('Desktop interaction', 'macOS foreground approval', desktopAccessBox),
      section('Voice', 'on-device speech', voiceBox),
      el('div', { class: 'grid-2' }, section('Tool registry', 'what the agent can call', toolsBox), section('Pending proposals', 'awaiting your approval', proposalsBox)),
      section('Action history', null, receiptsBox),
      el('a', { class: 'btn text-link', href: '#/addons' }, 'Find program tools and skills in Add-ons')));

    async function refresh() {
      await Promise.all([
        load(dataBox, async () => {
          const data = await api('/system/storage');
          const openFolder = el('button', { class: 'btn btn-sm', type: 'button', onclick: async () => {
            try { await api('/system/storage/open', { method: 'POST' }); }
            catch (err) { toast(errorDetail(err).message, 'danger'); }
          } }, 'Open PODA Data Folder');
          return el('div', { class: 'stack-sm' },
            el('p', { class: 'small muted' }, 'PODA keeps chat history, memory, and settings in this local database. Updates reuse the same folder on this computer.'),
            kv([['Data folder', data.data_directory], ['Memory database', data.database], ['Backups', data.backups]]),
            el('div', { class: 'row' }, openFolder));
        }),
        refreshSandbox(),
        load(grantsBox, async () => {
          const r = await api('/agent/grants'); const grants = r.grants || [];
          if (!grants.length) return emptyState('No grants', 'Grant a specific file or folder to give PODA scoped access. Chat downloads are available without a grant.');
          return el('div', { class: 'stack-sm' }, ...grants.map((g) => el('div', { class: 'tl-item' }, el('span', { class: 'when' }, fmtTime(g.created_at)),
            el('div', { class: 'what' }, el('div', { class: 'row' }, el('strong', {}, g.label || g.root_path.split('/').pop()), pill(g.target_kind === 'file' ? 'file' : 'folder', 'muted'), pill(g.mode, g.mode === 'read' ? 'accent' : 'warn'), g.allow_execute ? pill('exec', 'lav') : null, g.expires_at ? pill(`expires ${fmtTime(g.expires_at)}`, 'muted') : null), el('span', { class: 'mono' }, g.root_path)),
            el('button', { class: 'btn btn-sm btn-danger', onclick: async () => { if (!(await confirmDialog({ title: 'Revoke this grant?', body: `${g.root_path} becomes inaccessible to PODA immediately.`, confirmLabel: 'Revoke', danger: true }))) return; await api(`/agent/grants/${encodeURIComponent(g.id)}`, { method: 'DELETE' }); toast('Grant revoked', 'ok'); refresh(); } }, 'Revoke'))));
        }),
        load(toolsBox, async () => {
          const r = await api('/agent/tools'); const tools = r.tools || [];
          if (!tools.length) return emptyState('No tools registered', 'The tool registry is empty.');
          return el('div', {}, ...tools.map((t) => el('div', { class: 'tool-row' }, el('div', { class: 'stack-sm', style: { gap: '2px', minWidth: 0 } }, el('div', { class: 'row' }, el('strong', { class: 'mono small' }, t.name), t.requires_confirmation ? pill('confirm', 'warn') : null, t.requires_grant ? pill('grant', 'accent') : null), el('span', { class: 'small muted' }, t.description || '')), el('div', { class: 'tool-state' }, pill(t.available ? 'available' : 'unavailable', t.available ? 'ok' : 'danger'), t.reason ? el('span', { class: 'faint small' }, t.reason) : null))));
        }),
        load(proposalsBox, async () => {
          const r = await api('/agent/proposals?status=pending'); const items = r.proposals || [];
          if (!items.length) return emptyState('Nothing pending', 'Proposals appear here when PODA wants to perform a side effect in chat.');
          return el('div', { class: 'stack-sm' }, ...items.map((p) => { const plan = typeof p.plan === 'object' ? p.plan : (() => { try { return JSON.parse(p.plan_json || '{}'); } catch { return {}; } })(); return el('div', { class: 'proposal' }, el('div', { class: 'row-between' }, el('strong', {}, plan.rationale || 'Proposed actions'), el('span', { class: 'faint small' }, fmtTime(p.created_at))), el('ol', {}, ...((plan.steps || []).map((s) => el('li', {}, s.summary || s.tool)))),
            el('div', { class: 'row' }, el('button', { class: 'btn btn-primary btn-sm', onclick: async () => { try { await api(`/agent/proposals/${p.id}/approve`, { method: 'POST' }); toast('Approved and executed', 'ok'); refresh(); } catch (err) { toast(errorDetail(err).message, 'danger'); } } }, 'Approve'), el('button', { class: 'btn btn-ghost btn-sm', onclick: async () => { await api(`/agent/proposals/${p.id}/reject`, { method: 'POST' }); refresh(); } }, 'Reject'))); }));
        }),
        load(receiptsBox, async () => {
          const r = await api('/agent/receipts?limit=50'); const items = r.receipts || [];
          if (!items.length) return emptyState('No actions recorded', 'When PODA performs a real action, its receipt (tool, target, outcome, verification) appears here.');
          return el('div', { class: 'timeline' }, ...items.map((rc) => el('div', { class: 'tl-item' }, el('span', { class: 'when' }, fmtTime(rc.finished_at || rc.started_at)),
            el('div', { class: 'what' }, el('div', { class: 'row' }, el('strong', { class: 'mono small' }, rc.tool), pill(rc.outcome, rc.outcome === 'success' ? 'ok' : rc.outcome === 'running' ? 'accent' : 'danger'), rc.verification ? el('span', { class: 'chip' }, rc.verification) : null, rc.approved_by_user ? pill('approved', 'lav') : null), rc.target ? el('span', { class: 'mono' }, rc.target) : null, rc.detail ? el('span', { class: 'small muted' }, String(rc.detail).slice(0, 220)) : null, rc.error ? el('span', { class: 'small', style: { color: 'var(--danger)' } }, rc.error) : null),
            el('span', { class: 'mono faint small' }, `#${String(rc.id).slice(0, 8)}`))));
        }),
      ]);
    }
    refresh();
  }


  route('addons', ({ view, inspector, setTitle, setInspectorTitle }) => {
    setTitle('Add-ons'); setInspectorTitle('Add-on details');
    $('#viewCrumb').textContent = 'Program tools and skill instructions';
    const skills = el('div', { id: 'saved-skills', class: 'stack' });
    const refreshSkills = window.PODAPace.mountSkills(skills);
    view.append(el('div', { class: 'screen stack' },
      el('header', { class: 'page-intro' }, el('h2', {}, 'Add tools and skills'),
        el('p', {}, 'Install a program tool to let PODA use an app, or save a skill to guide how it works.')),
      softwarePanel(refreshSkills), skills));
    inspector.append(el('p', { class: 'muted' }, 'Program tools run under your computer account. Each tool has a separate enable switch, and changes still require your approval.'));
  });

  // ---------- Software skills (CLI-Anything) ----------
  function splitArgs(text) {
    const out = []; let cur = ''; let q = null;
    for (const ch of String(text || '')) {
      if (q) { if (ch === q) q = null; else cur += ch; }
      else if (ch === '"' || ch === "'") q = ch;
      else if (/\s/.test(ch)) { if (cur) { out.push(cur); cur = ''; } }
      else cur += ch;
    }
    if (cur) out.push(cur);
    return out;
  }
  function softwarePanel(refreshSkills) {
    const catalogBox = el('div'); const detailBox = el('div'); const receiptsBox = el('div'); const sourcesBox = el('div');
    const settings = el('div', { class: 'stack-sm' });
    const wrap = el('div', { class: 'stack' },
      section('Program add-ons', null, settings),
      el('div', { class: 'addon-grid' }, section('Catalog', null, catalogBox), section('Add-on details', null, detailBox)),
      el('details', { class: 'card disclosure dev-only' }, el('summary', {}, 'Catalog sources and activity'),
        el('div', { class: 'disclosure-body stack' }, sourcesBox, receiptsBox)));
    let selected = null;
    let executionAllowed = false;
    let filterText = '';
    function drawSettings() {
      const toggle = el('button', { class: 'btn', type: 'button', 'aria-pressed': String(executionAllowed) },
        executionAllowed ? 'Turn off program add-ons' : 'Allow trusted program add-ons');
      toggle.onclick = async () => {
        const enable = !executionAllowed;
        if (enable && !(await confirmDialog({ title: 'Allow trusted program add-ons?',
          body: 'Program tools run as your computer user and can access what your account can access. Install and enable only tools you trust. PODA will still ask before running commands that make changes.', confirmLabel: 'Allow add-ons' }))) return;
        toggle.disabled = true;
        try {
          const result = await api('/software/execution', { method: 'PUT', body: { enabled: enable, confirm: enable } });
          executionAllowed = result.execution_allowed;
          toast(executionAllowed ? 'Program add-ons allowed.' : 'Program add-ons turned off.', 'ok');
          await refreshCatalog();
          if (selected) await showDetail(selected);
        } catch (err) { toast(errorDetail(err).message, 'danger'); }
        finally { toggle.disabled = false; }
      };
      settings.replaceChildren(el('div', { class: 'row-between' },
        el('p', { class: 'muted' }, executionAllowed ? 'You can install and enable individual program tools.' : 'Turn this on to install and use program tools. Skill instructions are always available.'), toggle));
    }
    async function downloadCatalog(button) {
      button.disabled = true; button.textContent = 'Downloading catalog…';
      try {
        await api('/software/catalog/download', { method: 'POST', body: { confirm: true } });
        toast('Add-on catalog downloaded.', 'ok');
        await refreshCatalog();
      } catch (err) { toast(errorDetail(err).message, 'danger'); }
      finally { button.disabled = false; button.textContent = 'Get add-on catalog'; }
    }
    const outcomePill = (o) => pill(o, o === 'succeeded' ? 'ok' : o === 'blocked' ? 'warn' : o === 'running' ? 'accent' : 'danger');
    async function runForm(name, h) {
      const input = el('input', { class: 'input mono', placeholder: '--help   or   info   or   project export --out out.svg' });
      const approve = el('input', { type: 'checkbox' });
      const out = el('div');
      const go = async () => {
        const args = splitArgs(input.value); out.innerHTML = ''; out.appendChild(skeleton(2));
        try {
          const r = await api(`/software/${encodeURIComponent(name)}/run`, { method: 'POST', body: { args, approve: approve.checked, timeout_s: 60 } });
          out.innerHTML = '';
          out.append(el('div', { class: 'row' }, outcomePill(r.receipt?.outcome), el('span', { class: 'small faint mono' }, r.verification || '')),
            r.result?.json ? jsonBox(r.result.json) : el('pre', { class: 'json' }, (r.result?.stdout || '') + (r.result?.stderr ? '\n' + r.result.stderr : '')));
        } catch (err) { out.innerHTML = ''; out.appendChild(errorNode(err)); }
        refreshReceipts();
      };
      input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); go(); } });
      return el('div', { class: 'stack-sm' }, el('div', { class: 'label' }, 'Run a subcommand'), input,
        el('div', { class: 'row' }, el('label', { class: 'check' }, approve, 'Approve if mutating'), el('button', { class: 'btn btn-sm btn-primary', onclick: go }, 'Run'),
          el('span', { class: 'small faint' }, h.allow_mutating ? 'mutating allowed for this harness' : 'read-only subcommands only until "allow mutating" is on')), out);
    }
    async function showDetail(name) {
      selected = name; detailBox.innerHTML = ''; detailBox.appendChild(skeleton(4));
      try {
        const h = await api(`/software/${encodeURIComponent(name)}`);
        if (selected !== name) return;
        detailBox.innerHTML = '';
        const toggles = el('div', { class: 'row' },
          el('label', { class: 'check' }, el('input', { type: 'checkbox', checked: !!h.enabled, disabled: !executionAllowed, onchange: (e) => setGrant(name, e.target.checked, h.allow_mutating) }), 'Use with PODA'),
          el('label', { class: 'check' }, el('input', { type: 'checkbox', checked: !!h.allow_mutating, disabled: !executionAllowed, onchange: (e) => setGrant(name, h.enabled || e.target.checked, e.target.checked) }), 'Allow commands that make changes'));
        const actions = el('div', { class: 'row' });
        if (!h.installed && h.install_cmd && ['pip', null].includes(h.package_manager || null)) {
          actions.append(el('button', { class: 'btn btn-sm btn-primary', type: 'button',
            onclick: (event) => installHarness(h, event.currentTarget) }, 'Install program tool'));
        } else if (h.installed) {
          actions.append(el('button', { class: 'btn btn-sm', type: 'button', onclick: () => uninstallHarness(h) }, 'Uninstall'));
        } else {
          actions.append(el('p', { class: 'small muted' }, 'Install this program tool from its publisher.'));
        }
        if (h.remote_skill || h.skill_path) {
          const save = el('button', { class: 'btn btn-sm', type: 'button' }, 'Save skill instructions');
          save.onclick = async () => {
            save.disabled = true;
            try {
              await api('/software/' + encodeURIComponent(name) + '/save-skill', { method: 'POST', body: { confirm: true } });
              toast('Skill saved. Turn it on under Saved skill instructions.', 'ok');
              refreshSkills();
              document.getElementById('saved-skills').scrollIntoView({ block: 'start' });
            } catch (err) { toast(errorDetail(err).message, 'danger'); }
            finally { save.disabled = false; }
          };
          actions.append(save);
        }
        const skill = el('details', { class: 'skill-drawer' }, el('summary', {}, 'View skill (SKILL.md)'), el('pre', { class: 'json skill-md' }, h.skill_md || '(no SKILL.md available)'));
        detailBox.append(el('div', { class: 'stack-sm' }, el('div', { class: 'row' }, el('strong', {}, h.display_name || h.name), pill(h.installed ? 'installed' : 'not installed', h.installed ? 'ok' : 'warn'), ...(h.enabled ? [pill('enabled', 'accent')] : []), el('span', { class: 'chip' }, h.category || 'other')),
          el('p', { class: 'small muted' }, h.description || ''), ...(h.requires ? [el('p', { class: 'small faint' }, 'Requires: ' + h.requires)] : []),
          el('div', { class: 'small faint mono dev-only' }, h.executable || h.entry_point), actions,
          h.installed ? toggles : null,
          h.skill_md ? skill : null,
          h.installed && h.enabled && executionAllowed ? el('details', { class: 'disclosure dev-only' },
            el('summary', {}, 'Run a command'), await runForm(name, h)) : null));
      } catch (err) { detailBox.innerHTML = ''; detailBox.appendChild(errorNode(err)); }
    }
    async function setGrant(name, enabled, allowMutating) {
      try { await api(`/software/${encodeURIComponent(name)}/grant`, { method: 'POST', body: { enabled, allow_mutating: allowMutating } }); toast(`${name}: ${enabled ? 'enabled' : 'disabled'}${allowMutating ? ', mutating allowed' : ''}`, 'ok'); }
      catch (err) { toast(errorDetail(err).message, 'danger'); }
      refreshCatalog(); showDetail(name);
    }
    async function installHarness(h, button) {
      if (!executionAllowed) {
        toast('Allow trusted program add-ons above to install this tool.', 'warn');
        settings.scrollIntoView({ block: 'center' });
        return;
      }
      if (!(await confirmDialog({ title: 'Install ' + (h.display_name || h.name) + '?',
        body: 'PODA may download this tool and its dependencies from GitHub and PyPI into a separate local environment.',
        confirmLabel: 'Install' }))) return;
      button.disabled = true; button.textContent = 'Installing…';
      try {
        const path = '/software/' + encodeURIComponent(h.name);
        const result = await api(path + '/install', { method: 'POST', body: { confirm: true, allow_network: true } });
        if (!result.ok) {
          detailBox.append(el('div', { class: 'notice notice-danger', role: 'alert' }, 'Installation failed. Check the program requirements and try again.',
            el('details', { class: 'dev-only' }, el('summary', {}, 'Install log'), el('pre', { class: 'json' }, (result.output || '').slice(-4000)))));
          return;
        }
        toast('Installed ' + (h.display_name || h.name) + '. Switch on Use with PODA to enable it.', 'ok');
        await refreshCatalog();
        await showDetail(h.name);
        refreshReceipts();
      } catch (err) { detailBox.append(errorNode(err)); }
      finally { button.disabled = false; button.textContent = 'Install program tool'; }
    }
    async function uninstallHarness(h) {
      if (!(await confirmDialog({ title: `Uninstall ${h.name}?`, body: 'Removes it from PODA\'s software venv.', confirmLabel: 'Uninstall', danger: true }))) return;
      try { const r = await api(`/software/${encodeURIComponent(h.name)}/uninstall`, { method: 'POST', body: { confirm: true } }); if (r.ok) toast(`Uninstalled ${h.name}`, 'ok'); else toast('Uninstall did not finish.', 'danger'); } catch (err) { toast(errorDetail(err).message, 'danger'); }
      refreshCatalog(); showDetail(h.name); refreshReceipts();
    }
    async function refreshCatalog() {
      await load(catalogBox, async () => {
        const r = await api('/software');
        const all = Object.values(r.groups || {}).flat();
        executionAllowed = !!r.execution_allowed;
        drawSettings();
        const catalog = el('button', { class: 'btn btn-sm', type: 'button', onclick: (e) => downloadCatalog(e.currentTarget) }, 'Get add-on catalog');
        const head = el('div', { class: 'row-between' },
          el('span', { class: 'muted small' }, all.length ? all.length + ' available · ' + r.installed.length + ' installed' : 'Browse tools from CLI-Anything'),
          catalog);
        if (!all.length) return el('div', { class: 'stack-sm' }, head,
          emptyState('No add-ons downloaded', 'Get the catalog to see which program tools and skills are available.'));
        const filter = el('input', { class: 'input', value: filterText, placeholder: 'Search add-ons', 'aria-label': 'Search add-ons' });
        const list = el('div', { class: 'sw-list' });
        const render = () => {
          filterText = filter.value;
          const q = filterText.trim().toLowerCase();
          list.innerHTML = '';
          all.filter((h) => !q || [h.name, h.display_name, h.category, h.description].join(' ').toLowerCase().includes(q)).slice(0, 120).forEach((h) => {
            list.appendChild(el('button', { class: 'sw-row' + (selected === h.name ? ' active' : ''), onclick: () => { showDetail(h.name); render(); } },
              el('div', { class: 'row' }, el('strong', {}, h.display_name || h.name), el('span', { class: 'chip' }, h.category || 'other'),
                pill(h.installed ? 'installed' : 'not installed', h.installed ? 'ok' : 'faint'), ...(h.enabled ? [pill(h.allow_mutating ? 'enabled · mutating' : 'enabled · read-only', 'accent')] : [])),
              el('div', { class: 'small muted' }, h.description || ''), ...(h.requires ? [el('div', { class: 'small faint' }, 'Requires: ' + h.requires)] : [])));
          });
          if (!list.children.length) list.appendChild(emptyState('No match', 'Try another filter.'));
        };
        filter.addEventListener('input', render); render();
        return el('div', { class: 'stack-sm' }, head, filter, list);
      });
    }
    async function refreshReceipts() {
      await load(receiptsBox, async () => {
        const r = await api('/software/receipts?limit=30'); const items = r.receipts || [];
        if (!items.length) return emptyState('No software actions yet', 'Installs and harness runs appear here with their verification.');
        return el('div', { class: 'timeline' }, ...items.map((rc) => el('div', { class: 'tl-item' }, el('span', { class: 'when' }, fmtTime(rc.finished_at || rc.started_at)),
          el('div', { class: 'what' }, el('div', { class: 'row' }, el('strong', { class: 'mono small' }, rc.tool), outcomePill(rc.outcome), el('span', { class: 'small muted' }, rc.target || '')), el('div', { class: 'small faint' }, rc.verification || rc.error || '')))));
      });
    }
    async function refreshSources() {
      await load(sourcesBox, async () => {
        const r = await api('/software');
        const ta = el('textarea', { class: 'input mono', rows: 3 }, (r.sources || []).join('\n'));
        return el('div', { class: 'stack-sm' }, el('div', { class: 'small faint' }, `Software venv: ${r.venv} ${r.venv_exists ? '(exists)' : '(created on first install)'}`), ta,
          el('button', { class: 'btn btn-sm', onclick: async () => { try { await api('/software/sources', { method: 'POST', body: { paths: ta.value.split('\n').map((s) => s.trim()).filter(Boolean) } }); toast('Sources updated', 'ok'); refreshCatalog(); } catch (err) { toast(errorDetail(err).message, 'danger'); } } }, 'Save sources'));
      });
    }
    refreshCatalog(); refreshReceipts(); refreshSources();
    detailBox.appendChild(emptyState('Choose an add-on', 'Select a program to see what it does and how to use it.'));
    return wrap;
  }

  // =====================================================================
  // Messages connections and monitored conversations
  route('messages', async ({ view, inspector, setTitle, setInspectorTitle }) => {
    setTitle('Messages'); setInspectorTitle('Conversation permissions'); $('#viewCrumb').textContent = 'Access · commands · notifications';
    inspector.replaceChildren(el('p',{class:'small muted'},'PODA sends through your own account. Other participants see your messages, command prefixes, and PODA replies. Contact names require macOS Contacts permission.'));
    const box=el('div',{class:'stack'}); view.append(el('div',{class:'screen stack'},box));
    let activeSettingsGroup='Apple Messages';
    const label=(name,node)=>el('label',{class:'field'},el('span',{class:'label'},name),node);
    async function refresh(){
      const [state,monitorData]=await Promise.all([api('/messaging/status'),api('/messaging/monitors/config')]);
      box.replaceChildren();
      for(const provider of ['apple','groupme']){
        const saved=state.access[provider]||{chats:[],read:false,write:false};
        const channel=state.channels?.find(c=>c.id===provider);
        // Persisted recipient names are enough to paint the selected list.
        // A full 10k-message database scan here made Messages and the
        // Daily Automation recipient settings appear to hang.
        const selected=new Map((saved.chats||[]).map(id=>[id,(saved.labels||{})[id]||id]));
        const chosen=el('div',{class:'stack-sm'}),found=el('div',{class:'stack-sm'});
        const search=el('input',{class:'input',placeholder:'Search contact name, phone number, or conversation', 'aria-label':`${provider} conversation search`});
        const read=el('input',{type:'checkbox',checked:!!saved.read}),write=el('input',{type:'checkbox',checked:!!saved.write});
        const all=el('input',{type:'checkbox',checked:!!saved.all_chats});
        const showSelected=()=>{chosen.replaceChildren(...[...selected].map(([id,name])=>el('div',{class:'row'},el('span',{},name),el('button',{class:'btn btn-sm',type:'button',onclick:()=>{selected.delete(id);showSelected();}},'Remove'))));};
        const searchNow=async()=>{try{
          const data=await api(`/messaging/${provider}/conversations?query=${encodeURIComponent(search.value)}&limit=25`);
          found.replaceChildren(...data.conversations.map(c=>el('div',{class:'row'},el('span',{},c.name+(c.participants?' · '+c.participants:'')),el('button',{class:'btn btn-sm',type:'button',onclick:()=>{selected.set(c.id,c.name);showSelected();}},'Add'))));
          if(!data.conversations.length)found.replaceChildren(el('p',{class:'small muted'},'No matching conversations.'));
        }catch(e){found.replaceChildren(errorNode(e));}};
        let timer;search.oninput=()=>{clearTimeout(timer);if(search.value.trim())timer=setTimeout(searchNow,300);else found.replaceChildren();};
        const body=el('div',{class:'stack-sm'},el('p',{class:'small muted'},provider==='apple'?'Messages and Contacts permissions may be requested by macOS. PODA sends from your signed-in account.':'GroupMe sees messages on its servers. A developer access token is required.'));
        if(channel)body.append(el('p',{class:'small muted'},'Channel: '+channel.status.replace(/_/g,' ')+' · '+channel.selected_count+' saved conversations · '+channel.max_message+' character send limit'));
        if(provider==='groupme'){
          const token=el('input',{class:'input',type:'password',placeholder:'GroupMe access token',autocomplete:'off'});
          body.append(el('div',{class:'row'},token,el('button',{class:'btn',onclick:async()=>{try{await api('/messaging/groupme/connect',{method:'POST',body:{token:token.value}});token.value='';refresh();}catch(e){toast(errorDetail(e).message,'danger');}}},state.groupme_connected?'Replace token':'Connect'),state.groupme_connected?el('button',{class:'btn btn-danger',onclick:async()=>{await api('/messaging/groupme/connect',{method:'DELETE'});refresh();}},'Disconnect'):null));
        }
        body.append(el('label',{class:'check'},all,'Allow access to all conversations'),el('div',{class:'row'},el('label',{class:'check'},read,'Allow reading'),el('label',{class:'check'},write,'Allow sending as me')),
          label('Search and add conversations',search),found,el('strong',{},'Selected conversations'),chosen,
          el('button',{class:'btn btn-primary',onclick:async()=>{
            if(all.checked && !(await confirmDialog({title:'Allow all conversations?',body:'PODA can access every conversation in this account according to the read and send options you selected. Sending uses your account.',confirmLabel:'Save access',danger:true})))return;
            try{await api(`/messaging/${provider}/access`,{method:'PUT',body:{chats:[...selected.keys()],read:read.checked,write:write.checked,all_chats:all.checked}});toast('Access saved.','ok');refresh();}catch(e){toast(errorDetail(e).message,'danger');}
          }},'Save access'));
        showSelected();box.append(section(provider==='apple'?'Apple Messages':'GroupMe',saved.all_chats?'All conversations':`${selected.size} selected`,body));
      }
      const monitorBody=el('div',{class:'stack-sm'},el('p',{class:'small muted'},'Choose each conversation to monitor. Only messages beginning with the prefix from an allowed sender trigger PODA. PODA replies as you, beginning with [PODA]:. Other people in the chat can see the command and reply.'));
      const provider=el('select',{class:'input'},el('option',{value:'apple'},'Apple Messages'),el('option',{value:'groupme'},'GroupMe'));
      const query=el('input',{class:'input',placeholder:'Search conversation name or number'}),results=el('div',{class:'stack-sm'}),choice=el('select',{class:'input','aria-label':'Conversation to monitor'},el('option',{value:''},'Search and select a conversation'));
      const prefix=el('input',{class:'input',value:'/PODA'}),senders=el('input',{class:'input',value:'self',placeholder:'self, +15551234567'});
      const requirePrefix=el('input',{type:'checkbox',checked:true}),calendarEdit=el('input',{type:'checkbox'});
      requirePrefix.onchange=()=>{prefix.disabled=!requirePrefix.checked;};
      const agenda=el('input',{type:'checkbox',checked:true}),calendar=el('input',{type:'checkbox'}),code=el('input',{type:'checkbox'}),root=el('input',{class:'input',placeholder:'Absolute path to an edit-granted project folder'});
      let timer;query.oninput=()=>{clearTimeout(timer);if(!query.value.trim()){results.replaceChildren();return;}timer=setTimeout(async()=>{try{const data=await api(`/messaging/${provider.value}/conversations?query=${encodeURIComponent(query.value)}&limit=25`);results.replaceChildren(...data.conversations.map(c=>el('button',{class:'btn btn-sm',type:'button',onclick:()=>{choice.replaceChildren(el('option',{value:c.id},c.name));results.replaceChildren();}},c.name+(c.participants?' · '+c.participants:''))));}catch(e){results.replaceChildren(errorNode(e));}},300);};
      monitorBody.append(label('Provider',provider),label('Find a conversation',query),results,label('Selected conversation',choice),el('label',{class:'check'},requirePrefix,'Require a code word'),label('Command prefix',prefix),el('p',{class:'small muted'},'With code words off, every new text from an allowed sender prompts PODA. PODA-marked messages are always ignored.'),label('Allowed senders (self or exact numbers / email addresses, comma separated)',senders),
        el('p',{class:'small muted'},'Only self is allowed by default. Adding other senders lets them use enabled capabilities under your account. GroupMe sender identifiers are GroupMe user IDs.'),
        el('label',{class:'check'},agenda,'Allow reading the selected calendar'),el('label',{class:'check'},calendar,'Allow adding calendar events'),el('label',{class:'check'},calendarEdit,'Allow editing existing calendar events'),el('label',{class:'check'},code,'Allow reading and editing code within one granted project folder'),label('Project folder (required for code)',root),
        el('button',{class:'btn btn-primary',onclick:async()=>{
          if(!choice.value){toast('Search for and choose a conversation.','warn');return;}
          if(!(await confirmDialog({title:'Enable commands in this conversation?',body:'Allowed senders can trigger the selected actions and replies will be sent from your account. A prefix is not a password. Other participants can see messages.',confirmLabel:'Enable commands',danger:true})))return;
          try{await api('/messaging/monitors/config',{method:'PUT',body:{enabled:true,provider:provider.value,chat_id:choice.value,prefix:prefix.value,senders:senders.value.split(',').map(x=>x.trim()).filter(Boolean),agenda:agenda.checked,calendar:calendar.checked,calendar_edit:calendarEdit.checked,require_prefix:requirePrefix.checked,coding_root:code.checked?root.value:'',confirm:true}});toast('Conversation monitoring enabled.','ok');refresh();}catch(e){toast(errorDetail(e).message,'danger');}
        }},'Add monitored conversation'));
      for(const m of monitorData.monitors||[]){monitorBody.append(el('div',{class:'row'},el('span',{},`${m.provider} · ${m.name || m.chat_id} · ${m.require_prefix===false?'Every allowed message':m.prefix} · ${m.senders.join(', ')}`),el('button',{class:'btn',onclick:()=>{provider.value=m.provider;choice.replaceChildren(el('option',{value:m.chat_id},m.name||m.chat_id));prefix.value=m.prefix;requirePrefix.checked=m.require_prefix!==false;prefix.disabled=!requirePrefix.checked;senders.value=m.senders.join(', ');agenda.checked=m.agenda!==false;calendar.checked=!!m.calendar;calendarEdit.checked=!!m.calendar_edit;code.checked=!!m.coding_root;root.value=m.coding_root||'';choice.scrollIntoView({block:'center'});}},'Edit'),el('button',{class:'btn btn-danger',onclick:async()=>{await api('/messaging/monitors/config',{method:'PUT',body:{enabled:false,provider:m.provider,chat_id:m.chat_id}});refresh();}},'Stop monitoring')));}
      if(state.remote?.enabled)monitorBody.append(el('div',{class:'row'},el('span',{},'A legacy key-based remote command is still active.'),el('button',{class:'btn btn-danger',onclick:async()=>{await api('/messaging/remote/config',{method:'PUT',body:{enabled:false}});refresh();}},'Turn off legacy access')));
      box.append(section('Talk to PODA in a conversation',`${(monitorData.monitors||[]).length} monitored`,monitorBody));
      const notifyState=state.notifications||{}, notifyBox=el('div',{class:'stack-sm'},el('p',{class:'small muted'},'Select a permitted conversation for event reminders and coding-response alerts. Everyone in that conversation can see them.'));
      const np=el('select',{class:'input'},el('option',{value:'apple'},'Apple Messages'),el('option',{value:'groupme'},'GroupMe'));
      const nq=el('input',{class:'input',placeholder:'Search a notification conversation'}),nr=el('div',{class:'stack-sm'}),nc=el('select',{class:'input'},el('option',{value:notifyState.chat_id||''},notifyState.chat_id||'Choose a conversation'));
      let nt;nq.oninput=()=>{clearTimeout(nt);if(!nq.value.trim()){nr.replaceChildren();return;}nt=setTimeout(async()=>{try{const data=await api(`/messaging/${np.value}/conversations?query=${encodeURIComponent(nq.value)}&limit=25`);nr.replaceChildren(...data.conversations.map(c=>el('button',{class:'btn btn-sm',onclick:()=>{nc.replaceChildren(el('option',{value:c.id},c.name));nr.replaceChildren();}},c.name)));}catch(e){nr.replaceChildren(errorNode(e));}},300);};
      np.value=notifyState.provider||'apple';const coding=el('input',{type:'checkbox',checked:!!notifyState.coding}),reminders=el('input',{type:'checkbox',checked:!!notifyState.reminders}),minutes=el('input',{class:'input',type:'number',min:'1',max:'180',value:String(notifyState.minutes||10)}),zone=el('input',{class:'input',value:notifyState.timezone||Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC'});
      notifyBox.append(np,nq,nr,nc,el('label',{class:'check'},coding,'Coding response finished'),el('label',{class:'check'},reminders,'Upcoming calendar events'),label('Minutes before event',minutes),label('Calendar time zone',zone),el('div',{class:'row'},el('button',{class:'btn btn-primary',onclick:async()=>{if(!(await confirmDialog({title:'Enable message notifications?',body:'PODA will send selected notifications from your account to this conversation. All participants can see them.',confirmLabel:'Save notifications'})))return;try{await api('/messaging/notifications/config',{method:'PUT',body:{enabled:true,provider:np.value,chat_id:nc.value,coding:coding.checked,reminders:reminders.checked,minutes:Number(minutes.value),timezone:zone.value}});toast('Notifications saved.','ok');refresh();}catch(e){toast(errorDetail(e).message,'danger');}}},'Save notifications'),notifyState.enabled?el('button',{class:'btn btn-danger',onclick:async()=>{await api('/messaging/notifications/config',{method:'PUT',body:{enabled:false}});refresh();}},'Turn off'):null));
      box.append(section('Text notifications',notifyState.enabled?'On':'Off',notifyBox));
      const background=el('div',{class:'stack-sm'},el('p',{class:'small muted'},'PODA keeps the Mac from idle sleep while running, but cannot work when actually asleep, shut down, or offline.'));
      if(window.podaDesktop?.shutdown)background.append(el('button',{class:'btn btn-danger',onclick:async()=>{if(await confirmDialog({title:'Shut down PODA?',body:'Remote commands and scheduled work stop until PODA is reopened.',confirmLabel:'Shut down',danger:true}))await window.podaDesktop.shutdown();}},'Shut down PODA'));
      box.append(section('Background operation',null,background));
      box.append(section('Other messaging apps',null,el('p',{class:'small muted'},state.supported.whatsapp+' '+state.supported.instagram)));
      const groups=['Apple Messages','GroupMe','Talk to PODA in a conversation','Text notifications','Background operation','Other messaging apps'];
      const pages=Array.from(box.children);
      const tabs=el('div',{class:'messages-settings-tabs',role:'tablist','aria-label':'Messages settings'});
      const selectSettings=(name)=>{
        activeSettingsGroup=name;
        pages.forEach((page,index)=>{page.hidden=groups[index]!==name;});
        for(const tab of tabs.children)tab.setAttribute('aria-selected',String(tab.dataset.category===name));
      };
      groups.forEach(name=>tabs.append(el('button',{class:'daily-editor-tab',type:'button',
        role:'tab','data-category':name,onclick:()=>selectSettings(name)},name)));
      box.prepend(tabs);
      selectSettings(activeSettingsGroup);
    }
    try{await refresh();}catch(e){box.replaceChildren(errorNode(e));}
  });

  // PRIVACY
  // =====================================================================
  async function renderPrivacyAccess({ view, inspector, setTitle, setInspectorTitle }) {
    setTitle('Access'); setInspectorTitle('Threat model'); $('#viewCrumb').textContent = 'What is protected, and what is not';
    const encBox = el('div'); const connBox = el('div'); const egressBox = el('div'); const backupBox = el('div'); const retentionBox = el('div');
    view.appendChild(el('div', { class: 'screen stack' },
      
      el('div', { class: 'grid-2' }, section('Encryption at rest', null, encBox), section('Connections and file roots', 'one button revokes each', connBox)),
      section('Outbound network audit', 'only metadata is logged, never bodies or tokens', egressBox),
      el('div', { class: 'grid-2' }, section('Backups and export', null, backupBox), section('Retention', null, retentionBox))));

    async function refresh() {
      let s;
      try { s = await api('/privacy/status'); } catch (err) { encBox.innerHTML = ''; encBox.appendChild(errorNode(err)); return; }
      inspector.innerHTML = '';
      inspector.append(el('div', { class: 'threat' }, el('h3', {}, 'Protected'), el('ul', { class: 'ok' }, ...(s.threat_model?.protected || []).map((t) => el('li', {}, t))), el('h3', {}, 'Not protected'), el('ul', { class: 'no' }, ...(s.threat_model?.not_protected || []).map((t) => el('li', {}, t)))),
        el('p', { class: 'small faint' }, 'Privacy from remote services and casual file access can be engineered. Invisibility to every program on the same Mac cannot be promised.'));
      const e = s.encryption || {};
      encBox.innerHTML = '';
      encBox.append(el('div', { class: 'row' }, pill(e.database_encrypted_on_disk ? 'SQLCipher encrypted on disk' : 'NOT encrypted on disk', e.database_encrypted_on_disk ? 'ok' : 'danger'), e.key_source ? pill(`key: ${e.key_source}`, 'muted') : null),
        kv([['SQLCipher module', yesNo(e.sqlcipher_module)], ['Key error', e.key_error], ['Policy', e.policy], ['File mode', e.file_mode], ['Data directory', s.data_dir], ['Directory mode', s.data_dir_mode], ['Messages', s.counts?.messages], ['Memory nodes', s.counts?.memory_nodes], ['Embeddings', s.counts?.memory_embeddings], ['Receipts', s.counts?.action_receipts]]));
      const notion = s.connections?.notion || {};
      connBox.innerHTML = '';
      connBox.append(el('div', { class: 'row-between' }, el('div', { class: 'row' }, el('strong', {}, 'Notion'), statusPill(notion.status), notion.database_title ? el('span', { class: 'small muted' }, notion.database_title) : null), el('button', { class: 'btn btn-sm btn-danger', disabled: !notion.token_storage, onclick: async () => { if (!(await confirmDialog({ title: 'Disconnect Notion and revoke its token?', confirmLabel: 'Revoke', danger: true }))) return; await api('/notion/disconnect', { method: 'POST' }); toast('Notion revoked', 'ok'); refresh(); } }, 'Revoke')),
        el('div', { class: 'small faint' }, `Scopes: read ${notion.can_read_content ? 'yes' : 'no'} · insert ${notion.can_insert_content ? 'yes' : 'no'} · update ${notion.can_update_content ? 'yes' : 'no'} · only api.notion.com is allowlisted`),
        el('div', { class: 'divider' }), (() => { const box = el('div', { class: 'stack-sm' }, el('strong', {}, 'Mail accounts')); api('/mail/status').then((ms) => { const accounts = ms.accounts || []; if (!accounts.length) { box.appendChild(el('p', { class: 'faint small' }, 'None connected. PODA cannot read any mail.')); return; } for (const a of accounts) box.appendChild(el('div', { class: 'row-between' }, el('div', { class: 'row' }, el('span', { class: 'small' }, a.account_name), pill(a.provider === 'outlook_classic' ? 'Classic Outlook' : a.provider === 'apple_mail' ? 'Apple Mail' : 'Gmail IMAP', 'muted'), pill('read', 'ok'), a.allow_modify ? pill('edits', 'warn') : null, a.allow_send ? pill('send', 'danger') : null), el('button', { class: 'btn btn-sm btn-danger', onclick: async () => { if (!(await confirmDialog({ title: `Revoke mail access for ${a.account_name}?`, confirmLabel: 'Revoke', danger: true }))) return; await api(`/mail/accounts/${encodeURIComponent(a.id)}`, { method: 'DELETE' }); toast('Mail account revoked', 'ok'); refresh(); } }, 'Revoke'))); }).catch((err) => box.appendChild(el('p', { class: 'faint small' }, `Mail connector unavailable: ${errorDetail(err).message}`))); return box; })(),
        el('div', { class: 'divider' }), el('strong', {}, 'Authorized file roots'),
        (s.file_grants || []).length ? el('div', { class: 'stack-sm' }, ...s.file_grants.map((g) => el('div', { class: 'row-between' }, el('span', { class: 'mono small' }, g.root_path), el('div', { class: 'row' }, pill(g.mode, 'accent'), el('button', { class: 'btn btn-sm btn-ghost', onclick: async () => { await api(`/agent/grants/${encodeURIComponent(g.id)}`, { method: 'DELETE' }); refresh(); } }, 'Revoke'))))) : el('p', { class: 'faint small' }, 'None. PODA cannot touch user files.'),
        el('div', { class: 'divider' }), el('div', { class: 'row-between' }, el('div', {}, el('strong', {}, 'Offline mode'), el('div', { class: 'faint small' }, 'Blocks every external connector. Chat and memory keep working locally.')), (() => { const sw = el('button', { class: 'switch', role: 'switch', 'aria-checked': s.egress?.offline_mode ? 'true' : 'false', 'aria-label': 'Offline mode' }); sw.onclick = async () => { const next = sw.getAttribute('aria-checked') !== 'true'; await api('/privacy/offline', { method: 'POST', body: { enabled: next } }); sw.setAttribute('aria-checked', String(next)); toast(`Offline mode ${next ? 'on' : 'off'}`, 'ok'); }; return sw; })()));
      await load(egressBox, async () => {
        const r = await api('/privacy/egress?limit=60');
        const hosts = r.summary?.hosts || [];
        const out = el('div', { class: 'stack-sm' }, el('div', { class: 'row' }, ...Object.entries(r.summary?.allowlist || {}).map(([svc, hs]) => el('span', { class: 'chip' }, `${svc} `, el('b', {}, hs.join(', '))))));
        if (!hosts.length) out.appendChild(emptyState('No outbound requests recorded', 'PODA has not contacted any external service.'));
        else {
          const table = el('table', { class: 'table' }, el('thead', {}, el('tr', {}, el('th', {}, 'Host'), el('th', {}, 'Connector'), el('th', {}, 'Requests'), el('th', {}, 'Blocked'), el('th', {}, 'Last'))));
          table.appendChild(el('tbody', {}, ...hosts.map((h) => el('tr', {}, el('td', { class: 'mono' }, h.host), el('td', {}, h.service), el('td', { class: 'num' }, h.requests), el('td', { class: 'num' }, h.blocked || 0), el('td', { class: 'small faint' }, fmtTime(h.last_ts))))));
          out.appendChild(table);
          const recent = r.recent || [];
          if (recent.length) out.appendChild(el('details', { class: 'thought-panel' }, el('summary', {}, `Recent requests (${recent.length})`), el('pre', {}, recent.slice(0, 60).map((x) => `${x.ts}  ${x.method} ${x.host}${x.path}  ${x.status ?? 'blocked'}  ${x.duration_ms ?? ''}ms`).join('\n'))));
        }
        return out;
      });
      backupBox.innerHTML = '';
      const backups = s.backups || [];
      backupBox.append(el('div', { class: 'row' },
        el('button', { class: 'btn btn-primary', onclick: async () => { try { const r = await api('/privacy/backup', { method: 'POST' }); toast(`Encrypted backup written (${fmtBytes(r.bytes)})`, 'ok'); refresh(); } catch (err) { toast(errorDetail(err).message, 'danger'); } } }, 'Create encrypted backup'),
        el('button', { class: 'btn', onclick: async () => { if (!(await confirmDialog({ title: 'Export a plaintext copy?', body: 'The export is NOT encrypted. It is written with 0600 permissions into the backups folder for your own inspection. Delete it when done.', confirmLabel: 'Export plaintext', danger: true }))) return; try { const r = await api('/privacy/export', { method: 'POST' }); toast(`Plaintext export: ${r.path}`, 'ok', 7000); } catch (err) { toast(errorDetail(err).message, 'danger'); } } }, 'Export plaintext copy')),
        el('p', { class: 'small faint' }, 'Backups are AES-256-GCM files keyed by a separate operating system credential, so they can be restored onto a fresh install.'),
        backups.length ? el('div', { class: 'stack-sm' }, ...backups.map((b) => el('div', { class: 'row-between', style: { padding: '6px 0', borderBottom: '1px solid var(--line-0)' } }, el('div', {}, el('div', { class: 'mono small' }, b.filename), el('div', { class: 'faint small' }, `${fmtBytes(b.bytes)} · v${b.version || ''} · ${b.created_at || ''}`)),
          el('button', { class: 'btn btn-sm btn-danger', onclick: async () => { if (!(await confirmDialog({ title: 'Restore this backup?', body: 'The live database is replaced. The current database is saved first as a safety copy. Type RESTORE to continue.', confirmLabel: 'Restore', danger: true, requireText: 'RESTORE' }))) return; try { const r = await api('/privacy/restore', { method: 'POST', body: { filename: b.filename, confirm: true } }); toast(`Restored ${r.memory_nodes} memory nodes. Reload PODA.`, 'ok', 8000); } catch (err) { toast(errorDetail(err).message, 'danger', 8000); } } }, 'Restore')))) : el('p', { class: 'faint small' }, 'No encrypted backups yet.'));
      retentionBox.innerHTML = '';
      const before = el('input', { class: 'input', type: 'date', 'aria-label': 'Delete messages before' });
      retentionBox.append(el('div', { class: 'field' }, el('label', { class: 'label' }, 'Delete chat messages and their linked memories created before'), before, el('div', { class: 'help' }, 'Removes the source messages and the visible memory nodes that mirror them. Durable memories you committed by hand are kept.')),
        el('div', { class: 'row' },
          el('button', { class: 'btn btn-danger', onclick: async () => { if (!before.value) return toast('Choose a date first.', 'warn'); if (!(await confirmDialog({ title: `Delete messages before ${before.value}?`, body: 'This cannot be undone except from a backup.', confirmLabel: 'Delete', danger: true }))) return; try { const r = await api('/privacy/retention', { method: 'POST', body: { delete_messages_before: before.value } }); toast(`Removed ${r.removed?.messages_and_linked_memories ?? 0} messages`, 'ok'); refresh(); } catch (err) { toast(errorDetail(err).message, 'danger'); } } }, 'Delete old messages'),
          el('button', { class: 'btn', onclick: async () => { try { await api('/privacy/retention', { method: 'POST', body: { delete_egress_log: true } }); toast('Egress log cleared', 'ok'); refresh(); } catch (err) { toast(errorDetail(err).message, 'danger'); } } }, 'Clear network log')));
    }
    refresh();
  }

  async function renderAccess(ctx) {
    const {view,inspector,setTitle,setInspectorTitle}=ctx;
    setTitle('Access'); setInspectorTitle('Access details');
    const master=el('div',{class:'stack-sm'});
    const body=el('div');
    const fileTab=el('button',{class:'btn btn-primary',type:'button'},'Local files & tools');
    const privacyTab=el('button',{class:'btn',type:'button'},'Privacy & connections');
    view.append(el('div',{class:'screen stack'},section('Broad local access','Master local permission',master),
      el('div',{class:'row'},fileTab,privacyTab),body));
    async function refreshMaster(){
      await load(master,async()=>{
        const state=await api('/privacy/status');
        const sw=el('button',{class:'switch',role:'switch','aria-label':'Broad local access','aria-checked':String(Boolean(state.broad_access))});
        sw.onclick=async()=>{
          const enabled=sw.getAttribute('aria-checked')!=='true';
          if(enabled&&!await confirmDialog({title:'Enable broad local access?',body:'Allow routine local file creation and backed-up text edits wherever your OS account permits. Moving files, recoverable Trash, overwrites and program execution still require approval. You may remember scoped move/Trash approvals for 15 minutes or this chat. Connected services and system permissions are separate.',confirmLabel:'Enable broad local access'}))return;
          try{await api('/privacy/broad-access',{method:'POST',body:{enabled,confirm:enabled}});await refreshMaster();await select(active);}
          catch(e){toast(errorDetail(e).message,'danger');}
        };
        return el('div',{class:'stack-sm'},el('div',{class:'row-between'},el('div',{},el('strong',{},state.broad_access?'Broad local access enabled':'Broad local access disabled'),el('p',{class:'small muted'},'Routine local file edits · serious actions require approval · OS permissions still apply')),sw),
          el('p',{class:'small muted'},'Turning this off revokes remembered local approvals. It does not cancel an already-running external program. Internet access remains independently controlled.'));
      });
    }
    let active='files';
    async function select(tab){
      active=tab;fileTab.className='btn '+(tab==='files'?'btn-primary':'');privacyTab.className='btn '+(tab==='privacy'?'btn-primary':'');
      body.replaceChildren();inspector.replaceChildren();
      const child={...ctx,view:body};
      if(tab==='files')await renderFileAccess(child);else await renderPrivacyAccess(child);
    }
    fileTab.onclick=()=>select('files');privacyTab.onclick=()=>select('privacy');
    await refreshMaster();await select(location.hash.startsWith('#/privacy')?'privacy':'files');
  }
  route('access',renderAccess);
  route('files',renderAccess);
  route('privacy',renderAccess);

  // =====================================================================
  // SYSTEM
  // =====================================================================
  route('system', async ({ view, inspector, setTitle, setInspectorTitle }) => {
    setTitle('System'); setInspectorTitle('System details'); $('#viewCrumb').textContent = 'Models and this computer';
    const hwBox = el('div'); const modelsBox = el('div'); const benchBox = el('div'); const ledgerBox = el('div'); const managerBox = el('div'); const adaptiveBox = el('div');
    view.appendChild(el('div', { class: 'screen stack' }, section('Adaptive model routing', 'local performance feedback', adaptiveBox), section('Model installer and profile selection', 'local llama.cpp', managerBox), section('This computer', null, hwBox), section('Model profiles', 'selected only from installed models', modelsBox), section('Benchmarks', 'measured on this hardware', benchBox), section('Capability ledger', 'live and persisted', ledgerBox)));
    const read = (path) => api(path, { signal: AbortSignal.timeout(20000) });
    const modelReport = read('/system/models');
    async function drawAdaptive() {
      await load(adaptiveBox, async () => {
        const state = await api('/system/adaptive-routing');
        const toggle = el('input',{type:'checkbox',checked:state.enabled});
        toggle.onchange=async()=>{try{await api('/system/adaptive-routing',{method:'PUT',body:{enabled:toggle.checked}});}catch(e){toggle.checked=!toggle.checked;toast(errorDetail(e).message,'danger');}};
        const list = el('div',{class:'stack-sm'});
        for(const t of state.traces||[]){
          const rate=async helpful=>{try{await api('/system/adaptive-routing/'+encodeURIComponent(t.id)+'/feedback',{method:'PUT',body:{helpful}});drawAdaptive();}catch(e){toast(errorDetail(e).message,'danger');}};
          list.append(el('div',{class:'row',style:{flexWrap:'wrap'}},
            el('span',{class:'small'},fmtTime(t.created_at)+' · '+(t.scheduled?'automation':'chat')+' · '+t.category+' · '+t.profile+' · '+t.model+' · '+(t.elapsed_ms/1000).toFixed(1)+'s · first token '+(t.first_token_ms==null?'n/a':(t.first_token_ms/1000).toFixed(1)+'s')+' · '+t.tool_count+' tools / '+t.tool_failures+' unsuccessful · '+(t.completed?'completed':'incomplete')),
            el('button',{type:'button',class:'btn btn-sm',onclick:()=>rate(true),'aria-pressed':String(t.rating===1)},'Helpful'),
            el('button',{type:'button',class:'btn btn-sm',onclick:()=>rate(false),'aria-pressed':String(t.rating===0)},'Not helpful')));
        }
        return el('div',{class:'stack-sm'},el('label',{class:'check'},toggle,'Use feedback-based routing for ordinary Auto/Balanced chat'),
          el('p',{class:'small muted'},'At least five rated runs per candidate model, high observed helpfulness and a meaningful speed advantage are required. Coding, vision, connected data and explicit modes are not downgraded. Traces contain no conversation text.'),
          el('div',{class:'row'},el('button',{class:'btn btn-sm',onclick:drawAdaptive},'Refresh'),
            el('button',{class:'btn btn-sm',onclick:async()=>{if(await confirmDialog({title:'Clear routing history?',body:'Remove local performance observations and feedback.'})){await api('/system/adaptive-routing',{method:'DELETE'});drawAdaptive();}}},'Clear traces')),
          list);
      });
    }
    drawAdaptive();
    load(hwBox, async () => {
      const h = await read('/system/hardware');
      return el('div', { class: 'stack-sm' }, el('div', { class: 'stats' }, ...[[h.chip || 'unknown', 'chip'], [`${h.unified_memory_gb ?? h.ram_total_gb} GB`, h.unified_memory_gb == null ? 'physical RAM' : 'unified memory'], [h.gpu_memory_dedicated_gb==null ? 'shared / unavailable' : h.gpu_memory_dedicated_gb+' GB','dedicated VRAM'], [`${h.disk_free_gb} GB`, 'disk free'], [h.gpu || h.metal || 'unavailable', 'graphics'], [h.inference?.version || (h.inference?.reachable ? 'reachable' : 'unreachable'), 'llama.cpp']].map(([v, k]) => el('div', { class: 'stat' }, el('span', { class: 'v' }, v), el('span', { class: 'k' }, k)))),
        (h.inference_resident || []).length ? el('div', { class: 'row' }, el('span', { class: 'faint small' }, 'Resident now:'), ...h.inference_resident.map((m) => el('span', { class: 'chip' }, `${m.name} `, el('b', {}, `ctx ${m.context_length || '?'} · ${m.speculation || 'none'}`)))) : el('p', { class: 'faint small' }, 'No model is resident in memory right now.'));
    });
    async function drawModels() {
      await load(modelsBox, async () => {
        const m = await modelReport;
        const profiles = el('table', { class: 'table' }, el('thead', {}, el('tr', {}, el('th', {}, 'Profile'), el('th', {}, 'Model'), el('th', {}, 'Context'), el('th', {}, 'Max output'), el('th', {}, 'Thinking'), el('th', {}, ''))));
        profiles.appendChild(el('tbody', {}, ...Object.entries(m.profiles || {}).map(([name, p]) => el('tr', {}, el('td', {}, el('strong', {}, name)), el('td', { class: 'mono' }, p.model || el('span', { class: 'faint' }, 'none installed')), el('td', { class: 'num' }, `${(p.num_ctx / 1024).toFixed(0)}K`), el('td', { class: 'num' }, p.num_predict), el('td', {}, p.think ? 'on' : 'off'),
          el('td', {}, p.model ? el('button', { class: 'btn btn-sm', onclick: () => bench(p.model, p.num_ctx) }, 'Benchmark') : null)))));
        return el('div', { class: 'stack' }, el('div', { class: 'row' },
          el('span', { class: 'chip' }, 'installed ', el('b', {}, (m.installed || []).join(', ') || 'none')),
          el('span', { class: 'chip' }, 'embedding ', el('b', {}, m.embedding+' '+(m.embedding_installed?'':'(missing)'))),
          el('span', { class: 'small muted' }, 'Choose model roles and GGUF quantizations above.')), el('div', { class: 'table-scroll', tabindex: 0 }, profiles));
      });
    }
    async function drawBench(report = modelReport) {
      await load(benchBox, async () => {
        const m = await report; const rows = m.benchmarks || [];
        if (!rows.length) return emptyState('No benchmarks recorded', 'Run one from the model profiles above. Each run measures model readiness, first token, and tokens per second.');
        const table = el('table', { class: 'table' }, el('thead', {}, el('tr', {}, ...['Model', 'Context', 'Load', 'First token', 'Gen tok/s', 'Prompt tok/s', 'Memory', 'When'].map((h) => el('th', {}, h)))));
        table.appendChild(el('tbody', {}, ...rows.slice(0, 30).map((b) => el('tr', {}, el('td', { class: 'mono' }, b.model), el('td', { class: 'num' }, `${(b.num_ctx / 1024).toFixed(0)}K`), el('td', { class: 'num' }, `${b.load_s}s`), el('td', { class: 'num' }, `${b.first_token_s}s`), el('td', { class: 'num' }, b.gen_tok_s ?? ''), el('td', { class: 'num' }, b.prompt_tok_s ?? ''), el('td', { class: 'num' }, fmtBytes(b.memory_bytes)), el('td', { class: 'small faint' }, fmtTime(b.created_at))))));
        return table;
      });
    }
    async function bench(model, num_ctx) {
      const t = toast(`Benchmarking ${model} at ${num_ctx / 1024}K context…`, '', 60000);
      try { const r = await api('/system/benchmark', { method: 'POST', body: { model, num_ctx } }); t.remove(); const accepted = r.speculative_tokens?.accepted_tokens;
        const draft = accepted == null ? '' : ` · ${accepted} draft tokens accepted`;
        toast(`${model} · ${r.gen_tok_s ?? 'unknown'} tok/s · first token ${r.first_token_s ?? 'unknown'}s · ${r.speculation || 'none'}${draft}`, 'ok', 8000); drawBench(read('/system/models')); }
      catch (err) { t.remove(); toast(errorDetail(err).message, 'danger'); }
    }
    if (window.PODAModelManager?.mount) window.PODAModelManager.mount(managerBox);
    drawModels(); drawBench();
    load(ledgerBox, async () => { const l = await read('/capabilities/ledger'); return el('div', { class: 'stack-sm' }, el('div', { class: 'row' }, pill(`llama.cpp ${l.current?.inference?.reachable ? 'reachable' : 'unreachable'}`, l.current?.inference?.reachable ? 'ok' : 'danger'), statusPill(l.current?.notion?.status), pill(`${(l.current?.filesystem?.granted_roots || []).length} path grants`, 'accent'), pill(l.current?.memory?.encrypted_at_rest ? 'encrypted at rest' : 'not encrypted', l.current?.memory?.encrypted_at_rest ? 'ok' : 'danger')), jsonBox(l.current)); });
    const buildBox = el('div');
    inspector.append(buildBox);
    load(buildBox, async () => {
      const [b, st] = await Promise.all([read('/system/build'), read('/system/startup').catch(() => null)]);
      return el('div', { class: 'stack-sm' }, kv([['Version', b.version], ['Build ID', el('span', { class: 'mono' }, b.build_id)], ['Memory viewer', b.memory_viewer], ['Database', el('span', { class: 'mono small' }, b.db_path)], ['Port', b.port]]), st ? el('details', { class: 'thought-panel dev-only' }, el('summary', {}, 'Startup report'), el('pre', {}, JSON.stringify(st, null, 2))) : null);
    });
  });

  // ---------- Boot ----------
  renderRoute();
  loadBuild();
})();
