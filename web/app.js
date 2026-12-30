'use strict';
const $ = id => document.getElementById(id);
const templates = {
 community: 'Cinematic flyover of an original block-built fantasy world at twilight, four glowing portals converge into a majestic floating hub, adventurous voxel travelers cross the bridge toward colorful realms, cyan and violet energy, gentle forward camera glide, polished lighting, no text or logos.',
 game: 'An original voxel wilderness on a distant planet, a traveler builds a cozy timber shelter beside a glowing turquoise river, giant trees sway, tiny woodland creatures move, golden sunlight through leaves, slow tracking shot, cinematic game trailer.',
 space: 'An epic cinematic opening in deep space, luminous purple and cyan particles orbit a dark metallic planet, a sweeping camera reveals a bright nebula and a radiant horizon, elegant motion and subtle film grain, empty center for a title to be added later.'
};
const dimensions = {draft:{wide:[384,224],vertical:[224,384],square:[320,320]},balanced:{wide:[512,288],vertical:[288,512],square:[384,384]},'480p':{wide:[832,480],vertical:[480,832],square:[480,480]}};
const defaults = {draft:[17,20],balanced:[33,25],'480p':[33,30]};
let preset='draft', status=null, jobs=[], previewId=null, refData=null, submitting=false, gallerySignature='', latestPreview=null;
function el(tag,cls,txt){const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined)n.textContent=txt;return n;}
function btn(text,fn,cls='tiny'){const b=el('button',cls,text);b.type='button';b.addEventListener('click',fn);return b;}
function link(text,href,download){const a=el('a','tiny',text);a.href=href;if(download)a.download=download;return a;}
function showTab(id){
 const page=id==='calendar'?'planner':id;
 document.querySelectorAll('.tab').forEach(n=>n.classList.toggle('active',n.id===page));
 $('planner').classList.toggle('calendar-view',id==='calendar');
 $('plannerHeading').textContent=id==='calendar'?'Calendar':'Posts';
 $('plannerSubtitle').textContent=id==='calendar'?'Review the publishing schedule and move drafts.':'Compose, review, schedule and publish your posts.';
 const advanced=document.querySelector('.advanced-nav');if(advanced?.querySelector('[data-tab="'+id+'"]'))advanced.open=true;
 $('studioSidebar').classList.remove('open');$('mobileNav').setAttribute('aria-expanded','false');
 window.scrollTo(0,0);
 document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n.dataset.tab===id));
 if(id==='gallery')renderGallery(true);
 if(id==='system')refreshStatus();
}
document.querySelectorAll('[data-tab]').forEach(n=>n.addEventListener('click',()=>showTab(n.dataset.tab)));
$('mobileNav').addEventListener('click',()=>{const opened=$('studioSidebar').classList.toggle('open');$('mobileNav').setAttribute('aria-expanded',String(opened));});
function workspaceGo(id){document.querySelector('[data-tab="'+id+'"]').click();}
for(const [button,tab] of Object.entries({dashboardCalendar:'calendar',dashboardPosts:'planner',dashboardCampaigns:'campaignStudio',dashboardAccounts:'connections',dashboardDesign:'graphics',dashboardVideo:'create',dashboardProduction:'production',dashboardLibrary:'gallery',dashboardBrand:'profiles'}))$(button).onclick=()=>workspaceGo(tab);
$('dashboardNewPost').onclick=()=>{workspaceGo('planner');$('resetCampaign').click();$('campaignTitle').focus();};
$('plannerNewPost').onclick=()=>{workspaceGo('planner');$('resetCampaign').click();$('campaignTitle').focus();$('campaignForm').scrollIntoView({block:'start'});};
$('libraryImport').onclick=()=>{workspaceGo('planner');$('importVideo').focus();$('importVideo').scrollIntoView({block:'center'});};
$('prompt').addEventListener('input', ()=>{$('charCount').textContent=$('prompt').value.length+' / 4000';});
$('clearPrompt').addEventListener('click',()=>{$('prompt').value='';$('prompt').dispatchEvent(new Event('input'));});
document.querySelectorAll('[data-template]').forEach(n=>n.addEventListener('click',()=>{$('prompt').value=templates[n.dataset.template];$('prompt').dispatchEvent(new Event('input'));}));
function choosePreset(name,reset=true){
 preset=name;document.querySelectorAll('[data-preset]').forEach(n=>n.classList.toggle('chosen',n.dataset.preset===name));
 if(reset){$('frames').value=defaults[name][0];$('steps').value=defaults[name][1];}
 updateForm();
}
document.querySelectorAll('[data-preset]').forEach(n=>n.addEventListener('click',()=>choosePreset(n.dataset.preset)));
for (const id of ['aspect','frames','steps','model'])$(id).addEventListener('change',updateForm);
$('reference').addEventListener('change',()=>{
 const f=$('reference').files[0];refData=null;$('referencePreview').hidden=true;
 if(!f)return;
 if(f.size>8*1024*1024||!['image/png','image/jpeg'].includes(f.type)){error('Choose a JPG or PNG no larger than 8 MB.');$('reference').value='';return;}
 const r=new FileReader();r.onload=()=>{refData=r.result;$('referencePreview').src=refData;$('referencePreview').hidden=false;};r.onerror=()=>error('Could not read reference image.');r.readAsDataURL(f);
});
function updateForm(){
 const model=$('model').value, aspect=$('aspect').value;
 const isVace=model==='vace';
 $('referenceBox').hidden=!isVace;
 $('modelHint').textContent=isVace?'Optional model: generate from a reference image + prompt. More memory and setup required.':'Lightweight starting model, designed for shorter clips.';
 for(const o of $('frames').options) o.disabled=(preset==='480p'||isVace)&&Number(o.value)>33;
 if($('frames').selectedOptions[0].disabled)$('frames').value='33';
 const [w,h]=dimensions[preset][aspect], frames=Number($('frames').value);
 $('renderInfo').textContent=w+' × '+h+' · '+(frames/16).toFixed(1)+' sec · 16 FPS · MP4 (silent)'+(preset==='480p'||frames>33||isVace?' · Higher memory use':' · Laptop profile');
 $('generate').disabled=submitting||!status?.ready||!status?.installed?.[model];
}
function error(msg){$('formError').hidden=!msg;$('formError').textContent=msg||'';}
async function json(url,options){const r=await fetch(url,options);let d=await r.json();if(!r.ok)throw new Error(d.error||'Request failed.');return d;}
async function refreshStatus(){
 try{
  status=await json('/api/status');
  $('topStatus').classList.toggle('ready',status.ready);
  $('topStatus').lastElementChild.textContent=status.ready?'Local engine ready':status.preview?'Manager · GPU off':'Engine offline';
  $('notice').hidden=status.ready;
  $('notice').textContent=status.preview?'Manager-only mode. Install video models, then launch Start UGN Marketing with Video.cmd to generate AI clips. Social scheduling still works.':status.ready?'':'Local engine unavailable. Close this window and restart Start UGN Marketing with Video.cmd.';
  renderSystem();updateForm();
 }catch(e){status=null;$('topStatus').classList.remove('ready');$('topStatus').lastElementChild.textContent='Connection lost';$('notice').hidden=false;$('notice').textContent='Local application disconnected. Restart UGN Marketing.';updateForm();}
}
$('refreshSystem').addEventListener('click',refreshStatus);
function renderSystem(){
 const h=$('hardware');h.replaceChildren();
 for(const [label,value] of [['Engine',status.ready?'Online':status.preview?'Preview only':'Offline'],['GPU',status.gpu?.name||'Not detected'],['VRAM',status.gpu?status.gpu.vram+' GiB':'—'],['GPU memory free',status.gpu?status.gpu.free+' GiB':'—'],['Disk free',status.disk+' GB'],['Output','data/videos']]){
  const m=el('div','metric');m.append(el('span','',label),el('strong','',value));h.append(m);
 }
 const l=$('modelLibrary');l.replaceChildren();
 for(const [key,title,desc,cmd] of [['t2v','Wan 2.1 T2V · 1.3B','Text-to-video. Approximately 9.8 GB of model files.','Install Video Engine.cmd'],['vace','Wan 2.1 VACE · 1.3B','Reference-image guidance. Adds approximately 4.3 GB, sharing the base encoder and VAE.','Install Reference Model.cmd']]){
  const n=el('div','modelrow');
  n.append(el('span','chip'+(status.installed[key]?' ok':''),status.installed[key]?'Installed':'Not installed'),el('strong','',title),el('p','',desc));
  if(!status.installed[key])n.append(el('p','','Run '+cmd+' while the studio is closed.'));
  l.append(n);
 }
}
$('form').addEventListener('submit',async e=>{
 e.preventDefault();error('');
 if(!$('prompt').value.trim()){error('Enter a video prompt.');return;}
 if($('model').value==='vace'&&!refData){error('Choose a reference image for VACE.');return;}
 submitting=true;updateForm();
 try{
  await json('/api/jobs',{method:'POST',headers:{'Content-Type':'application/json','X-UGN-Token':status.token},body:JSON.stringify({prompt:$('prompt').value,negative:$('negative').value,model:$('model').value,preset,aspect:$('aspect').value,frames:Number($('frames').value),steps:Number($('steps').value),seed:$('seed').value,reference:$('model').value==='vace'?refData:null})});
  await refreshJobs();
 }catch(e){error(e.message);}finally{submitting=false;updateForm();}
});
async function cancel(job){try{await json('/api/cancel',{method:'POST',headers:{'Content-Type':'application/json','X-UGN-Token':status.token},body:JSON.stringify({id:job.id})});await refreshJobs();}catch(e){error(e.message);}}
function reuse(j){
 $('prompt').value=j.prompt;$('prompt').dispatchEvent(new Event('input'));$('negative').value=j.negative;$('model').value=j.model;$('aspect').value=j.aspect;choosePreset(j.preset,false);$('frames').value=j.frames;$('steps').value=j.steps;$('seed').value=j.seed;refData=null;$('reference').value='';$('referencePreview').hidden=true;updateForm();showTab('create');error(j.model==='vace'?'Choose the reference image again.':'');
}
function view(j){
 previewId=j.id;
 const stage=$('previewStage'),bar=$('resultBar');stage.replaceChildren();
 const v=el('video');v.controls=true;v.preload='metadata';v.src=j.video;v.poster=j.thumbnail;v.playsInline=true;stage.append(v);
 bar.replaceChildren(el('span','',j.width+' × '+j.height+' · '+((j.actual_frames||j.frames)/j.fps).toFixed(1)+' sec · seed '+j.seed),link('Download MP4',j.video,'UGN-Marketing-'+j.id.slice(0,8)+'.mp4'),btn('Reuse',()=>reuse(j)));
}
function renderQueue(){
 const list=$('queueList');list.replaceChildren();
 const pending=jobs.filter(j=>j.status==='queued'||j.status==='running');
 const relevant=jobs.filter(j=>j.status!=='complete').slice(0,15);
 $('queueCount').textContent=pending.length+' active / queued';
 if(!relevant.length){list.append(el('div','quiet','No renders queued.'));return;}
 for(const j of relevant){
  const n=el('div','queueitem'),title=el('div');
  title.append(el('strong','',j.prompt),el('small','',j.stage+' · '+j.width+' × '+j.height+' · '+j.status));
  n.append(title);
  if(['queued','running'].includes(j.status))n.append(btn(j.cancel_requested?'Stopping…':'Cancel',()=>cancel(j)));
  else n.append(btn('Reuse',()=>reuse(j)));
  if(j.status==='running'){
   const pr=el('progress','progress');pr.max=100;pr.value=j.progress||0;n.append(pr);
  }
  if(j.status==='failed'){
   let message=j.error||'Render failed.';
   if(/out of memory|cuda|allocation/i.test(message))message+=' Try Draft, 17 frames, and close other GPU-heavy apps.';
   n.append(el('div','error',message));
  }
  list.append(n);
 }
}
function clipCard(j,full){
 const n=el('article','clip-card');
 if(full){
  const v=el('video');v.controls=true;v.preload='none';v.src=j.video;v.poster=j.thumbnail;v.playsInline=true;n.append(v);
 }else{
  const image=el('img');image.src=j.thumbnail;image.loading='lazy';image.alt='Generated video first frame';image.tabIndex=0;image.addEventListener('click',()=>{view(j);showTab('create');});image.addEventListener('keydown',e=>{if(e.key==='Enter'){view(j);showTab('create');}});n.append(image);
 }
 const info=el('div','clip-details');const title=el('p','clip-title',j.prompt);title.title=j.prompt;info.append(title,el('p','',j.width+' × '+j.height+' · '+((j.actual_frames||j.frames)/j.fps).toFixed(1)+' sec'));
 if(full){const acts=el('div','clip-actions');acts.append(link('Download',j.video,'UGN-Marketing-'+j.id.slice(0,8)+'.mp4'),btn('Reuse prompt',()=>reuse(j)));info.append(acts);}
 n.append(info);return n;
}
function renderGallery(force=false){
 const complete=jobs.filter(j=>j.status==='complete');$('galleryCount').textContent=complete.length;
 const signature=complete.map(j=>j.id).join(',');
 if(!force&&signature===gallerySignature)return;gallerySignature=signature;
 for(const [id,arr,full] of [['recentList',complete.slice(0,3),false],['galleryList',complete,true]]){
  const l=$(id);l.replaceChildren();
  if(!arr.length)l.append(el('div','quiet','Your completed videos will appear here.'));
  else arr.forEach(j=>l.append(clipCard(j,full)));
 }
 if(complete[0]&&(!previewId||latestPreview!==complete[0].id)){latestPreview=complete[0].id;view(complete[0]);}
}
async function refreshJobs(){try{jobs=(await json('/api/jobs')).jobs;renderQueue();renderGallery();}catch(e){/* status polling surfaces disconnection */}}
renderGallery(true);updateForm();refreshStatus();refreshJobs();
setInterval(refreshStatus,10000);setInterval(refreshJobs,2200);
