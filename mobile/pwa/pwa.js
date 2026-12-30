'use strict';
(() => {
  const state=document.getElementById('offlineStatus');
  const panel=document.getElementById('installPanel');
  const button=document.getElementById('installButton');
  const standalone=()=>matchMedia('(display-mode: standalone)').matches||navigator.standalone===true;
  let installPrompt=null;
  const ios=/iPad|iPhone|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
  if(standalone())panel.hidden=true;
  else if(ios)document.getElementById('installInstructions').textContent='On iPhone or iPad: open in Safari, tap Share, then Add to Home Screen. If shown, keep Open as Web App enabled.';
  else document.getElementById('installInstructions').textContent='Use your browser’s Install app or Add to Home Screen menu. You can also use the workspace directly here.';
  window.addEventListener('beforeinstallprompt', event => {
    event.preventDefault();installPrompt=event;button.hidden=false;
  });
  button.addEventListener('click',async()=>{
    if(!installPrompt)return;
    button.disabled=true;
    try{await installPrompt.prompt();await installPrompt.userChoice;}finally{installPrompt=null;button.hidden=true;button.disabled=false;}
  });
  window.addEventListener('appinstalled',()=>{panel.hidden=true;button.hidden=true;});
  if(!('serviceWorker' in navigator)){
    state.textContent='Offline installation is unavailable in this browser. You can still use the planner online.';return;
  }
  const setStatus=()=>{state.textContent=navigator.serviceWorker.controller?'Offline ready · data stays on this device':'Preparing offline access…';};
  navigator.serviceWorker.addEventListener('controllerchange',setStatus);
  window.addEventListener('online',setStatus);
  window.addEventListener('offline',setStatus);
  navigator.serviceWorker.register('./sw.js',{scope:'./'}).then(async()=>{
    await navigator.serviceWorker.ready;setStatus();
  }).catch(()=>{state.textContent='Offline setup failed. Reload while connected to retry.';});
  setStatus();
})();
