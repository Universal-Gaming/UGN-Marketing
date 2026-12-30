'use strict';
(() => {
const $=id=>document.getElementById(id);
const el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;if(cls)n.className=cls;return n;};
let signature='',loading=false,state=null,submitting=false;
function error(text=''){$('imageError').textContent=text;$('imageError').hidden=!text;}
async function api(path,body){
 const options={};
 if(body){const s=await fetch('/api/status').then(r=>r.json());Object.assign(options,{method:'POST',headers:{'Content-Type':'application/json','X-UGN-Token':s.token},body:JSON.stringify(body)});}
 const r=await fetch(path,options);const d=await r.json();if(!r.ok)throw Error(d.error||'Local engine request failed.');return d;
}
function button(text,fn){const b=el('button',text,'tiny');b.type='button';b.addEventListener('click',fn);return b;}
function render(){
 const select=$('imageCheckpoint'),prior=select.value;select.replaceChildren();
 select.append(new Option(state.checkpoints.length?'Choose a checkpoint':'No checkpoint installed',''));
 for(const m of state.checkpoints)select.add(new Option(m,m));if(state.checkpoints.includes(prior))select.value=prior;else if(state.checkpoints.length===1)select.value=state.checkpoints[0];
 $('imageAvailability').textContent=!state.engine_enabled?'Local GPU engine is off. Start with Video.cmd.':state.checkpoints.length?'Checkpoint available. Image and video renders share one queue.':'Add an SD 1.5 or SDXL checkpoint, then refresh.';
 $('generateImage').disabled=submitting||!state.engine_enabled||!select.value;
 const list=$('imageJobs');list.replaceChildren();if(!state.jobs.length)list.append(el('p','No local image jobs yet.','quiet'));
 for(const j of state.jobs){const row=el('div','','marketing-entry');row.append(el('strong',j.prompt.slice(0,120)),el('p',j.status+' · '+j.stage+' · '+j.width+' × '+j.height,'muted'));
  if(j.error)row.append(el('p',j.error,'error'));
  if(j.status==='complete'&&j.image){let im=el('img');im.className='generated-picture';im.src=j.image;im.alt='Generated image';im.loading='lazy';row.append(im);let a=el('a','Download PNG','tiny');a.href=j.image;a.download='ugn-image-'+j.id.slice(0,8)+'.png';row.append(a,button('Use in Graphics Studio',()=>document.dispatchEvent(new CustomEvent('ugn:image-background',{detail:{url:j.image}}))));}
  else if(['queued','running'].includes(j.status)){let p=el('progress','','metricbar');p.max=100;p.value=j.progress||0;row.append(p,button('Cancel',async()=>{try{await api('/api/cancel',{id:j.id});await refresh(true);}catch(e){error(e.message);}}));}
  list.append(row);
 }
}
async function refresh(force=false){if(loading)return;loading=true;try{state=await api('/api/images');const sig=JSON.stringify(state);if(force||sig!==signature){signature=sig;render();}}catch(e){error(e.message);}finally{loading=false;}}
$('imageCheckpoint').addEventListener('change',()=>{$('generateImage').disabled=submitting||!state?.engine_enabled||!$('imageCheckpoint').value;});
$('refreshImages').addEventListener('click',()=>refresh(true));
$('imageForm').addEventListener('submit',async e=>{e.preventDefault();error();submitting=true;$('generateImage').disabled=true;try{await api('/api/images',{checkpoint:$('imageCheckpoint').value,prompt:$('imagePrompt').value,negative:$('imageNegative').value,aspect:$('imageAspect').value,steps:Number($('imageSteps').value),seed:$('imageSeed').value});await refresh(true);}catch(err){error(err.message);}finally{submitting=false;$('generateImage').disabled=!state?.engine_enabled||!$('imageCheckpoint').value;}});
document.querySelector('[data-tab=imageLab]').addEventListener('click',()=>refresh(true));
setInterval(()=>{if($('imageLab').classList.contains('active'))refresh();},3000);
})();
