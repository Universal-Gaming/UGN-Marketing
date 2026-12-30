'use strict';
(() => {
const by=id=>document.getElementById(id);
const node=(tag,text='',cls='')=>{let n=document.createElement(tag);n.textContent=text;if(cls)n.className=cls;return n;};
const platforms=['discord','youtube','tiktok','instagram','facebook','x','reddit','bluesky','telegram','mastodon','threads','linkedin','slack','pinterest','website','other'];
const numbers=['impressions','clicks','engagements','conversions'];
const columns=['date','platform','campaign',...numbers];
const state={audits:[],links:[],metrics:[]};let currentAudit=null,loaded=false;
const msg=(id,text='')=>{by(id).textContent=text;by(id).hidden=!text;};
const read=async()=>{const r=await fetch('/api/marketing/state');if(!r.ok)throw Error('Could not read local marketing data.');return r.json();};
async function act(action,body){
 const sr=await fetch('/api/status');if(!sr.ok)throw Error('Local app unavailable.');
 const status=await sr.json();
 const r=await fetch('/api/marketing/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-UGN-Token':status.token},body:JSON.stringify(body)});
 const d=await r.json();if(!r.ok)throw Error(d.error||'Request failed.');return d;
}
function saveFile(name,data,type){const url=URL.createObjectURL(new Blob([data],{type}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);}
function button(label,fn){let b=node('button',label,'tiny');b.type='button';b.addEventListener('click',fn);return b;}
async function copy(text){try{await navigator.clipboard.writeText(text);}catch{const t=document.createElement('textarea');t.value=text;document.body.append(t);t.select();document.execCommand('copy');t.remove();}}
function renderAudit(a){
 currentAudit=a;const box=by('auditResult');box.replaceChildren();box.className='';by('saveAudit').disabled=!a;
 if(!a){box.append(node('p','Run an audit to see findings.','quiet'));return;}
 box.append(node('p',a.url,'muted'),node('div',a.score+'/100','audit-score'),node('p','Local checklist · '+a.checks.filter(x=>x.pass).length+' of '+a.checks.length+' checks passed.','hint'),node('h3',a.title||'No page title'),node('p',a.description||'No meta description','muted'),node('p',a.size_bytes.toLocaleString()+' HTML bytes · '+a.links+' links detected','hint'));
 for(const c of a.checks){const row=node('div','','audit-check');row.append(node('span',c.pass?'Pass':'Review','audit-mark '+(c.pass?'pass':'warn')));const detail=node('div');detail.append(node('strong',c.name),node('p',c.detail,'muted'));if(c.fix)detail.append(node('p',c.fix));row.append(detail);box.append(row);}
}
function renderHistory(){
 const h=by('auditHistory');h.replaceChildren();
 if(!state.audits.length)h.append(node('p','No audits yet.','quiet'));
 for(const a of state.audits){const row=node('div','','marketing-entry');row.append(node('strong',a.score+'/100 · '+(a.title||a.url)),node('p',new Date(a.checked_at).toLocaleString(),'muted'),button('View audit',()=>renderAudit(a)));h.append(row);}
}
function renderLinks(){let box=by('utmLinks');box.replaceChildren();for(const u of state.links){let row=node('div','','marketing-entry');row.append(node('p',u),button('Copy URL',()=>copy(u)));box.append(row);}}
by('seoForm').addEventListener('submit',async e=>{e.preventDefault();by('runSeo').disabled=true;by('runSeo').textContent='Auditing…';msg('seoError');try{const a=await act('audit',{url:by('seoUrl').value.trim()});state.audits=(await read()).audits;renderHistory();renderAudit(a);}catch(err){msg('seoError',err.message);}finally{by('runSeo').disabled=false;by('runSeo').textContent='Run page audit';}});
by('saveAudit').addEventListener('click',()=>{if(currentAudit)saveFile('ugn-seo-audit.json',JSON.stringify(currentAudit,null,2),'application/json');});
by('utmForm').addEventListener('submit',async e=>{e.preventDefault();msg('utmError');try{await act('link',{url:by('utmUrl').value,source:by('utmSource').value,medium:by('utmMedium').value,campaign:by('utmCampaign').value,content:by('utmContent').value});state.links=(await read()).links;renderLinks();}catch(err){msg('utmError',err.message);}});
for(const p of platforms){by('metricPlatform').add(new Option(p,p));by('analyticsFilter').add(new Option(p,p));}
by('analyticsFilter').add(new Option('All platforms','all'),0);by('analyticsFilter').value='all';
const today=new Date();by('metricDate').value=today.getFullYear()+'-'+String(today.getMonth()+1).padStart(2,'0')+'-'+String(today.getDate()).padStart(2,'0');
for(const key of numbers){const wrap=node('div'),label=node('label',key[0].toUpperCase()+key.slice(1));label.htmlFor='metric-'+key;const input=node('input');input.id='metric-'+key;input.type='number';input.min='0';input.max='1000000000000';input.step='1';input.value='0';input.required=true;wrap.append(label,input);by('metricInputs').append(wrap);}
function rows(){return state.metrics.filter(r=>by('analyticsFilter').value==='all'||r.platform===by('analyticsFilter').value);}
function totals(rr){return Object.fromEntries(numbers.map(k=>[k,rr.reduce((a,r)=>a+r[k],0)]));}
function metricCard(key,value){let d=node('div','','metriccard');d.append(node('span',key),node('strong',value));return d;}
function renderMetrics(){
 const ic=by('ideasCampaign'),iv=ic.value;ic.replaceChildren(new Option('No metrics',''),...Array.from(new Set(state.metrics.map(r=>r.campaign))).sort().map(c=>new Option(c,c)));if(Array.from(ic.options).some(o=>o.value===iv))ic.value=iv;
 const ps=by('performanceCampaign'),pv=ps.value;ps.replaceChildren(new Option('All campaigns',''),...Array.from(new Set(state.metrics.map(r=>r.campaign))).sort().map(c=>new Option(c,c)));if(Array.from(ps.options).some(o=>o.value===pv))ps.value=pv;
 const select=by('recommendCampaign'),current=select.value;select.replaceChildren(new Option('Choose campaign',''),...Array.from(new Set(state.metrics.map(r=>r.campaign))).sort().map(c=>new Option(c,c)));if(Array.from(select.options).some(o=>o.value===current))select.value=current;
 const rr=rows(),t=totals(rr);const cards=by('analyticsCards');cards.replaceChildren(metricCard('Impressions',t.impressions.toLocaleString()),metricCard('Clicks',t.clicks.toLocaleString()),metricCard('CTR',t.impressions?(100*t.clicks/t.impressions).toFixed(2)+'%':'—'),metricCard('Engagements',t.engagements.toLocaleString()),metricCard('Conversions',t.conversions.toLocaleString()),metricCard('Engagement rate',t.impressions?(100*t.engagements/t.impressions).toFixed(2)+'%':'—'));
 const chart=by('metricChart');chart.replaceChildren();const group=platforms.map(p=>({p,t:totals(rr.filter(r=>r.platform===p))})).filter(x=>Object.values(x.t).some(n=>n>0));const max=Math.max(1,...group.map(x=>x.t.impressions));
 if(!group.length)chart.append(node('p','No measured performance yet. Add or import results.','quiet'));
 for(const g of group){let row=node('div','','marketing-entry'),bar=node('progress','','metricbar');bar.max=max;bar.value=g.t.impressions;row.append(node('strong',g.p),node('p',g.t.impressions.toLocaleString()+' impressions · '+g.t.clicks.toLocaleString()+' clicks','muted'),bar);chart.append(row);}
 const list=by('metricRows');list.replaceChildren();if(!rr.length)list.append(node('p','No measurements.','quiet'));
 for(const r of rr.slice(0,150)){const row=node('div','','marketing-entry');row.append(node('strong',r.campaign),node('p',r.date+' · '+r.platform+' · '+r.impressions.toLocaleString()+' impressions · '+r.clicks.toLocaleString()+' clicks','muted'),button('Edit',()=>{by('metricDate').value=r.date;by('metricPlatform').value=r.platform;by('metricCampaign').value=r.campaign;for(const k of numbers)by('metric-'+k).value=r[k];}),button('Remove',async()=>{if(!confirm('Remove this local measurement?'))return;try{Object.assign(state,await act('remove-metric',r));renderMetrics();}catch(e){msg('metricError',e.message);}}));list.append(row);}
 if(rr.length>150)list.append(node('p','Showing latest 150 rows; export includes all filtered rows.','hint'));
}
let performanceReport=null;
const dateString=d=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
by('performanceEnd').value=dateString(new Date());const periodStart=new Date();periodStart.setDate(periodStart.getDate()-6);by('performanceStart').value=dateString(periodStart);
function renderPerformance(d){const box=by('performanceResults');box.replaceChildren();box.append(node('p',d.start+' to '+d.end+' vs '+d.previous_start+' to '+d.previous_end,'hint'));const fmt=(t,k)=>t?.[k]===null||t?.[k]===undefined?'Unavailable':t[k].toLocaleString();for(const p of [d.overall,...d.platforms]){const row=node('div','','marketing-entry');row.append(node('strong',p.platform==='all'?'All selected records':p.platform),node('p','Measured days: '+p.current.days+'/'+d.period_days+' current · '+p.previous.days+'/'+d.period_days+' previous','hint'));for(const [key,label] of [['impressions','Impressions'],['clicks','Clicks'],['engagements','Engagements'],['conversions','Conversions'],['ctr','CTR (%)'],['conversion_per_click','Conversions / clicks (%)']])row.append(node('p',label+': '+fmt(p.current.totals,key)+' current · '+fmt(p.previous.totals,key)+' prior'));if(p.change)row.append(node('p','Recorded changes: '+Object.entries(p.change).map(([k,v])=>k+' '+(v>=0?'+':'')+v.toLocaleString()).join(' · '),'hint'));box.append(row);}const daily=node('div','','marketing-entry');daily.append(node('strong','Daily impressions'));const max=Math.max(1,...d.daily.map(x=>x.measurement.totals?.impressions||0));for(const day of d.daily){const line=node('div');line.append(node('p',day.date+' · '+fmt(day.measurement.totals,'impressions')));if(day.measurement.totals){const bar=node('progress','','metricbar');bar.max=max;bar.value=day.measurement.totals.impressions;line.append(bar);}daily.append(line);}box.append(daily);}
by('performanceRun').onclick=async()=>{const box=by('performanceResults');box.textContent='Calculating recorded results…';by('exportPerformance').disabled=true;try{performanceReport=await act('performance',{campaign:by('performanceCampaign').value,start:by('performanceStart').value,end:by('performanceEnd').value});renderPerformance(performanceReport);by('exportPerformance').disabled=false;}catch(e){box.textContent=e.message;}};
by('exportPerformance').onclick=()=>{if(performanceReport)saveFile('ugn-performance-report.json',JSON.stringify(performanceReport,null,2),'application/json');};
by('analyticsFilter').addEventListener('change',renderMetrics);
by('recommendRun').onclick=async()=>{const box=by('recommendResults');box.replaceChildren();try{if(!by('recommendCampaign').value)throw Error('Choose a recorded campaign.');const r=await fetch('/api/marketing/recommendations?campaign='+encodeURIComponent(by('recommendCampaign').value)),d=await r.json();if(!r.ok)throw Error(d.error);if(d.rows)box.append(node('p',d.rows+' measurements · '+d.first+' to '+d.last,'hint'));for(const p of d.platforms)box.append(node('p',p.platform+' · '+p.impressions.toLocaleString()+' impressions · CTR '+(p.ctr===null?'Unavailable':p.ctr+'%')+' · '+p.conversions+' conversions'));for(const a of d.advice)box.append(node('p',a));}catch(e){box.append(node('p',e.message,'hint'));}};
by('metricForm').addEventListener('submit',async e=>{e.preventDefault();msg('metricError');let r={date:by('metricDate').value,platform:by('metricPlatform').value,campaign:by('metricCampaign').value};for(const k of numbers)r[k]=Number(by('metric-'+k).value);try{Object.assign(state,await act('metric',r));renderMetrics();}catch(err){msg('metricError',err.message);}});
function cell(value){let s=String(value);if(/^[=+\-@\t\r]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"';}
by('exportMetrics').addEventListener('click',()=>saveFile('ugn-campaign-analytics.csv',columns.join(',')+'\r\n'+rows().map(r=>columns.map(k=>cell(r[k])).join(',')).join('\r\n'),'text/csv'));
by('csvTemplate').addEventListener('click',()=>saveFile('ugn-analytics-template.csv',columns.join(',')+'\r\n','text/csv'));
by('metricsFile').addEventListener('change',async e=>{msg('metricError');const f=e.target.files?.[0];if(!f)return;try{if(f.size>2_000_000)throw Error('CSV must be below 2 MB.');Object.assign(state,await act('import',{csv:await f.text()}));renderMetrics();}catch(err){msg('metricError',err.message);}finally{e.target.value='';}});
function statsPlatform(){by('statsKeyBox').hidden=by('statsPlatform').value!=='youtube';by('statsUrl').placeholder=by('statsPlatform').value==='youtube'?'https://www.youtube.com/watch?v=...':'https://bsky.app/profile/.../post/...';}
function renderPublicStats(){const box=by('publicStatsList');box.replaceChildren();by('statsKey').placeholder=state.youtube_stats_key_saved?'Key saved locally (leave blank to use)':'Your restricted API key';by('forgetStatsKey').disabled=!state.youtube_stats_key_saved;const seen=new Set();for(const s of state.public_stats||[]){const id=s.platform+' '+s.id;if(seen.has(id))continue;seen.add(id);const row=node('div','','marketing-entry');row.append(node('strong',(s.label||s.platform)+' · '+new Date(s.checked_at).toLocaleString()),node('p',s.url,'muted'),node('p',Object.entries(s.counts).map(([k,v])=>k+': '+(v===null?'Unavailable':v.toLocaleString())).join(' · ')),button('Refresh this post',()=>{by('statsPlatform').value=s.platform;by('statsUrl').value=s.url;by('statsLabel').value=s.label;statsPlatform();by('publicStatsForm').scrollIntoView({block:'center'});}));const previous=(state.public_stats||[]).find(x=>x.platform===s.platform&&x.id===s.id&&x!==s);if(previous){const delta=Object.entries(s.counts).filter(([k,v])=>v!==null&&previous.counts[k]!=null).map(([k,v])=>k+' '+(v-previous.counts[k]>=0?'+':'')+(v-previous.counts[k]));if(delta.length)row.append(node('p','Change since previous snapshot: '+delta.join(' · '),'hint'));}if(!(state.watches||[]).some(w=>w.platform===s.platform&&w.post_id===s.id))row.append(button('Monitor post',async()=>{try{Object.assign(state,await act('watch-add',{platform:s.platform,id:s.id,hours:Number(by('watchHours').value)}));renderPublicStats();}catch(e){msg('publicStatsError',e.message);}}));box.append(row);}renderWatches();if(!seen.size)box.append(node('p','No public post statistics yet.','quiet'));}
function renderWatches(){const box=by('watchList');box.replaceChildren();for(const w of state.watches||[]){const row=node('div','','marketing-entry');row.append(node('strong',w.label||w.platform),node('p',w.url,'muted'),node('p',w.enabled?'Every '+w.hours+'h · next '+new Date(w.next_at*1000).toLocaleString():'Paused','hint'));if(w.last_error)row.append(node('p',w.last_error,'hint'));for(const [label,action] of [[w.enabled?'Pause':'Resume',w.enabled?'pause':'resume'],['Remove monitor','remove']])row.append(button(label,async()=>{try{Object.assign(state,await act('watch-manage',{id:w.id,action}));renderPublicStats();}catch(e){msg('publicStatsError',e.message);}}));box.append(row);}if(!box.children.length)box.append(node('p','No monitored posts yet.','quiet'));}
setInterval(async()=>{if(!document.getElementById('analytics').classList.contains('active'))return;try{const fresh=await read();state.public_stats=fresh.public_stats;state.watches=fresh.watches;state.youtube_stats_key_saved=fresh.youtube_stats_key_saved;renderPublicStats();}catch{}},30000);
by('statsPlatform').addEventListener('change',statsPlatform);
document.addEventListener('ugn:post-stats',e=>{by('statsPlatform').value=e.detail.platform;by('statsUrl').value=e.detail.url;by('statsLabel').value=e.detail.label;statsPlatform();by('publicStatsForm').scrollIntoView({block:'center'});});
by('publicStatsForm').addEventListener('submit',async e=>{e.preventDefault();msg('publicStatsError');const b=by('fetchPublicStats');b.disabled=true;try{await act('public-stats',{platform:by('statsPlatform').value,url:by('statsUrl').value.trim(),label:by('statsLabel').value,key:by('statsKey').value.trim(),remember:by('rememberStatsKey').checked});by('statsKey').value='';Object.assign(state,await read());renderPublicStats();}catch(err){msg('publicStatsError',err.message);}finally{b.disabled=false;}});
by('forgetStatsKey').addEventListener('click',async()=>{try{Object.assign(state,await act('forget-stats-key',{}));by('statsKey').value='';renderPublicStats();}catch(err){msg('publicStatsError',err.message);}});
by('exportPublicStats').addEventListener('click',()=>saveFile('ugn-public-post-snapshots.json',JSON.stringify(state.public_stats||[],null,2),'application/json'));
statsPlatform();
async function load(){try{Object.assign(state,await read());renderHistory();renderLinks();renderMetrics();renderPublicStats();if(!currentAudit&&state.audits.length)renderAudit(state.audits[0]);if(!designTouched){for(const id of graphicFields)if(state.design?.[id]!==undefined)by(id).value=state.design[id];draw();}loaded=true;}catch(err){msg('seoError',err.message);msg('metricError',err.message);}}
document.querySelectorAll('[data-tab="seo"],[data-tab="analytics"]').forEach(b=>b.addEventListener('click',()=>{if(!loaded)load();}));
// Browser canvas: original design layouts, no third-party fonts or asset requests.
const canvas=by('graphicCanvas'),ctx=canvas.getContext('2d');let photo=null,photoGeneration=0;
const palettes={cosmic:['#090e25','#1f1553','#a78bfa','#34d5f5'],emerald:['#071e1e','#164339','#34d399','#d3f77a'],ember:['#230d1b','#5f2129','#fb923c','#fde68a'],midnight:['#08121c','#14354f','#60a5fa','#c4e0ff']};
const sizes={wide:[1920,1080],square:[1080,1080],vertical:[1080,1920],thumbnail:[1280,720]};
let appliedKit=null,appliedLogo=null,kitLogo='',kitGeneration=0,communities={},weeklyCurrent=null;
function wrap(text,width){let rr=[],line='';for(const word of text.trim().split(/\s+/)){let next=line?line+' '+word:word;if(ctx.measureText(next).width>width&&line){rr.push(line);line=word;}else line=next;while(ctx.measureText(line).width>width&&line.length>1){let cut=line.length-1;while(cut>1&&ctx.measureText(line.slice(0,cut)).width>width)cut--;rr.push(line.slice(0,cut));line=line.slice(cut);}}if(line)rr.push(line);return rr;}
function fit(text,width,maxLines,size,minSize,weight){let lines=[];for(let f=size;f>=minSize;f-=2){ctx.font=weight+' '+f+'px Arial, sans-serif';lines=wrap(text,width);if(lines.length<=maxLines)return {lines,font:f};}lines=lines.slice(0,maxLines);if(lines.length){let last=lines.at(-1);while(last.length>1&&ctx.measureText(last+'…').width>width)last=last.slice(0,-1);lines[lines.length-1]=last+'…';}return {lines,font:minSize};}
function draw(){
 const [w,h]=sizes[by('graphicFormat').value];canvas.width=w;canvas.height=h;by('graphicSize').textContent=w+' × '+h;
 const [dark,base,accent,light]=appliedKit?.colors?.length===4?appliedKit.colors:palettes[by('graphicTheme').value];const unit=Math.min(w,h),pad=Math.round(unit*.075);
 const grd=ctx.createLinearGradient(0,0,w,h);grd.addColorStop(0,dark);grd.addColorStop(1,base);ctx.fillStyle=grd;ctx.fillRect(0,0,w,h);
 if(photo){const scale=Math.max(w/photo.width,h/photo.height);ctx.drawImage(photo,(w-photo.width*scale)/2,(h-photo.height*scale)/2,photo.width*scale,photo.height*scale);const shade=ctx.createLinearGradient(0,0,w,h);shade.addColorStop(0,'rgba(4,7,20,.94)');shade.addColorStop(1,'rgba(4,7,20,.30)');ctx.fillStyle=shade;ctx.fillRect(0,0,w,h);}
 else{const glow=ctx.createRadialGradient(w*.88,h*.21,0,w*.88,h*.21,unit*.8);glow.addColorStop(0,accent+'77');glow.addColorStop(1,accent+'00');ctx.fillStyle=glow;ctx.fillRect(0,0,w,h);ctx.save();ctx.translate(w*.85,h*.28);ctx.rotate(-.3);ctx.strokeStyle=accent+'53';ctx.lineWidth=3;for(let i=0;i<8;i++){ctx.beginPath();ctx.ellipse(0,0,unit*(.14+i*.075),unit*(.08+i*.05),0,0,Math.PI*2);ctx.stroke();}ctx.restore();}
 ctx.fillStyle=accent;ctx.fillRect(pad,pad,unit*.08,7);ctx.textBaseline='top';if(appliedLogo){const scale=Math.min(unit*.14/appliedLogo.width,unit*.14/appliedLogo.height);ctx.drawImage(appliedLogo,w-pad-appliedLogo.width*scale,pad,appliedLogo.width*scale,appliedLogo.height*scale);}
 const brand=by('graphicBrand').value.trim()||'YOUR COMMUNITY';let b=fit(brand.toUpperCase(),w-pad*2-(appliedLogo?unit*.18:0),1,Math.round(unit*.032),22,'bold');ctx.font='bold '+b.font+'px Arial';ctx.fillStyle=light;ctx.fillText(b.lines[0]||'',pad,pad+22);
 let title=by('graphicTitle').value.trim()||'Your next big announcement';let cap=by('graphicCaption').value.trim()||'Share what makes your community special.';
 const textWidth=w-pad*2;let headline=fit(title,textWidth,h>w?5:3,Math.round(unit*(by('graphicFormat').value==='thumbnail'?.125:.10)),38,'bold');
 let desc=fit(cap,textWidth,h>w?4:3,Math.round(unit*.033),20,'normal');
 let start=Math.max(pad+90, h*.42-(headline.lines.length*headline.font*1.08+desc.lines.length*desc.font*1.3)/2);
 ctx.fillStyle='#ffffff';ctx.font='bold '+headline.font+'px Arial';for(const line of headline.lines){ctx.fillText(line,pad,start);start+=headline.font*1.08;}
 start+=unit*.034;ctx.fillStyle='#e0e8f5';ctx.font=desc.font+'px Arial';for(const line of desc.lines){ctx.fillText(line,pad,start);start+=desc.font*1.25;}
 const cta=by('graphicCTA').value.trim();if(cta){let c=fit(cta,w-pad*2-unit*.08,1,Math.round(unit*.032),18,'bold');ctx.font='bold '+c.font+'px Arial';const cw=ctx.measureText(c.lines[0]).width+unit*.075,cy=h-pad-c.font-unit*.06;ctx.fillStyle=light;ctx.beginPath();ctx.roundRect(pad,cy,cw,c.font+unit*.055,unit*.014);ctx.fill();ctx.fillStyle=dark;ctx.fillText(c.lines[0],pad+unit*.037,cy+unit*.026);}
 ctx.strokeStyle=accent+'66';ctx.lineWidth=2;ctx.strokeRect(24,24,w-48,h-48);
}
let designTouched=false,designSaving=Promise.resolve();
const graphicFields=['graphicFormat','graphicTheme','graphicBrand','graphicTitle','graphicCaption','graphicCTA'];
function saveDesign(){const d=Object.fromEntries(graphicFields.map(id=>[id,by(id).value]));designSaving=designSaving.catch(()=>{}).then(()=>act('design',d)).catch(err=>msg('graphicError',err.message));}
let timer;for(const id of graphicFields){by(id).addEventListener('input',()=>{if(id==='graphicTheme')appliedKit=null;designTouched=true;draw();clearTimeout(timer);timer=setTimeout(saveDesign,300);});}
by('graphicPhoto').addEventListener('change',async e=>{const f=e.target.files?.[0];if(!f)return;const seq=++photoGeneration;msg('graphicError');try{if(f.size>10*1024*1024||!['image/png','image/jpeg','image/webp'].includes(f.type))throw Error('Choose a supported image under 10 MiB.');const image=await createImageBitmap(f);if(seq!==photoGeneration){image.close();return;}if(image.width*image.height>32_000_000){image.close();throw Error('Background image exceeds 32 megapixels.');}if(photo)photo.close();photo=image;draw();}catch(err){msg('graphicError',err.message);}});
document.addEventListener('ugn:image-background',async e=>{const seq=++photoGeneration;try{const r=await fetch(e.detail.url);if(!r.ok)throw Error('Image unavailable.');const image=await createImageBitmap(await r.blob());if(seq!==photoGeneration){image.close();return;}if(photo)photo.close();photo=image;draw();document.querySelector('[data-tab=graphics]').click();}catch(err){msg('graphicError',err.message);}});
by('removeGraphicPhoto').addEventListener('click',()=>{photoGeneration++;if(photo)photo.close();photo=null;by('graphicPhoto').value='';draw();});
by('exportGraphic').addEventListener('click',()=>{clearTimeout(timer);saveDesign();canvas.toBlob(b=>{if(!b){msg('graphicError','Could not export the PNG.');return;}const url=URL.createObjectURL(b),a=document.createElement('a');a.href=url;a.download='ugn-promo-'+by('graphicFormat').value+'.png';a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);},'image/png');});
let loadedKitBrand=null,kitRecords={};
async function loadGrowth(mode){
 const [social,market]=await Promise.all([fetch('/api/social/state').then(r=>r.json()),read()]);communities=social.brands||{};
 const sel=by(mode==='kit'?'kitBrand':'ideasBrand'),old=sel.value;
 sel.replaceChildren(...Object.entries(communities).map(([key,b])=>new Option(b.name,key)));if(communities[old])sel.value=old;
 if(mode==='kit'){kitRecords=market.brand_kits||{};if(loadedKitBrand!==sel.value)loadKit();}
 else{Object.assign(state,market);renderMetrics();renderWeekly();}
}
function renderWeekly(){
 let sel=by('weeklySaved'),old=sel.value,rr=state.weekly_reports||[];sel.replaceChildren(...rr.map(r=>new Option(r.start+' – '+r.end,r.start)));if(rr.some(r=>r.start===old))sel.value=old;
 weeklyCurrent=rr.find(r=>r.start===sel.value)||null;let box=by('weeklyResults');box.replaceChildren();by('weeklyExport').disabled=!weeklyCurrent;
 if(!weeklyCurrent){box.append(node('p','No completed-week report yet.','quiet'));return;}
 const p=weeklyCurrent.performance.overall,fmt=(item,key)=>item.totals===null?'Unavailable':item.totals[key].toLocaleString();
 box.append(node('strong',weeklyCurrent.start+' – '+weeklyCurrent.end),node('p','Measured days: '+p.current.days+'/7 vs '+p.previous.days+'/7 · '+weeklyCurrent.campaign_count+' campaigns','hint'));
 for(const k of numbers)box.append(node('p',k[0].toUpperCase()+k.slice(1)+': '+fmt(p.current,k)+' current · '+fmt(p.previous,k)+' prior'));
 for(const c of weeklyCurrent.campaigns){const row=node('div','','marketing-entry');row.append(node('strong',c.name),node('p','Impressions: '+fmt(c.performance.current,'impressions')));for(const a of c.advice)row.append(node('p',a,'hint'));box.append(row);}
 box.append(node('p',weeklyCurrent.note,'hint'));
}
by('weeklySaved').onchange=renderWeekly;
by('weeklyRefresh').onclick=async()=>{const b=by('weeklyRefresh');b.disabled=true;try{const r=await act('weekly-report',{});Object.assign(state,await read());by('weeklySaved').value=r.start;renderWeekly();}catch(e){by('weeklyResults').textContent=e.message;}finally{b.disabled=false;}};
by('weeklyExport').onclick=()=>{if(weeklyCurrent)saveFile('ugn-weekly-'+weeklyCurrent.start+'.json',JSON.stringify(weeklyCurrent,null,2),'application/json');};
async function ideas(auto=false){const box=by('ideasResults'),b=by('ideasRun'),model=auto?'':by('ideasModel').value.trim();if(!by('ideasBrand').value){box.textContent='Create a community profile first.';return;}if(b.disabled)return;b.disabled=true;box.textContent='Preparing content ideas…';try{
 const d=await act('content-ideas',{brand:by('ideasBrand').value,campaign:by('ideasCampaign').value,goal:by('ideasGoal').value,model,local_only_confirm:by('ideasLocal').checked});box.replaceChildren(node('p',d.mode+' · '+d.measurement.rows+' recorded measurements','hint'));
 for(const i of d.ideas){const row=node('div','','marketing-entry');row.append(node('strong',i.title),node('p',i.format,'hint'),node('p',i.hook),node('p',i.action));box.append(row);}for(const a of d.measurement.advice)box.append(node('p',a,'hint'));box.append(node('p',d.warning,'hint'));
 }catch(e){box.textContent=e.message;}finally{b.disabled=false;}}
by('ideasRun').onclick=()=>ideas();by('ideasBrand').onchange=()=>ideas(true);by('ideasCampaign').onchange=()=>ideas(true);
const colorIds=['kitDark','kitBase','kitAccent','kitLight'];
function setKitColors(colors){colorIds.forEach((id,i)=>by(id).value=colors[i]);}
function loadKit(){++kitGeneration;by('kitLogo').value='';const id=by('kitBrand').value,b=communities[id],k=kitRecords[id];loadedKitBrand=id;by('kitName').value=k?.name||b?.name?.slice(0,60)||'';by('kitTagline').value=k?.tagline||b?.starter?.slice(0,180)||'';by('kitCTA').value=k?.cta||'Join our community';by('kitTheme').value=k?.theme||'cosmic';setKitColors(k?.colors?.length===4?k.colors:palettes[by('kitTheme').value]);kitLogo=k?.logo||'';by('kitMessage').textContent=k?'Saved kit loaded'+(kitLogo?' · logo included.':'.'):'Create a kit for this community.';by('kitSave').disabled=!b;by('kitApply').disabled=!b;}
by('kitBrand').onchange=loadKit;by('kitTheme').onchange=()=>setKitColors(palettes[by('kitTheme').value]);
by('kitLogo').onchange=async e=>{const f=e.target.files?.[0],generation=++kitGeneration;if(!f)return;try{if(f.size>10*1024*1024||!['image/png','image/jpeg','image/webp'].includes(f.type))throw Error('Choose a supported image under 10 MiB.');const img=await createImageBitmap(f);if(generation!==kitGeneration){img.close();return;}if(img.width*img.height>32_000_000){img.close();throw Error('Logo exceeds 32 megapixels.');}const c=document.createElement('canvas'),scale=Math.min(1,256/Math.max(img.width,img.height));c.width=Math.max(1,Math.round(img.width*scale));c.height=Math.max(1,Math.round(img.height*scale));c.getContext('2d').drawImage(img,0,0,c.width,c.height);img.close();kitLogo=c.toDataURL('image/png');if(kitLogo.length>400000){kitLogo='';throw Error('Logo output is too large.');}by('kitMessage').textContent='Logo ready; save the kit.';}catch(err){by('kitMessage').textContent=err.message;}};
by('kitClearLogo').onclick=()=>{++kitGeneration;kitLogo='';by('kitLogo').value='';by('kitMessage').textContent='Logo removed from draft kit. Save to keep this change.';};
function kitData(){return {brand:by('kitBrand').value,name:by('kitName').value,tagline:by('kitTagline').value,cta:by('kitCTA').value,theme:by('kitTheme').value,colors:colorIds.map(id=>by(id).value),logo:kitLogo};}
by('kitSave').onclick=async()=>{const b=by('kitSave'),d=kitData();b.disabled=true;try{const k=await act('brand-kit',d);kitRecords[d.brand]=k;by('kitMessage').textContent='Brand kit saved locally.';}catch(e){by('kitMessage').textContent=e.message;}finally{b.disabled=false;}};
by('kitApply').onclick=async()=>{const d=kitData();try{let logo=null;if(d.logo){logo=new Image();logo.src=d.logo;await logo.decode();}if(appliedLogo?.close)appliedLogo.close();appliedLogo=logo;appliedKit=d;by('graphicBrand').value=d.name;by('graphicCaption').value=d.tagline;by('graphicCTA').value=d.cta;by('graphicTheme').value=d.theme;designTouched=true;draw();saveDesign();by('kitMessage').textContent='Brand kit applied to artwork.';}catch(e){by('kitMessage').textContent=e.message;}};
document.querySelector('[data-tab=graphics]').addEventListener('click',()=>loadGrowth('kit').catch(e=>by('kitMessage').textContent=e.message));
document.querySelector('[data-tab=analytics]').addEventListener('click',()=>loadGrowth('ideas').then(()=>ideas(true)).catch(e=>by('ideasResults').textContent=e.message));

draw();
load();
})();
