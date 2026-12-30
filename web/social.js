'use strict';
(() => {
const $=id=>document.getElementById(id);
let state=null,profileEditing=null,profileSignature='',editing=null,initialized=false,signature='',selectedDay='',weekStart=weekOf(new Date()),busy=false;
const E=(tag,cls,text)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text!==undefined)el.textContent=text;return el;};
const button=(txt,fn,cls='tiny')=>{const e=E('button',cls,txt);e.type='button';e.addEventListener('click',fn);return e;};
const link=(txt,url)=>{const e=E('a','tiny',txt);e.href=url;e.target='_blank';e.rel='noopener noreferrer';return e;};
function weekOf(d){const a=new Date(d);a.setHours(0,0,0,0);a.setDate(a.getDate()-(a.getDay()+6)%7);return a;}
function dayKey(d){return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');}
function localValue(date){return dayKey(date)+'T'+String(date.getHours()).padStart(2,'0')+':'+String(date.getMinutes()).padStart(2,'0');}
function defaultDate(){const d=new Date(Date.now()+3600*1000);d.setMinutes(0,0,0);if(d.getTime()<Date.now()+120000)d.setHours(d.getHours()+1);return localValue(d);}
function dateLabel(timestamp){return new Date(timestamp*1000).toLocaleString([], {weekday:'short',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});}
function showError(msg,where='campaignError'){$(where).hidden=!msg;$(where).textContent=msg||'';}
async function response(r){const x=await r.json();if(!r.ok)throw new Error(x.error||'Request failed.');return x;}
async function token(){const r=await response(await fetch('/api/status'));return r.token;}
async function action(name,data){return response(await fetch('/api/social/'+name,{method:'POST',headers:{'Content-Type':'application/json','X-UGN-Token':await token()},body:JSON.stringify(data)}));}
async function copyText(text){try{await navigator.clipboard.writeText(text);}catch(e){showError('Clipboard unavailable. Select and copy the displayed caption.');}}
function option(label,value){const o=E('option','',label);o.value=value;return o;}
function captionVariant(p,platform){const cap=p.caption;if(!['x','bluesky','telegram','mastodon','threads'].includes(platform))return cap;const max={x:280,bluesky:300,telegram:1024,mastodon:500,threads:500}[platform];if(Array.from(cap).length<=max)return cap;const url=state.brands[p.brand].site;if(!url||!cap.includes(url)||url.length>max-3)return Array.from(cap).slice(0,max-1).join('').trimEnd()+'…';return Array.from(cap.replace(url,'').trim()).slice(0,max-url.length-3).join('').trimEnd()+'…\n'+url;}
function updateCount(){$('captionCount').textContent=$('campaignCaption').value.length+' / 1800';}
$('campaignCaption').addEventListener('input',updateCount);
$('copyCaption').addEventListener('click',()=>copyText($('campaignCaption').value));
function generatedCopy(){
 if(!state)return;
 const key=$('campaignBrand').value,b=state.brands[key],topic=$('campaignTopic').value.trim();
 if(!b){showError('Create a community profile first.');return;}
 const title=topic||('Discover '+b.name);
 $('campaignTitle').value=title.slice(0,100);
 $('campaignCaption').value=[(topic?topic+'. ':'')+b.starter,[b.site?'Website: '+b.site:'',b.community?'Community: '+b.community:''].filter(Boolean).join('\n'),b.tags].filter(Boolean).join('\n\n').slice(0,1800);
 $('autoPrompt').value=b.prompt;updateCount();
}
$('makeCopy').addEventListener('click',generatedCopy);
$('aiCopy').addEventListener('click',async()=>{
 if(!confirm('Confirm Ollama is running with cloud features disabled and the model is installed locally.'))return;const b=$('aiCopy');b.disabled=true;showError('');
 try{const d=await action('write',{brand:$('campaignBrand').value,topic:$('campaignTopic').value,model:$('writingModel').value.trim(),local_only_confirm:true});$('campaignTitle').value=d.title;$('campaignCaption').value=d.caption;$('autoPrompt').value=d.prompt;updateCount();}
 catch(e){showError(e.message);}finally{b.disabled=false;}
});
function buildDestinations(preset){
 const box=$('destinationList'),prior={};for(const n of box.querySelectorAll('.destination'))prior[n.dataset.platform]={checked:n.querySelector('input').checked,mode:n.querySelector('select').value};
 box.replaceChildren();const brand=$('campaignBrand').value;
 for(const [key,meta] of Object.entries(state.platforms)){
  const row=E('div','destination');row.dataset.platform=key;
  const label=E('label','checkline');const check=E('input');check.type='checkbox';check.checked=preset?!!preset.find(t=>t.platform===key):prior[key]?.checked??['discord','youtube'].includes(key);
  const name=E('span','',meta.name);
  if(meta.auto){const info=E('small','',state.connections[brand]?.[key]?'Connected':'Not connected');name.append(info);}
  label.append(check,name);
  const select=E('select');select.setAttribute('aria-label',meta.name+' publishing mode');
  select.append(option('Manual','manual'));if(meta.auto)select.append(option('Auto publish','auto'));
  select.value=preset?(preset.find(t=>t.platform===key)?.mode||'manual'):(prior[key]?.mode||'manual');select.disabled=!check.checked;
  check.addEventListener('change',()=>{select.disabled=!check.checked;});
  row.append(label,select);box.append(row);
 }
}
$('campaignBrand').addEventListener('change',()=>buildDestinations());
function refreshAssets(){
 const current=$('campaignAsset').value;const select=$('campaignAsset');select.replaceChildren(option('Text only / no asset',''));
 for(const a of state.assets)select.append(option(a.type+' · '+a.name,a.id));
 if(state.assets.some(a=>a.id===current))select.value=current;
 for(const select of $('montageScenes').querySelectorAll('select'))fillScene(select);
}
function fillScene(select){const current=select.value;select.replaceChildren(option('Choose a video',''));for(const a of state?.assets||[])select.append(option(a.type+' · '+a.name,a.id));select.value=current;}
function addScene(){const box=$('montageScenes');if(box.children.length>=8)return;const row=E('div','topicrow'),select=E('select');select.setAttribute('aria-label','Video scene');fillScene(select);row.append(select,button('Remove',()=>{if(box.children.length>2)row.remove();$('addScene').disabled=box.children.length>=8;}));box.append(row);$('addScene').disabled=box.children.length>=8;}
addScene();addScene();$('addScene').addEventListener('click',addScene);
$('buildMontage').addEventListener('click',async()=>{const b=$('buildMontage');b.disabled=true;showError('');$('montageStatus').textContent='Assembling locally…';try{const d=await action('montage',{title:$('montageTitle').value,aspect:$('montageAspect').value,assets:Array.from($('montageScenes').querySelectorAll('select'),s=>s.value)});await refresh(true);$('campaignAsset').value=d.asset;setAssetPreview();$('montageStatus').textContent='Promo assembled and attached to this draft.';}catch(e){$('montageStatus').textContent=e.message;}finally{b.disabled=false;}});
function addCue(){const box=$('captionCues');if(box.children.length>=60)return;const row=E('div','caption-cue'),fields=E('div','two');for(const label of ['Start seconds','End seconds']){const wrap=E('div'),l=E('label','',label),input=E('input');input.type='number';input.min='0';input.max='14400';input.step='0.1';input.setAttribute('aria-label',label);input.value=label.startsWith('Start')?String(box.children.length*3):String(box.children.length*3+3);wrap.append(l,input);fields.append(wrap);}const text=E('textarea');text.maxLength=200;text.rows=2;text.placeholder='Caption text';text.setAttribute('aria-label','Caption text');row.append(fields,text,button('Remove caption',()=>{if(box.children.length>1)row.remove();$('addCue').disabled=false;}));box.append(row);$('addCue').disabled=box.children.length>=60;}
addCue();$('addCue').onclick=addCue;
function cues(){return Array.from($('captionCues').children,row=>{const [start,end]=row.querySelectorAll('input');return {start:start.value===''?null:Number(start.value),end:end.value===''?null:Number(end.value),text:row.querySelector('textarea').value};});}
$('exportSrt').onclick=async()=>{try{const d=await action('captions-srt',{cues:cues()}),u=URL.createObjectURL(new Blob([d.srt],{type:'text/plain;charset=utf-8'})),a=E('a');a.download='ugn-captions.srt';a.href=u;a.click();setTimeout(()=>URL.revokeObjectURL(u),5000);$('subtitleMessage').textContent='SRT exported.';}catch(e){$('subtitleMessage').textContent=e.message;}};
$('burnCaptions').onclick=async()=>{const b=$('burnCaptions');b.disabled=true;$('subtitleMessage').textContent='Rendering captions locally…';try{const d=await action('burn-captions',{asset:$('campaignAsset').value,cues:cues()});await refresh(true);$('campaignAsset').value=d.asset;setAssetPreview();$('subtitleMessage').textContent='Captioned video selected. Save your draft when ready.';}catch(e){$('subtitleMessage').textContent=e.message;}finally{b.disabled=!$('campaignAsset').value;}};
$('refreshVoices').onclick=async()=>{try{const r=await response(await fetch('/api/social/voices'));const v=$('narrationVoice');v.replaceChildren(option('Default Windows voice',''),...r.voices.map(v=>option(v,v)));$('narrationMessage').textContent=r.voices.length?r.voices.length+' installed voices found.':'No Windows desktop voices detected.';}catch(e){$('narrationMessage').textContent=e.message;}};
async function createNarration(mode){$('narrationWav').disabled=true;$('narrationVideo').disabled=true;$('narrationMessage').textContent='Generating local speech…';$('narrationDownload').hidden=true;try{const d=await action('narration',{mode,asset:$('campaignAsset').value,text:$('narrationText').value,voice:$('narrationVoice').value,rate:Number($('narrationRate').value)});if(d.asset){await refresh(true);$('campaignAsset').value=d.asset;setAssetPreview();}else{$('narrationDownload').href=d.url;$('narrationDownload').hidden=false;}$('narrationMessage').textContent='Narration ready ('+d.duration.toFixed(1)+' seconds).';}catch(e){$('narrationMessage').textContent=e.message;}finally{$('narrationWav').disabled=false;$('narrationVideo').disabled=!$('campaignAsset').value;}}
$('narrationWav').onclick=()=>createNarration('wav');$('narrationVideo').onclick=()=>{if(confirm('Replace the selected video audio in a separate copy? The original is preserved.'))createNarration('video');};
$('trimVideo').onclick=async()=>{const b=$('trimVideo');b.disabled=true;$('trimMessage').textContent='Trimming locally…';try{const d=await action('trim-video',{asset:$('campaignAsset').value,start:$('trimStart').valueAsNumber,end:$('trimEnd').valueAsNumber,fade:Number($('trimFade').value)});await refresh(true);$('campaignAsset').value=d.asset;setAssetPreview();$('trimMessage').textContent='Trimmed video selected. Original preserved.';}catch(e){$('trimMessage').textContent=e.message;}finally{b.disabled=false;}};
$('brandVideoUseProfile').onclick=()=>{const p=state?.brands[$('campaignBrand').value];if(!p)return;$('brandVideoTitle').value=p.name;$('brandVideoHighlight').value='Welcome to '+p.name;const url=p.site||p.community;$('brandVideoCta').value=url&&url.length<=100?url:'Join our community';};
$('brandVideoRender').onclick=async()=>{const b=$('brandVideoRender');b.disabled=true;$('brandVideoMessage').textContent='Rendering branded copy locally…';try{const d=await action('branded-video',{asset:$('campaignAsset').value,title:$('brandVideoTitle').value,highlight:$('brandVideoHighlight').value,cta:$('brandVideoCta').value,preset:$('brandVideoPreset').value,aspect:$('brandVideoAspect').value,placement:$('brandVideoPlacement').value});await refresh(true);$('campaignAsset').value=d.asset;setAssetPreview();$('brandVideoMessage').textContent='Branded copy selected. Original preserved.';}catch(e){$('brandVideoMessage').textContent=e.message;}finally{b.disabled=false;}};
$('applyEffect').onclick=async()=>{const b=$('applyEffect');b.disabled=true;$('effectMessage').textContent='Rendering effect locally…';try{const d=await action('video-effect',{asset:$('campaignAsset').value,style:$('effectStyle').value});await refresh(true);$('campaignAsset').value=d.asset;setAssetPreview();$('effectMessage').textContent='Effect copy selected. Original preserved.';}catch(e){$('effectMessage').textContent=e.message;}finally{b.disabled=false;}};
function setAssetPreview(){
 const id=$('campaignAsset').value,a=state?.assets.find(x=>x.id===id),v=$('assetPreview');
 if(a){v.hidden=false;if(v.getAttribute('src')!==a.url)v.src=a.url;$('autoRender').checked=false;if(a.id.startsWith('g:'))$('ytSynthetic').checked=true;}
 else{v.hidden=true;v.removeAttribute('src');}
 const dl=$('downloadAsset');dl.hidden=!a;if(a){dl.href=a.url;dl.download=(a.name.replace(/[^a-zA-Z0-9_-]+/g,'-').slice(0,80)||'ugn-video')+'.mp4';}else dl.removeAttribute('href');
 $('autoPromptBox').hidden=!$('autoRender').checked;$('reformatBox').hidden=!a;$('trimBox').hidden=!a;$('brandVideoBox').hidden=!a;$('effectBox').hidden=!a;$('burnCaptions').disabled=!a;$('narrationVideo').disabled=!a;
}
$('campaignAsset').addEventListener('change',setAssetPreview);
$('reformatAsset').addEventListener('click',async()=>{
 const asset=$('campaignAsset').value;if(!asset)return;
 $('reformatAsset').disabled=true;$('reformatAsset').textContent='Converting…';showError('');
 try{const d=await action('reformat',{asset,aspect:$('reformatAspect').value});await refresh(true);$('campaignAsset').value=d.asset;setAssetPreview();}
 catch(e){showError(e.message);}finally{$('reformatAsset').disabled=false;$('reformatAsset').textContent='Reformat';}
});
$('autoRender').addEventListener('change',()=>{if($('autoRender').checked){$('campaignAsset').value='';$('ytSynthetic').checked=true;if(!$('autoPrompt').value&&state?.brands[$('campaignBrand').value])$('autoPrompt').value=state.brands[$('campaignBrand').value].prompt;}setAssetPreview();});
$('importVideo').addEventListener('change',async()=>{
 const f=$('importVideo').files[0];if(!f)return;
 if(f.size>100*1024*1024){showError('Video exceeds 100 MiB.');return;}
 showError('');$('saveCampaign').disabled=true;
 try{
  const out=await response(await fetch('/api/social/import',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-UGN-Filename':encodeURIComponent(f.name),'X-UGN-Token':await token()},body:f}));
  await refresh(true);$('campaignAsset').value=out.asset;setAssetPreview();
 }catch(e){showError(e.message);}finally{$('saveCampaign').disabled=false;$('importVideo').value='';}
});
function reset(){
 editing=null;$('composerTitle').textContent='New post';$('campaignTopic').value='';$('campaignTitle').value='';$('campaignCaption').value='';$('campaignDate').value=defaultDate();$('campaignAsset').value='';$('autoRender').checked=false;$('autoPrompt').value='';$('ytPrivacy').value='private';$('ytKids').checked=false;$('ytSynthetic').checked=true;buildDestinations([{platform:'discord',mode:'manual'},{platform:'youtube',mode:'manual'}]);setAssetPreview();updateCount();showError('');
}
$('resetCampaign').addEventListener('click',reset);
function edit(p){
 document.querySelector('[data-tab=planner]').click();
 editing=p.id;$('composerTitle').textContent='Edit draft';$('campaignTopic').value='';$('campaignBrand').value=p.brand;$('campaignTitle').value=p.title;$('campaignCaption').value=p.caption;$('campaignDate').value=localValue(new Date(p.due*1000));$('campaignAsset').value=p.asset||'';$('autoRender').checked=!!p.render;$('autoPrompt').value=p.prompt;$('ytPrivacy').value=p.privacy;$('ytKids').checked=p.made_for_kids;$('ytSynthetic').checked=p.synthetic;buildDestinations(p.targets);setAssetPreview();updateCount();showError('');$('campaignForm').scrollIntoView({behavior:'smooth',block:'start'});
}
$('campaignForm').addEventListener('submit',async e=>{
 e.preventDefault();showError('');if(busy)return;
 const due=new Date($('campaignDate').value).getTime()/1000;
 const targets=Array.from($('destinationList').querySelectorAll('.destination')).filter(r=>r.querySelector('input').checked).map(r=>({platform:r.dataset.platform,mode:r.querySelector('select').value}));
 const data={id:editing,brand:$('campaignBrand').value,title:$('campaignTitle').value,caption:$('campaignCaption').value,prompt:$('autoPrompt').value,due,targets,asset:$('campaignAsset').value,render:$('autoRender').checked,privacy:$('ytPrivacy').value,made_for_kids:$('ytKids').checked,synthetic:$('ytSynthetic').checked};
 busy=true;$('saveCampaign').disabled=true;
 try{await action('draft',data);reset();await refresh(true);}
 catch(e){showError(e.message);}finally{busy=false;$('saveCampaign').disabled=false;}
});
$('weeklyPlan').addEventListener('click',async()=>{
 const start=new Date($('campaignDate').value||defaultDate()).getTime()/1000;
 if(!state?.brands[$('campaignBrand').value]){showError('Create a community profile first.');return;}
 if(!confirm('Create seven reviewable community campaigns starting '+dateLabel(start)+'? These will be drafts only; nothing will publish.'))return;
 try{await action('weekly',{start,brand:$('campaignBrand').value});selectedDay='';$('campaignFilter').value='all';await refresh(true);}
 catch(e){showError(e.message);}
});
function statuses(p){return p.targets.map(t=>t.status);}
function filterMatch(p){
 const f=$('campaignFilter').value,s=statuses(p);
 if(f==='all')return true;
 if(f==='draft')return s.every(v=>v==='draft');
 if(f==='scheduled')return s.some(x=>['scheduled','waiting_media','sending'].includes(x));
 if(f==='ready')return s.includes('manual_ready');
 if(f==='published')return s.some(x=>['published','published_manual'].includes(x));
 return s.some(x=>['needs_review','failed','manual_ready'].includes(x));
}
$('campaignFilter').addEventListener('change',()=>renderList());$('campaignGroupFilter').addEventListener('change',()=>renderList());
function renderDashboard(){
 const go=id=>document.querySelector('[data-tab="'+id+'"]').click();
 const posts=state.posts,targets=posts.flatMap(p=>p.targets),draft=p=>p.targets.every(t=>t.status==='draft');
 const pending=p=>p.targets.some(t=>['scheduled','waiting_media','sending'].includes(t.status));
 const review=p=>p.targets.some(t=>['failed','needs_review','manual_ready'].includes(t.status));
 const counts=[['Draft posts',posts.filter(draft).length,'draft'],['Scheduled posts',posts.filter(pending).length,'scheduled'],['Published destinations',targets.filter(t=>['published','published_manual'].includes(t.status)).length,'published'],['Needs attention',posts.filter(review).length,'review']];
 const stats=$('dashboardStats');stats.replaceChildren();
 for(const [label,value,filter] of counts){const b=button('',()=>{go('planner');selectedDay='';$('campaignFilter').value=filter==='review'?'attention':filter;renderWeek();renderList();},'dashboard-stat');b.append(E('strong','',value),E('span','',label));stats.append(b);}
 const row=(title,sub,action,label)=>{const n=E('div','dashboard-row'),v=E('div');v.append(E('strong','',title),E('small','',sub));n.append(v);if(action)n.append(button(label,action));return n;};
 const fill=(id,items,empty)=>{$(id).replaceChildren(...(items.length?items:[E('p','dashboard-empty',empty)]));};
 const selected=p=>{go('planner');selectedDay='';$('campaignFilter').value='all';$('campaignGroupFilter').value='';renderWeek();renderList();if(draft(p))edit(p);else{const card=Array.from($('campaignList').children).find(n=>n.querySelector('h3')?.textContent===p.title);card?.scrollIntoView({block:'center'});}};
 const when=p=>dateLabel(p.due)+' · '+p.targets.map(t=>state.platforms[t.platform]?.name||t.platform).join(', ');
 fill('dashboardUpcoming',posts.filter(p=>p.due>=Date.now()/1000&&(draft(p)||pending(p))).sort((a,b)=>a.due-b.due).slice(0,5).map(p=>row(p.title,when(p),()=>selected(p),'Open')),'Nothing planned yet. Create a post or campaign.');
 fill('dashboardReview',posts.filter(review).slice(0,5).map(p=>row(p.title,p.targets.filter(t=>['failed','needs_review','manual_ready'].includes(t.status)).map(t=>t.platform+': '+t.status.replaceAll('_',' ')).join(' · '),()=>selected(p),'Review')),'No failed or manual-ready posts.');
 const groups=new Map();for(const p of posts){if(!p.group_id)continue;const g=groups.get(p.group_id)||{name:p.group_name,count:0};g.count++;groups.set(p.group_id,g);}
 fill('dashboardGroups',Array.from(groups).slice(0,5).map(([id,g])=>row(g.name,g.count+' posts',()=>document.dispatchEvent(new CustomEvent('ugn:show-group',{detail:{id}})),'Open')),'No campaign groups yet.');
 const connected=[];for(const [brand,accounts] of Object.entries(state.connections||{}))for(const [platform,yes] of Object.entries(accounts||{}))if(yes)connected.push(row(state.platforms[platform]?.name||platform,state.brands[brand]?.name||brand,()=>{go('connections');$('connectionBrand').value=brand;renderConnections();},'Manage'));
 fill('dashboardConnections',connected,'No connected accounts. Manual posting is available.');
 const brands=Object.entries(state.brands);
 $('workspaceName').textContent=brands.length===1?brands[0][1].name:brands.length?brands.length+' communities':'Local workspace';
 fill('dashboardBrands',brands.map(([id,b])=>row(b.name,b.site||'Local community',()=>{go('profiles');profileEdit(id);},'Edit')),'Add your first community to start making posts.');
 fill('libraryAssets',state.assets.map(a=>{const n=row(a.name||a.title||a.id,(a.type||'video')+' · Local media',()=>{go('planner');$('campaignAsset').value=a.id;setAssetPreview();},'Use in post');if(a.url)n.append(link('Preview',a.url));return n;}),'Import your first video, or produce one in Video studio.');
}
function renderMetrics(){
 const items=state.posts.flatMap(p=>p.targets),metrics=[['Campaign drafts',state.posts.filter(p=>p.targets.every(t=>t.status==='draft')).length],['Scheduled destinations',items.filter(t=>['scheduled','waiting_media','sending'].includes(t.status)).length],['Confirmed posts',items.filter(t=>['published','published_manual'].includes(t.status)).length],['Manual / needs review',items.filter(t=>['manual_ready','failed','needs_review'].includes(t.status)).length]];
 $('socialMetrics').replaceChildren();
 for(const [label,n] of metrics){const c=E('div','metriccard');c.append(E('span','',label),E('strong','',n));$('socialMetrics').append(c);}
}
let draggingDraft=null;
async function moveDraft(p,key){
 const date=new Date(p.due*1000),parts=key.split('-').map(Number);
 if(parts.length!==3||parts.some(n=>!Number.isFinite(n)))return;
 date.setFullYear(parts[0],parts[1]-1,parts[2]);const due=date.getTime()/1000;
 if(due===p.due)return;
 try{await action('move-draft',{id:p.id,expected_due:p.due,due});$('calendarMoveMessage').textContent='Draft moved to '+date.toLocaleString()+'. Review before scheduling.';await refresh(true);}catch(e){$('calendarMoveMessage').textContent=e.message;}
}
function renderWeek(){
 const grid=$('weekGrid');grid.replaceChildren();const end=new Date(weekStart);end.setDate(end.getDate()+6);
 $('weekLabel').textContent=weekStart.toLocaleDateString([],{month:'short',day:'numeric'})+' – '+end.toLocaleDateString([],{month:'short',day:'numeric'});
 const today=dayKey(new Date());
 for(let n=0;n<7;n++){const d=new Date(weekStart);d.setDate(d.getDate()+n);const key=dayKey(d);const count=state.posts.filter(p=>dayKey(new Date(p.due*1000))===key).length;
  const b=button('',()=>{selectedDay=selectedDay===key?'':key;renderWeek();renderList();},'day'+(key===today?' today':'')+(key===selectedDay?' active':''));
  b.dataset.date=key;b.addEventListener('dragover',e=>{if(draggingDraft){e.preventDefault();e.dataTransfer.dropEffect='move';b.classList.add('drop-ready');}});b.addEventListener('dragleave',()=>b.classList.remove('drop-ready'));b.addEventListener('drop',e=>{e.preventDefault();b.classList.remove('drop-ready');const p=draggingDraft;draggingDraft=null;if(p&&e.dataTransfer.getData('text/plain')===p.id)moveDraft(p,key);});
  b.setAttribute('aria-label',d.toDateString()+', '+count+' campaigns');b.append(E('small','',d.toLocaleDateString([],{weekday:'short'})),E('strong','',d.getDate()),E('div','daycount',count?count+' '+(count===1?'campaign':'campaigns'):'—'));grid.append(b);
 }
}
for(const [id,delta] of [['weekPrev',-7],['weekNext',7]])$(id).addEventListener('click',()=>{weekStart.setDate(weekStart.getDate()+delta);selectedDay='';renderWeek();renderList();});
$('weekToday').addEventListener('click',()=>{weekStart=weekOf(new Date());selectedDay='';renderWeek();renderList();});
function chip(status){return E('span','status-pill '+status,status.replaceAll('_',' '));}
async function perform(name,data,question){
 if(question&&!confirm(question))return;
 try{await action(name,data);await refresh(true);}
 catch(e){showError(e.message);}
}
async function downloadPack(p,platform='all'){
 try{
  const r=await fetch('/api/social/export?id='+encodeURIComponent(p.id)+'&platform='+encodeURIComponent(platform));
  if(!r.ok){const d=await r.json();throw new Error(d.error||'Export failed.');}
  const blob=await r.blob(),url=URL.createObjectURL(blob),a=E('a');a.href=url;a.download='UGN-'+p.brand+'-'+platform+'-'+p.id.slice(0,8)+'.zip';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }catch(e){showError(e.message);}
}
function campaignCard(p){
 const card=E('article','campaign'),head=E('div','campaign-header'),title=E('div','campaign-heading');
 title.append(E('span','brandtag',(state.brands[p.brand]?.name||'Unknown community')),E('h3','',p.title),E('small','',dateLabel(p.due)));if(p.group_name)title.append(E('small','','Campaign: '+p.group_name));
 const allDraft=p.targets.every(t=>t.status==='draft'),allDone=p.targets.every(t=>['published','published_manual','cancelled','failed','needs_review'].includes(t.status));
 head.append(title,chip(allDraft?'draft':allDone?'finished':p.targets.some(t=>t.status==='manual_ready')?'manual_ready':'scheduled'));card.append(head);
 const body=E('div','campaign-content');const caption=E('div','captionbox',p.caption);body.append(caption);
 if(p.render||p.asset){const a=state.assets.find(a=>a.id===p.asset);body.append(E('div','render-note',a?'Video attached · '+a.type:p.render_detail||'AI generation requested'));if(a)body.append(link('Preview video ↗',a.url));}
 const targets=E('div','campaign-targets');
 for(const t of p.targets){
  const meta=state.platforms[t.platform],row=E('div','target-row'),info=E('div');info.append(E('strong','',meta.name+' · '+(t.mode==='auto'?'auto':'manual')),E('small','',t.detail||'Draft'));
  const actions=E('div','target-actions');actions.append(chip(t.status),button('Copy',()=>copyText(captionVariant(p,t.platform))));
  if(t.mode==='manual'){
   actions.append(link('Open ↗',meta.url));if(t.platform==='tiktok'&&t.status==='manual_ready'&&p.asset&&!t.receipt&&state.connections[p.brand]?.tiktok)actions.append(button('Send to TikTok inbox',async()=>{const destination=state.text_destinations?.[p.brand]?.tiktok;if(!destination||!confirm('Transfer this video to '+destination+'? It will not publish. Open TikTok inbox to finish caption, disclosure and posting.'))return;try{await action('tiktok-inbox',{id:p.id,destination,confirm:true});await refresh(true);}catch(e){showError(e.message);await refresh(true);}}));if(['manual_ready','scheduled'].includes(t.status))actions.append(button('Mark posted',()=>perform('mark',{id:p.id,platform:t.platform},'Confirm that you already published this post manually?')));
  }
  if(t.receipt?.url){actions.append(link('View post ↗',t.receipt.url));if(['youtube','bluesky'].includes(t.platform))actions.append(button('Post statistics',()=>{document.querySelector('[data-tab=analytics]').click();document.dispatchEvent(new CustomEvent('ugn:post-stats',{detail:{platform:t.platform,url:t.receipt.url,label:p.title}}));}));}
  row.append(info,actions);targets.append(row);
 }
 body.append(targets);
 const controls=E('div','campaign-actions');
 if(allDraft){
  const handle=E('span','drag-handle','Drag to calendar');handle.draggable=true;handle.dataset.draftId=p.id;handle.addEventListener('dragstart',e=>{draggingDraft=p;e.dataTransfer.setData('text/plain',p.id);e.dataTransfer.effectAllowed='move';});handle.addEventListener('dragend',()=>{draggingDraft=null;document.querySelectorAll('.drop-ready').forEach(n=>n.classList.remove('drop-ready'));});head.append(handle);
  const picker=E('input');picker.type='date';picker.value=dayKey(new Date(p.due*1000));picker.setAttribute('aria-label','Move draft to local date');controls.append(picker,button('Move date',()=>moveDraft(p,picker.value)));
  controls.append(button('Edit',()=>edit(p)));
  controls.append(button('Review & schedule',()=>{
   const auto=p.targets.filter(t=>t.mode==='auto').map(t=>state.platforms[t.platform].name+(t.platform==='telegram'?' — '+(state.telegram_destinations?.[p.brand]||'Not connected'):['mastodon','threads','facebook','instagram','tiktok','linkedin','slack'].includes(t.platform)?' — '+(state.text_destinations?.[p.brand]?.[t.platform]||'Not connected'):'')).join(', ');
   const q='Schedule "'+p.title+'" for '+dateLabel(p.due)+'?\n\n'+(auto?'Automatic upload: '+auto+'\nYouTube visibility: '+p.privacy+'; made for kids: '+(p.made_for_kids?'yes':'no')+'; synthetic disclosure: '+(p.synthetic?'yes':'no')+'\nOnly approved connections will receive uploads.':'Manual destinations will be marked ready; no automatic upload.')+'\n'+(p.render?'A local AI video will be queued.\n':'')+'\nCaption:\n'+p.caption;
   perform('schedule',{id:p.id,confirm:true},q);
  },'tiny positive'));
  controls.append(button('Delete',()=>perform('delete',{id:p.id},'Delete this draft?'),'tiny danger'));
 } else if(p.targets.some(x=>['scheduled','waiting_media','manual_ready','needs_review','failed'].includes(x.status))) controls.append(button('Cancel pending',()=>perform('cancel',{id:p.id},'Cancel all remaining destinations for this campaign? Already published posts are unaffected.'),'tiny danger'));
 controls.append(button('Duplicate',()=>perform('duplicate',{id:p.id},'Create a new reviewable draft?')));
 const exportButton=button('Export post pack',()=>downloadPack(p));exportButton.disabled=!!p.render&&!p.asset;controls.append(exportButton);
 body.append(controls);card.append(body);return card;
}
function renderList(){
 if(!state)return;const group=$('campaignGroupFilter'),old=group.value;const groups=new Map(state.posts.filter(p=>p.group_id).map(p=>[p.group_id,p.group_name]));group.replaceChildren(option('All groups',''),...Array.from(groups,([id,name])=>option(name,id)));if(groups.has(old))group.value=old;const box=$('campaignList');box.replaceChildren();
 const list=state.posts.filter(p=>(!selectedDay||dayKey(new Date(p.due*1000))===selectedDay)&&filterMatch(p)&&(!group.value||p.group_id===group.value)).sort((a,b)=>a.due-b.due);
 if(!list.length){box.append(E('div','quiet','No campaigns match. Save a draft or generate a weekly plan.'));return;}
 list.forEach(p=>box.append(campaignCard(p)));
}
function fillBrands(){
 const has=Object.keys(state.brands).length>0;
 for(const id of ['campaignBrand','connectionBrand']){const old=$(id).value;$(id).replaceChildren();for(const [key,b] of Object.entries(state.brands))$(id).append(option(b.name,key));if(state.brands[old])$(id).value=old;}
 for(const id of ['weeklyPlan','makeCopy','aiCopy','saveCampaign','saveDiscord'])$(id).disabled=!has;
 $('campaignBrand').required=true;
}
const profileFields={name:'profileName',starter:'profileStarter',site:'profileSite',community:'profileCommunity',tags:'profileTags',prompt:'profilePrompt'};
function profileEdit(id){
 profileEditing=id;const b=state.brands[id]||{};$('profileHeading').textContent=id?'Edit community':'New community';
 for(const [key,field] of Object.entries(profileFields))$(field).value=b[key]||'';
 showError('','profileError');
}
$('newProfile').addEventListener('click',()=>profileEdit(null));
let setupMediaReady=false;
async function updateSetupMedia(){try{const d=await response(await fetch('/api/dependencies'));setupMediaReady=d.available;}catch{setupMediaReady=false;}renderSetup();}
function renderSetup(){if(!state)return;const sel=$('setupBrand'),old=sel.value,entries=Object.entries(state.brands);const options=JSON.stringify(entries.map(([id,b])=>[id,b.name]));if(sel.dataset.signature!==options){sel.dataset.signature=options;sel.replaceChildren(...entries.map(([id,b])=>option(b.name,id)));if(state.brands[old])sel.value=old;}const id=sel.value,exists=!!state.brands[id],connected=Object.values(state.connections[id]||{}).filter(Boolean).length,starter=state.posts.some(p=>p.brand===id&&p.starter_group);$('setupProfileStatus').textContent=exists?'Community profile saved.':'Step 1: Save your first community below.';$('setupMediaStatus').textContent=setupMediaReady?'FFmpeg ready.':'Optional: install local FFmpeg.';$('setupConnectionStatus').textContent=connected+' account connections saved.';$('setupCampaignStatus').textContent=starter?'Starter campaign created.':'Generate three reviewable drafts from your saved profile.';$('setupCount').textContent=[exists,setupMediaReady,connected>0,starter].filter(Boolean).length+' / 4 ready';$('setupStarter').disabled=!exists||starter;$('setupConnect').disabled=!exists;}
$('setupBrand').onchange=renderSetup;
$('setupMedia').onclick=()=>document.querySelector('[data-tab=system]').click();
$('setupConnect').onclick=()=>{$('connectionBrand').value=$('setupBrand').value;renderConnections();document.querySelector('[data-tab=connections]').click();};
$('setupStarter').onclick=async()=>{const brand=$('setupBrand').value;if(!confirm('Create three local starter campaign drafts? Nothing will be scheduled or published.'))return;$('setupStarter').disabled=true;try{const d=await action('starter-campaign',{brand});$('setupMessage').textContent=d.posts.length+' starter drafts created. Review them in Campaign Studio.';await refresh(true);}catch(e){$('setupMessage').textContent=e.message;renderSetup();}};
document.querySelector('[data-tab=profiles]').addEventListener('click',updateSetupMedia);
function renderProfiles(){
 const box=$('profileList');box.replaceChildren();
 if(!Object.keys(state.brands).length)box.append(E('p','quiet','No communities yet. Create your first profile to start.'));
 for(const [id,b] of Object.entries(state.brands)){const row=E('div','manualitem');row.append(E('strong','',b.name),E('p','',b.starter),button('Edit',()=>profileEdit(id)),button('Create campaign',()=>{$('campaignBrand').value=id;reset();generatedCopy();document.querySelector('[data-tab="planner"]').click();}));box.append(row);}
}
$('profileForm').addEventListener('submit',async e=>{
 e.preventDefault();const data={id:profileEditing};for(const [key,field] of Object.entries(profileFields))data[key]=$(field).value;
 try{await action(profileEditing?'profile-update':'profile',data);profileEdit(null);await refresh(true);}
 catch(e){showError(e.message,'profileError');}
});
function renderConnections(){
 const b=$('connectionBrand').value,c=state.connections[b]||{};
 for(const key of ['mastodon','threads','facebook','instagram','tiktok','linkedin','slack']){const label=key[0].toUpperCase()+key.slice(1);$(key+'State').textContent=c[key]?'Credentials saved':'Not connected';$(key+'Destination').textContent=state.text_destinations?.[b]?.[key]||'';$('disconnect'+label).disabled=!c[key];}
 for(const [key,id] of [['discord','discordState'],['youtube','youtubeState'],['bluesky','blueskyState']]){const n=$(id);n.className='chip'+(c[key]?' ok':'');n.textContent=c[key]?'Credentials saved':'Not connected';}
 $('disconnectDiscord').disabled=!c.discord;$('disconnectYoutube').disabled=!c.youtube;$('disconnectBluesky').disabled=!c.bluesky;$('disconnectTelegram').disabled=!c.telegram;$('telegramState').textContent=c.telegram?'Credentials saved':'Not connected';$('telegramDestination').textContent=state.telegram_destinations?.[b]||'';
 const box=$('manualPlatforms');box.replaceChildren();
 for(const [key,meta] of Object.entries(state.platforms)){if(meta.auto)continue;const n=E('div','manualitem');n.append(E('strong','',meta.name),E('p','',meta.note),link('Open ↗',meta.url));box.append(n);}
}
$('connectionBrand').addEventListener('change',()=>{showError('','connectionError');$('discordWebhook').value='';$('blueskyHandle').value='';$('blueskyPassword').value='';$('telegramToken').value='';$('telegramChannel').value='';$('mastodonToken').value='';$('threadsToken').value='';$('facebookToken').value='';$('instagramToken').value='';$('facebookPage').value='';$('instagramPage').value='';$('tiktokToken').value='';$('linkedinToken').value='';$('slackToken').value='';$('slackLabel').value='';renderConnections();});
$('saveDiscord').addEventListener('click',async()=>{
 try{await action('discord',{brand:$('connectionBrand').value,webhook:$('discordWebhook').value.trim()});$('discordWebhook').value='';showError('','connectionError');await refresh(true);}
 catch(e){showError(e.message,'connectionError');}
});
$('saveBluesky').addEventListener('click',async()=>{const b=$('saveBluesky');b.disabled=true;try{await action('bluesky',{brand:$('connectionBrand').value,handle:$('blueskyHandle').value.trim(),password:$('blueskyPassword').value.trim()});$('blueskyPassword').value='';showError('','connectionError');await refresh(true);}catch(e){showError(e.message,'connectionError');}finally{b.disabled=false;}});
$('saveTelegram').onclick=async()=>{const b=$('saveTelegram');b.disabled=true;try{await action('telegram',{brand:$('connectionBrand').value,token:$('telegramToken').value.trim(),channel:$('telegramChannel').value.trim()});$('telegramToken').value='';showError('','connectionError');await refresh(true);}catch(e){showError(e.message,'connectionError');}finally{b.disabled=false;}};
for(const key of ['mastodon','threads','facebook','instagram','tiktok','linkedin','slack']){const label=key[0].toUpperCase()+key.slice(1);$('save'+label).onclick=async()=>{const b=$('save'+label);b.disabled=true;try{await action(key,{brand:$('connectionBrand').value,token:$(key+'Token').value.trim(),label:key==='slack'?$('slackLabel').value.trim():undefined,host:key==='mastodon'?$('mastodonHost').value:undefined,page:['facebook','instagram'].includes(key)?$(key+'Page').value.trim():undefined});$(key+'Token').value='';showError('','connectionError');await refresh(true);}catch(e){showError(e.message,'connectionError');}finally{b.disabled=false;}};}
for(const [key,id] of [['linkedin','disconnectLinkedin'],['slack','disconnectSlack'],['tiktok','disconnectTiktok'],['facebook','disconnectFacebook'],['instagram','disconnectInstagram'],['mastodon','disconnectMastodon'],['threads','disconnectThreads'],['discord','disconnectDiscord'],['youtube','disconnectYoutube'],['bluesky','disconnectBluesky'],['telegram','disconnectTelegram']])$(id).addEventListener('click',async()=>{
 if(!confirm('Remove the local '+key+' connection? Pending campaigns assigned to it will require review.'))return;
 try{await action('disconnect',{brand:$('connectionBrand').value,platform:key});await refresh(true);}
 catch(e){showError(e.message,'connectionError');}
});
async function refresh(force=false){
 try{
  state=await response(await fetch('/api/social/state'));
  const ps=JSON.stringify(state.brands);if(ps!==profileSignature){profileSignature=ps;fillBrands();renderProfiles();}
  if(!initialized){reset();if(Object.keys(state.brands).length)generatedCopy();else document.querySelector('[data-tab="profiles"]').click();initialized=true;updateSetupMedia();}
  const next=JSON.stringify([state.brands,state.posts,state.assets,state.connections,state.telegram_destinations,state.text_destinations]);
  if(force||next!==signature){signature=next;refreshAssets();renderMetrics();renderWeek();renderList();renderConnections();renderSetup();renderDashboard();}
  $('socialNotice').hidden=true;$('dashboardNotice').hidden=true;
 }catch(e){$('dashboardNotice').hidden=false;$('dashboardNotice').textContent='Local manager connection lost. '+e.message;$('socialNotice').hidden=false;$('socialNotice').textContent='Local manager connection lost. Restart the application. '+e.message;}
}
document.addEventListener('ugn:show-group',async e=>{await refresh(true);selectedDay='';$('campaignFilter').value='all';$('campaignGroupFilter').value=e.detail.id;renderWeek();renderList();document.querySelector('[data-tab=planner]').click();});
document.addEventListener('ugn:attach-promo',async e=>{await refresh(true);$('campaignAsset').value=e.detail.asset;setAssetPreview();document.querySelector('[data-tab=planner]').click();$('campaignForm').scrollIntoView({block:'start'});});
refresh(true);setInterval(refresh,4000);
})();
