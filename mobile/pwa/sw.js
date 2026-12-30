'use strict';
// Build replaces the hash; cache and scope are isolated to UGN Marketing.
const CACHE_PREFIX = 'ugn-marketing-pwa-';
const CACHE = CACHE_PREFIX + '__BUILD_HASH__';
const FILES = ['index.html','app.js','studio.js','style.css','ugn-studios.jpeg','manifest.webmanifest','pwa.js','pwa.css','icon-192.png','icon-512.png','icon-maskable-512.png','apple-touch-icon.png'];
const urls = FILES.map(path => new URL(path,self.registration.scope).href);
const shell = new URL('index.html',self.registration.scope).href;
self.addEventListener('install',event=>{
  event.waitUntil((async()=>{
    const cache=await caches.open(CACHE);
    await cache.addAll(urls.map(url=>new Request(url,{cache:'reload'})));
    // First use activates immediately; later updates wait until old app windows close.
  })());
});
self.addEventListener('activate',event=>{
  event.waitUntil((async()=>{
    for(const k of await caches.keys()) if(k.startsWith(CACHE_PREFIX)&&k!==CACHE) await caches.delete(k);
    await self.clients.claim();
  })());
});
self.addEventListener('fetch',event=>{
  if(event.request.method!=='GET')return;
  const url=new URL(event.request.url);
  if(url.origin!==self.location.origin||!url.href.startsWith(self.registration.scope))return;
  if(event.request.mode==='navigate'){
    // Serve one version of the app shell, keeping JS/CSS and HTML consistent through updates.
    event.respondWith((async()=>{
      const cache=await caches.open(CACHE);
      return await cache.match(shell)||await fetch(event.request);
    })());
    return;
  }
  if(!urls.includes(url.href))return;
  event.respondWith((async()=>{
    const cache=await caches.open(CACHE);
    return await cache.match(url.href)||await fetch(event.request);
  })());
});
