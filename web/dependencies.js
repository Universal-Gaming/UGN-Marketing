(()=>{'use strict';
const $=id=>document.getElementById(id);
async function refresh(){try{const r=await fetch('/api/dependencies'),d=await r.json();$('dependencyStatus').textContent=(d.portable?'Portable FFmpeg installed. ':d.available?'FFmpeg available. ':'FFmpeg not detected. ')+d.message;$('installMedia').disabled=!d.supported||d.status==='installing'||d.portable;if(d.status==='installing')setTimeout(refresh,2000);}catch(e){$('dependencyStatus').textContent='Cannot check media tools.';}}
$('checkMedia').onclick=refresh;
$('installMedia').onclick=async()=>{if(!confirm('Download the pinned FFmpeg package (about 39 MB) into this folder?'))return;$('installMedia').disabled=true;try{const s=await (await fetch('/api/status')).json();const r=await fetch('/api/dependencies/install',{method:'POST',headers:{'Content-Type':'application/json','X-UGN-Token':s.token},body:JSON.stringify({confirm:true})});const d=await r.json();if(!r.ok)throw Error(d.error);await refresh();}catch(e){$('dependencyStatus').textContent=e.message;$('installMedia').disabled=false;}};
document.querySelector('[data-tab=system]').addEventListener('click',refresh);refresh();
})();
