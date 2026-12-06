/* PODA Native: explicit user-scoped local sessions, no remote driver. */
(() => {
  const { $, el, api, route, toast, confirmDialog, errorDetail }=window.PODA;
  const master=$('#internetMaster');
  let updating=false;
  async function updateInternet(){
    if(updating)return;
    try{
      const state=await api('/privacy/internet');
      master.disabled=false;master.setAttribute('aria-checked',String(state.online));
      master.textContent=state.online?'INTERNET ON · Auto research':'INTERNET OFF · Local';
      master.title='Controls PODA network permissions; does not disconnect other applications.';
    }catch{master.disabled=true;master.textContent='INTERNET · Unavailable';}
  }
  master.onclick=async()=>{
    if(updating)return;updating=true;master.disabled=true;
    const online=master.getAttribute('aria-checked')!=='true';
    try{await api('/privacy/internet',{method:'PUT',body:{enabled:online}});}
    catch(e){toast(errorDetail(e).message,'danger');}
    finally{updating=false;await updateInternet();}
  };
  updateInternet();setInterval(updateInternet,5000);
  window.addEventListener('focus',updateInternet);
  const btn=(label,fn,extra={})=>el('button',{type:'button',class:'btn',onclick:fn,...extra},label);
  const note=text=>el('p',{class:'small muted'},text);
  route('computer',async({view,inspector,setTitle,setInspectorTitle})=>{
    setTitle('Computer Use');setInspectorTitle('Local driver');
    const root=el('div',{class:'screen stack native-screen'});
    view.append(root);
    const panel=el('div',{class:'card stack'}), controls=el('div',{class:'card stack'}), results=el('div',{class:'card stack'});
    root.append(panel,controls,results);
    let session=null,observation=null,proposal=null,busy=false;
    const report=e=>toast(errorDetail(e).message,'danger');
    const run=async(fn)=>{if(busy)return;busy=true;try{await fn();}catch(e){report(e);}finally{busy=false;}};
    const endpoint=suffix=>'/computer-use/sessions/'+session.id+suffix;
    const refresh=async()=>{
      observation=await api(endpoint('/observe'),{method:'POST'});proposal=null;drawSession();
    };
    const stop=async()=>{
      await api(endpoint(''),{method:'DELETE'});session=observation=proposal=null;await setup();
    };
    function drawSession(){
      panel.replaceChildren(el('h2',{},'Authorized window'),el('p',{},session.label||session.window),
        note(session.bundle+' · '+session.mode+' · '+session.state+' · '+session.actions+'/50 actions'),
        el('div',{class:'row'},btn('Stop session',async()=>{try{await api('/computer-use/stop-all',{method:'POST'});session=observation=proposal=null;await setup();}catch(e){report(e);}},{class:'btn btn-danger'}),
          btn(session.state==='paused'?'Resume':'Pause',async()=>{try{
            session=await api(endpoint(session.state==='paused'?'/resume':'/pause'),{method:'POST'});
            if(session.state==='active')await refresh();else{observation=proposal=null;drawSession();}
          }catch(e){report(e);}}),btn('Refresh observation',()=>run(refresh))));
      const objective=el('textarea',{class:'input',rows:3},session.objective||'');
      controls.replaceChildren(el('h3',{},'Live instructions'),objective,
        btn('Update objective',()=>run(async()=>{session=await api(endpoint('/instruction'),{method:'POST',body:{objective:objective.value}});proposal=null;drawSession();})),
        note('Use a local model to propose the next step. Each change requires your confirmation. Emergency stop: Cmd+Shift+Esc. You can also request local application work directly in Chat without visiting this page.'),
        btn('Suggest next action',()=>run(async()=>{
          proposal=await api(endpoint('/suggest'),{method:'POST',timeoutMs:90000});drawProposal();
        }),{disabled:!['edit','graphical'].includes(session.mode)||session.state!=='active'}));
      const planBox=el('div',{class:'stack-sm'});controls.append(planBox);
      function drawProposal(){
        planBox.replaceChildren();
        if(!proposal)return;
        planBox.append(el('strong',{},proposal.reason||proposal.action));
        if(proposal.action==='done'||proposal.action==='blocked')return;
        if(session.mode==='graphical'){
          const p=proposal;
          const local=el('div',{class:'native-point-preview'});planBox.append(local);
          api(endpoint('/preview/'+encodeURIComponent(p.visual_id))).then(shot=>{
            const image=el('img',{src:'data:image/png;base64,'+shot.image,alt:'Reviewed window'});
            const marker=el('span',{class:'native-point-marker',style:{left:p.x*100+'%',top:p.y*100+'%'}});
            const end=p.gesture==='drag'?el('span',{class:'native-point-marker native-end-marker',style:{left:p.x2*100+'%',top:p.y2*100+'%'}}):null;
            local.append(el('div',{class:'native-point-frame'},image,marker,end),btn('Approve '+p.gesture,()=>run(async()=>{
              if(!await confirmDialog({title:'Apply this exact graphical action?',body:p.reason,confirmLabel:'Apply'}))return;
              const result=await api(endpoint('/point'),{method:'POST',body:p});toast(result.detail,'warn');
              session=(await api('/computer-use/sessions')).find(s=>s.id===session.id);await refresh();
            }),{class:'btn btn-primary'}));
          }).catch(e=>{local.textContent=errorDetail(e).message;});
        }else planBox.append(el('pre',{},JSON.stringify({action:proposal.action,element:proposal.element,text:proposal.text},null,2)),
          btn('Review and apply',()=>run(()=>apply(proposal)),{class:'btn btn-primary'}));
      }
      drawProposal();
      results.replaceChildren(el('h3',{},'Observed interface'),
        note('Only the selected window is inspected. Secure accessibility fields are excluded. If the interface changes, the driver refuses stale actions.'));
      const visual=el('div',{class:'stack-sm'});
      results.append(btn('Capture local window preview',()=>run(async()=>{
        const shot=await api(endpoint('/capture'),{method:'POST'});
        visual.replaceChildren(el('img',{class:'native-preview',src:'data:image/png;base64,'+shot.image,alt:'Selected window snapshot'}),note('Local OCR'),el('pre',{},shot.ocr||'No text detected.'));
      }),{disabled:session.state!=='active'}),visual);
      if(!observation)return;
      if(observation.frontmost)results.append(note('Switch back to PODA before applying an edit.'));
      for(const node of observation.elements||[]){
        const row=el('div',{class:'native-element stack-sm'},el('strong',{},node.title||node.description||node.role),
          note(node.id+' · '+node.role),node.value?el('pre',{},node.value):null);
        if(session.mode==='edit'&&session.state==='active'&&node.enabled){
          if(session.bundle==='com.apple.calculator'&&node.actions?.includes('AXPress'))row.append(btn('Press',()=>run(()=>apply({snapshot:observation.snapshot,element:node.id,action:'press',text:''}))));
          if(node.writable&&['AXTextField','AXTextArea'].includes(node.role)){
            const field=el('textarea',{class:'input',rows:2,placeholder:'Enter full replacement text'});
            row.append(field,btn('Replace field',()=>run(()=>apply({snapshot:observation.snapshot,element:node.id,action:'set_text',text:field.value}))));
          }
        }
        results.append(row);
      }
      const history=el('div',{class:'stack-sm'},el('h3',{},'Session receipts'));
      for(const item of session.history||[])history.append(note(item.action+' · '+(item.verified?'Verified':item.submitted?'Submitted, verify outcome':'Not verified')+' · '+item.detail));
      results.append(history);
    }
    async function apply(action){
      const node=observation?.elements?.find(n=>n.id===action.element);
      if(!node)return;
      if(!await confirmDialog({title:'Apply this exact local action?',body:session.window+' · '+(node.title||node.description||node.role)+' · '+action.action+(action.action==='set_text'?' · Replace with: '+action.text:''),confirmLabel:'Apply action'}))return;
      try{
        const result=await api(endpoint('/action'),{method:'POST',body:{snapshot:action.snapshot,element:action.element,action:action.action,text:action.text||''}});
        toast(result.detail,result.verified?'ok':'warn');
      }finally{
        const list=await api('/computer-use/sessions');
        const id=session?.id;
        session=list.find(s=>s.id===id);
        if(session){await refresh();}
      }
    }
    async function setup(){
      const state=await api('/computer-use');
      panel.replaceChildren(el('h2',{},'PODA Native'),note('Local accessibility driver · no third-party computer-control service · native network sandbox'));
      controls.replaceChildren();results.replaceChildren();
      if(!state.available){panel.append(note('Install the packaged macOS build to use the native helper.'));return;}
      panel.append(note('Actual native worker permissions: Accessibility '+(state.driver.trusted?'granted':'not granted')+' · Screen Recording '+(state.driver.screen_recording?'granted':'not granted')+' · Input events '+(state.driver.post_events?'granted':'not granted')),btn('Refresh permissions',()=>run(setup))); if(!state.driver.trusted)panel.append(note('If PODA is already enabled, remove and re-add the current app in Accessibility, or authorize the helper named by macOS. Quit and reopen PODA if required. Graphical discovery remains available.'));
      panel.append(note('Native helper: '+(state.driver.helper_bundle||'Unknown')+' · '+(state.driver.helper_app||state.driver.helper_path||'')),
        el('div',{class:'row'},btn('Request permissions',()=>run(async()=>{
          await api('/computer-use/permissions/request',{method:'POST',timeoutMs:60000});
          await setup();
        })),btn('Repair permissions',()=>run(async()=>{
          if(!await confirmDialog({title:'Reset PODA computer-use permissions?',body:'This stops active sessions and clears only PODA and PODA Native Accessibility, input-event and Screen Recording decisions. Your chats, memory, models, files and connections remain intact. Quit and reopen PODA afterward, then choose Request permissions.',confirmLabel:'Reset permissions'}))return;
          const repair=await api('/computer-use/permissions/reset',{method:'POST',timeoutMs:90000});
          const failures=repair.results.filter(r=>!r.ok);
          session=observation=proposal=null;
          await setup();
          panel.append(el('div',{class:'notice stack-sm'},el('strong',{},'Permission reset finished. Quit PODA completely, reopen it and choose Request permissions.'),...failures.map(r=>note(r.bundle+' · '+r.service+' · '+r.detail))));
        }))));
      if(state.sessions?.length){session=state.sessions[0];await refresh();return;}
      const [data,installed]=await Promise.all([api('/computer-use/apps'),api('/computer-use/installed')]);
      const own=new Set(['com.fennokw.poda','com.fennokw.poda.native']);
      const running=(data.apps||[]).filter(a=>!own.has(a.bundle));
      const available=[...running,...(installed.apps||[]).filter(a=>!own.has(a.bundle)&&!running.some(b=>b.bundle===a.bundle))];
      available.sort((a,b)=>Number(Boolean(b.pid))-Number(Boolean(a.pid))||a.name.localeCompare(b.name));
      const appSelect=el('select',{class:'input'},el('option',{value:''},'Select an installed or running application'),
        ...available.map((app,i)=>el('option',{value:String(i)},app.name+(app.pid?' · Running':' · Closed'))));
      const windowSelect=el('select',{class:'input'},el('option',{value:''},'Select a window'));
      const mode=el('select',{class:'input'},el('option',{value:'observe'},'Observe only'),el('option',{value:'edit'},'Supervised semantic edit'),el('option',{value:'graphical'},'Supervised graphical control'));
      const objective=el('textarea',{class:'input',rows:3,placeholder:'What should PODA do?'});
      let picked=null;
      const launchBtn=btn('Open selected app',()=>run(async()=>{
        if(!picked||picked.pid)return;
        const target=picked;
        if(!await confirmDialog({title:'Open '+target.name+'?',body:'PODA will launch this installed local application. Opening it does not authorize reading or controlling its windows.',confirmLabel:'Open application'}))return;
        const opened=await api('/computer-use/launch',{method:'POST',body:{bundle:target.bundle}});
        if(!opened.verified||opened.bundle!==target.bundle)throw new Error('Application launch was not verified.');
        target.pid=opened.pid;
        appSelect.options[Number(appSelect.value)+1].textContent=target.name+' · Running';
        await loadWindows(true);
      }),{hidden:true});
      async function loadWindows(wait=false){
        windowSelect.replaceChildren(el('option',{value:''},'Select a window'));
        launchBtn.hidden=!picked||Boolean(picked.pid);
        if(!picked||!picked.pid)return;
        let data2;
        for(let i=0;i<(wait?12:1);i++){
          data2=await api('/computer-use/windows',{method:'POST',body:{bundle:picked.bundle,pid:picked.pid}});
          if(data2.windows?.length)break;
          if(wait)await new Promise(resolve=>setTimeout(resolve,500));
        }
        for(const w of data2.windows||[])windowSelect.append(el('option',{value:w.id||w.title},w.title||'Untitled window'));
        if((data2.windows||[]).length===1)windowSelect.value=data2.windows[0].id||data2.windows[0].title;
        if(!data2.windows?.length)toast('No visible window found. Restore the application and check Screen Recording permissions.','warn');
        mode.value='observe';mode.options[1].disabled=!state.supported_edit_apps.includes(picked.bundle);
      }
      appSelect.onchange=()=>run(async()=>{picked=appSelect.value===''?null:available[Number(appSelect.value)];await loadWindows();});
      panel.append(note('Choose an installed or running app. Closed apps can be opened with your approval, then authorize an exact window. For other apps, use graphical mode from chat with a local vision model. Applications can independently sync data.'),appSelect,launchBtn,windowSelect,mode,objective,
        btn('Authorize window',()=>run(async()=>{
          if(!picked||!windowSelect.value)return toast('Choose an open window.','warn');
          if(!await confirmDialog({title:'Authorize local window access?',body:picked.name+' · '+windowSelect.value+' · '+mode.value+'. Window contents stay in local memory. The session expires after 15 minutes. Other applications may have independent sync behavior.',confirmLabel:'Authorize'}))return;
          const response=await api('/computer-use/sessions',{method:'POST',body:{bundle:picked.bundle,pid:picked.pid,window:windowSelect.value,mode:mode.value,objective:objective.value}});
          session=response.session;observation=response.observation;drawSession();
        }),{class:'btn btn-primary'}));
    }
    try{await setup();}catch(e){panel.append(note(errorDetail(e).message));}
  });
})();