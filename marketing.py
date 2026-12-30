"""Local marketing reports, public HTML checks, and campaign tracking."""
from __future__ import annotations
import copy,csv,datetime as dt,http.client,io,ipaddress,json,socket,ssl,threading,time,uuid
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit,urljoin,urlunsplit,parse_qsl,urlencode

MAX_HTML=2*1024*1024
METRICS=('impressions','clicks','engagements','conversions')
COLUMNS=('date','platform','campaign',*METRICS)
PLATFORMS=('discord','youtube','tiktok','instagram','facebook','x','reddit','bluesky','telegram','mastodon','threads','linkedin','slack','pinterest','website','other')

def safe_url(value):
    if not isinstance(value,str) or len(value)>2048 or any(c.isspace() or ord(c)<32 for c in value):raise ValueError('Enter a valid public website URL.')
    p=urlsplit(value)
    if p.scheme not in ('http','https') or not p.hostname or p.username or p.password or p.port not in (None,80 if p.scheme=='http' else 443):
        raise ValueError('Use an HTTP or HTTPS website with no credentials or custom port.')
    return p

def public_ip(host,port):
    infos=socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)
    if not infos:raise ValueError('Website hostname did not resolve.')
    ips=[x[4][0] for x in infos]
    for ip in ips:
        addr=ipaddress.ip_address(ip.split('%')[0])
        if not addr.is_global or addr.is_multicast or addr.is_reserved or addr.is_loopback:raise ValueError('Only public internet addresses are supported.')
    # Pin the connection to a validated address; no second DNS lookup for the hostname.
    return ips[0]

def fetch_page(url):
    for _ in range(5):
        p=safe_url(url);port=443 if p.scheme=='https' else 80
        try:
            ip=public_ip(p.hostname,port)
            cls=http.client.HTTPSConnection if p.scheme=='https' else http.client.HTTPConnection
            conn=cls(p.hostname,port,timeout=8,**({'context':ssl.create_default_context()} if p.scheme=='https' else {}))
            conn._create_connection=lambda address,timeout=None,source_address=None:socket.create_connection((ip,port),timeout,source_address)
            try:
                conn.request('GET',urlunsplit(('','',p.path or '/',p.query,'')),headers={'User-Agent':'UGN-Marketing/2 (user-requested HTML audit)','Accept':'text/html,application/xhtml+xml','Accept-Encoding':'identity'})
                response=conn.getresponse()
                if response.status in (301,302,303,307,308):
                    location=response.getheader('Location')
                    if not location:raise ValueError('Redirect without a destination.')
                    url=urljoin(url,location);continue
                if response.status!=200:raise ValueError(f'Website returned HTTP {response.status}.')
                content_type=response.getheader('Content-Type','').lower()
                if not any(t in content_type for t in ('text/html','application/xhtml+xml')):raise ValueError('The URL did not return HTML.')
                body=response.read(MAX_HTML+1)
                if len(body)>MAX_HTML:raise ValueError('HTML exceeds the 2 MiB audit limit.')
                charset='utf-8'
                if 'charset=' in content_type:charset=content_type.split('charset=',1)[1].split(';')[0].strip(' "\"')
                try:html=body.decode(charset,errors='replace')
                except LookupError:html=body.decode('utf-8',errors='replace')
                return url,html,len(body)
            finally:conn.close()
        except (OSError,http.client.HTTPException) as e:raise ValueError('Could not retrieve this public page. Check the URL and internet connection.') from e
    raise ValueError('Too many redirects.')

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.title=[];self.in_title=False;self.meta={};self.canonical='';self.h1=0;self.images=0;self.no_alt=0;self.links=0;self.lang=''
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='title':self.in_title=True
        if tag=='html':self.lang=a.get('lang') or ''
        if tag=='meta':
            name=(a.get('name') or a.get('property') or '').lower()
            if name:self.meta[name]=(a.get('content') or '').strip()[:1000]
        if tag=='link' and 'canonical' in (a.get('rel') or '').lower().split():self.canonical=(a.get('href') or '')[:2048]
        if tag=='h1':self.h1+=1
        if tag=='img':
            self.images+=1
            if 'alt' not in a:self.no_alt+=1
        if tag=='a' and a.get('href'):self.links+=1
    def handle_endtag(self,tag):
        if tag=='title':self.in_title=False
    def handle_data(self,data):
        if self.in_title and sum(map(len,self.title))<1000:self.title.append(data[:1000])

def analyze_html(url,html,size=None):
    p=Page();p.feed(html);p.close()
    title=' '.join(''.join(p.title).split())[:1000];description=p.meta.get('description','')
    robots=p.meta.get('robots','');google=p.meta.get('googlebot','')
    noindex='noindex' in (robots+' '+google).lower()
    checks=[]
    def add(name,passed,detail,fix):
        checks.append({'name':name,'pass':bool(passed),'detail':detail,'fix':fix if not passed else ''})
    add('HTTPS',urlsplit(url).scheme=='https',urlsplit(url).scheme.upper(),'Serve your page over HTTPS.')
    add('Page title',bool(title),f'{len(title)} characters','Add a descriptive title unique to this page.')
    add('Meta description',bool(description),f'{len(description)} characters','Add a useful summary of what this page offers.')
    add('Main heading',p.h1==1,f'{p.h1} H1 element(s)','Use one descriptive main heading as a practical page-structure guideline.')
    add('Canonical hint',bool(p.canonical),p.canonical or 'Not found','Specify a canonical URL if appropriate; verify it points to the intended page.')
    add('Robots meta',not noindex,robots or google or 'No noindex meta found','Remove noindex only if this page is intended for public discovery.')
    add('Mobile viewport',bool(p.meta.get('viewport')),'Present' if p.meta.get('viewport') else 'Not found','Add an appropriate mobile viewport meta tag.')
    add('Social preview',bool(p.meta.get('og:title') and p.meta.get('og:image')),'OG title and image present' if p.meta.get('og:title') and p.meta.get('og:image') else 'Missing OG title or image','Add og:title and og:image for richer previews.')
    add('Image alt attributes',p.no_alt==0,f'{p.no_alt} missing out of {p.images} images','Add descriptive alt attributes; decorative images may use empty alt.')
    add('Language',bool(p.lang),p.lang or 'Not specified','Declare a document language on the html element.')
    return {'url':url,'title':title,'description':description,'size_bytes':size if size is not None else len(html.encode()),'links':p.links,'checks':checks,'score':round(100*sum(c['pass'] for c in checks)/len(checks)),'checked_at':dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}

def audit(url):
    final,html,size=fetch_page(url);result=analyze_html(final,html,size);result['requested_url']=url;return result

def tracking_url(url,source,medium,campaign,content=''):
    p=safe_url(url)
    fields={'utm_source':source,'utm_medium':medium,'utm_campaign':campaign,'utm_content':content}
    for key,value in fields.items():
        if not isinstance(value,str) or len(value)>120 or (key!='utm_content' and not value.strip()):raise ValueError('Fill source, medium and campaign (120 characters maximum).')
    pairs=[(k,v) for k,v in parse_qsl(p.query,keep_blank_values=True) if k not in fields]
    pairs.extend((k,v.strip()) for k,v in fields.items() if v.strip())
    return urlunsplit((p.scheme,p.netloc,p.path,urlencode(pairs),p.fragment))

def metric_row(row):
    if not isinstance(row,dict):raise ValueError('Expected an analytics row.')
    try:day=dt.date.fromisoformat(row.get('date','')).isoformat()
    except (TypeError,ValueError):raise ValueError('Date must be YYYY-MM-DD.')
    platform=str(row.get('platform','')).strip().lower()
    if platform not in PLATFORMS:raise ValueError('Choose a supported analytics platform.')
    campaign=row.get('campaign','')
    if not isinstance(campaign,str) or not 1<=len(campaign.strip())<=100:raise ValueError('Campaign name must be 1–100 characters.')
    result={'date':day,'platform':platform,'campaign':campaign.strip()}
    for key in METRICS:
        value=row.get(key)
        if isinstance(value,str) and value.strip().isdigit():value=int(value.strip())
        if type(value)!=int or not 0<=value<=10**12:raise ValueError(f'{key} must be a non-negative whole number (up to one trillion).')
        result[key]=value
    return result

def csv_rows(text):
    if not isinstance(text,str) or len(text)>2_000_000:raise ValueError('CSV exceeds the 2 MB limit.')
    reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    if not reader.fieldnames or set(reader.fieldnames)!=set(COLUMNS) or len(reader.fieldnames)!=len(COLUMNS):raise ValueError('CSV columns must be: '+','.join(COLUMNS))
    rows=[]
    for row in reader:
        if None in row:raise ValueError('CSV row has too many columns.')
        rows.append(metric_row(row))
        if len(rows)>5000:raise ValueError('Import no more than 5,000 rows at once.')
    if not rows:raise ValueError('CSV has no data rows.')
    return rows

def metric_key(row):return (row['date'],row['platform'],row['campaign'])
def summary(rows):
    totals={k:sum(r[k] for r in rows) for k in METRICS}
    totals['ctr']=round(100*totals['clicks']/totals['impressions'],2) if totals['impressions'] else None
    totals['engagement_rate']=round(100*totals['engagements']/totals['impressions'],2) if totals['impressions'] else None
    return totals

def recommendations(rows,campaign):
    """Descriptive comparisons only, no inferred reach or causal claims."""
    if not isinstance(campaign,str) or not campaign.strip() or len(campaign)>100:raise ValueError('Choose a measured campaign.')
    subset=[r for r in rows if r['campaign']==campaign]
    if not subset:return {'campaign':campaign,'rows':0,'platforms':[],'advice':['Record or import measurements for this campaign before comparing performance.']}
    platforms=[]
    for key in sorted({r['platform'] for r in subset}):
        rr=[r for r in subset if r['platform']==key];tot=summary(rr)
        platforms.append({'platform':key,'days':len({r['date'] for r in rr}),**tot})
    eligible=[r for r in platforms if r['impressions']>=100 and r['clicks']<=r['impressions']]
    advice=[]
    if len(eligible)>=2:
        best=max(eligible,key=lambda r:r['ctr']);worst=min(eligible,key=lambda r:r['ctr'])
        if best['ctr']>worst['ctr']:
            advice.append(f"{best['platform']} has the highest observed CTR ({best['ctr']:.2f}%) among platforms with at least 100 recorded impressions; {worst['platform']} is at {worst['ctr']:.2f}%. Test a new hook or CTA on the lower observed platform; do not assume the platform caused the difference.")
        else:advice.append('Eligible platforms have equal recorded CTR. Test one creative variable at a time and gather more observations.')
    else:advice.append('At least two platforms with 100 recorded impressions and consistent click counts are needed for this descriptive CTR comparison.')
    if any(r['clicks']>r['impressions'] for r in platforms):advice.append('Some click totals exceed impressions. Verify metric definitions and imports before comparing CTR.')
    if all(r['conversions']==0 for r in platforms):advice.append('No conversions are recorded. Set a measurable goal and record conversions before judging results.')
    else:advice.append('Review recorded conversions alongside traffic and tracking completeness; different attribution rules can affect counts.')
    advice.append('Use comparable reporting periods and audiences, retain UTM links, and compare future measurements against this baseline. These are suggestions, not forecasts.')
    return {'campaign':campaign,'rows':len(subset),'first':min(r['date'] for r in subset),'last':max(r['date'] for r in subset),'platforms':platforms,'advice':advice}

class Marketing:
    def __init__(self,data):
        self.path=Path(data)/'marketing.json';self.lock=threading.RLock();self.auditing=threading.Lock()
        self.state=json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {'audits':[],'metrics':[],'links':[]}
        self.state.setdefault('monthly_reports',[]);self.state.setdefault('competitor_reports',[]);self.state.setdefault('campaign_templates',[]);self.state.setdefault('brand_kits',{});self.state.setdefault('weekly_reports',[]);self.state.setdefault('design',{});self.state.setdefault('public_stats',[]);self.state.setdefault('watches',[])
        self.watch_stop=threading.Event();self.watch_lock=threading.Lock()
        self.stats_key_path=Path(data)/'private'/'youtube-stats.json'
    def save(self):
        tmp=self.path.with_suffix('.tmp');tmp.write_text(json.dumps(self.state,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(self.path)
    def snapshot(self):
        with self.lock:
            state=copy.deepcopy(self.state);state['youtube_stats_key_saved']=bool(self.stats_key());return state
    def run_audit(self,url):
        if not self.auditing.acquire(blocking=False):raise ValueError('Another page audit is running.')
        try:result=audit(url)
        finally:self.auditing.release()
        with self.lock:
            self.state['audits']=[result,*self.state['audits']][:50];self.save()
        return result
    def record(self,rows):
        validated=[metric_row(r) for r in rows]
        with self.lock:
            current={metric_key(r):r for r in self.state['metrics']}
            current.update((metric_key(r),r) for r in validated)
            if len(current)>10000:raise ValueError('Local analytics is limited to 10,000 rows.')
            self.state['metrics']=sorted(current.values(),key=metric_key,reverse=True);self.save()
    def remove(self,row):
        key=metric_key(metric_row(row))
        with self.lock:
            self.state['metrics']=[r for r in self.state['metrics'] if metric_key(r)!=key];self.save()
    def design(self,data):
        fields={'graphicBrand':60,'graphicTitle':100,'graphicCaption':180,'graphicCTA':45}
        if not isinstance(data,dict):raise ValueError('Invalid design settings.')
        values={}
        for key,limit in fields.items():
            v=data.get(key,'')
            if not isinstance(v,str) or len(v)>limit:raise ValueError('Invalid artwork text.')
            values[key]=v
        for key,choices in (('graphicFormat',('wide','square','vertical','thumbnail')),('graphicTheme',('cosmic','emerald','ember','midnight'))):
            if data.get(key) not in choices:raise ValueError('Invalid artwork option.')
            values[key]=data[key]
        with self.lock:self.state['design']=values;self.save()
    def compare(self,primary,competitors):
        from growth_lab import compare_pages
        if not self.auditing.acquire(blocking=False):raise ValueError('Another website check is running.')
        try:report=compare_pages(primary,competitors)
        finally:self.auditing.release()
        with self.lock:self.state['competitor_reports']=[report,*self.state['competitor_reports']][:10];self.save()
        return report
    def save_campaign_template(self,values):
        with self.lock:
            rr=self.state['campaign_templates']
            existing=next((t for t in rr if t['brand']==values['brand'] and t['name'].casefold()==values['name'].casefold()),None)
            if existing:raise ValueError('A template with that name exists. Choose another name or remove the original.')
            if len(rr)>=100:raise ValueError('Limit of 100 saved campaign templates.')
            entry=dict(values,id=uuid.uuid4().hex);rr.append(entry);self.save()
            return copy.deepcopy(entry)
    def remove_campaign_template(self,id):
        with self.lock:
            if not any(t['id']==id for t in self.state['campaign_templates']):raise ValueError('Unknown template.')
            self.state['campaign_templates']=[t for t in self.state['campaign_templates'] if t['id']!=id];self.save()
    def monthly_report(self,today=None,refresh=False):
        from growth_lab import monthly_report,month_dates
        today=today or dt.date.today();start,end,_,_=month_dates(today)
        with self.lock:
            existing=next((r for r in self.state['monthly_reports'] if r['start']==start),None)
            if existing and not refresh:return copy.deepcopy(existing)
            if not refresh and not any(start<=r['date']<=end for r in self.state['metrics']):return None
            report=monthly_report(self.state['metrics'],today)
            self.state['monthly_reports']=[report,*[r for r in self.state['monthly_reports'] if r['start']!=start]][:24];self.save()
            return copy.deepcopy(report)
    def save_kit(self,brand,data):
        from growth import kit_values
        values=kit_values(data)
        with self.lock:self.state['brand_kits'][brand]=values;self.save()
        return values
    def weekly_report(self,today=None,refresh=False):
        from growth import weekly_report,week_dates
        today=today or dt.date.today()
        start,end=week_dates(today)
        with self.lock:
            existing=next((r for r in self.state['weekly_reports'] if r['start']==start),None)
            if existing and not refresh:return copy.deepcopy(existing)
            if not refresh and not any(start<=r['date']<=end for r in self.state['metrics']):return None
            report=weekly_report(self.state['metrics'],today)
            self.state['weekly_reports']=[report,*[r for r in self.state['weekly_reports'] if r['start']!=start]][:26];self.save()
            return copy.deepcopy(report)
    def public_stats(self,data):
        from publishers import youtube_stats,bluesky_stats,private_write,PublishRejected,PublishUncertain
        platform=data.get('platform');label=data.get('label','')
        if not isinstance(label,str) or len(label)>100:raise ValueError('Campaign label must be at most 100 characters.')
        try:
            if platform=='youtube':
                key=data.get('key','')
                if not key:key=self.stats_key()
                result=youtube_stats(data.get('url'),key)
                if data.get('remember') is True:private_write(self.stats_key_path,{'key':key})
            elif platform=='bluesky':result=bluesky_stats(data.get('url'))
            else:raise ValueError('Choose YouTube or Bluesky.')
        except (PublishRejected,PublishUncertain) as e:raise ValueError(str(e)) from None
        result['label']=label.strip();result['checked_at']=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
        with self.lock:
            self.state['public_stats']=[result,*self.state['public_stats']][:500];self.save()
        return result
    def stats_key(self):
        from credentials import private_read
        try:return private_read(self.stats_key_path).get('key','')
        except (OSError,ValueError,KeyError,TypeError):return ''
    def add_watch(self,data):
        hours=data.get('hours')
        if type(hours)!=int or hours not in (1,6,12,24):raise ValueError('Select a valid monitoring interval.')
        platform=data.get('platform')
        if platform=='youtube' and not self.stats_key():raise ValueError('Fetch YouTube statistics with Remember key first.')
        # Monitor only a post already fetched by the user; canonical URL comes from that snapshot.
        with self.lock:
            found=next((s for s in self.state['public_stats'] if s['platform']==platform and s['id']==data.get('id')),None)
            if not found:raise ValueError('Fetch this public post first.')
            watches=self.state['watches']
            if any(w['platform']==platform and w['post_id']==found['id'] for w in watches):raise ValueError('This post is already monitored.')
            if len(watches)>=25:raise ValueError('Maximum 25 monitored posts.')
            watches.append(dict(id=uuid.uuid4().hex,post_id=found['id'],platform=platform,url=found['url'],label=found['label'],hours=hours,enabled=True,next_at=time.time()+hours*3600,last_attempt=None,last_error=''))
            self.save()
    def manage_watch(self,data):
        action=data.get('action')
        if action not in ('pause','resume','remove'):raise ValueError('Unknown monitoring action.')
        with self.lock:
            w=next((w for w in self.state['watches'] if w['id']==data.get('id')),None)
            if w is None:raise ValueError('Unknown monitored post.')
            if action=='remove':self.state['watches'].remove(w)
            else:
                w['enabled']=action=='resume'
                if w['enabled']:w['next_at']=time.time()+w['hours']*3600
            self.save()
    def monitor_tick(self,now=None):
        now=time.time() if now is None else now
        if not self.watch_lock.acquire(blocking=False):return
        try:
            with self.lock:due=[w['id'] for w in self.state['watches'] if w['enabled'] and w['next_at']<=now]
            for key in due:
                if self.watch_stop.is_set():break
                with self.lock:
                    w=next((w for w in self.state['watches'] if w['id']==key and w['enabled'] and w['next_at']<=now),None)
                    if not w:continue
                    # Persist before network call, preventing a tight retry loop after interruption.
                    w.update(next_at=now+w['hours']*3600,last_attempt=now,last_error='');self.save();payload={k:w[k] for k in ('platform','url','label')}
                try:self.public_stats(payload);error=''
                except (ValueError,OSError,TypeError,KeyError,AttributeError):error='Statistics unavailable. Check the post, network or saved API key; retry at the next interval.'
                with self.lock:
                    w=next((w for w in self.state['watches'] if w['id']==key),None)
                    if w:w['last_error']=error;self.save()
        finally:self.watch_lock.release()
    def monitor_loop(self):
        while not self.watch_stop.is_set():
            try:self.weekly_report();self.monthly_report()
            except (ValueError,OSError):pass
            self.monitor_tick()
            self.watch_stop.wait(30)
    def forget_stats_key(self):
        with self.lock:self.stats_key_path.unlink(missing_ok=True)
    def link(self,data):
        url=tracking_url(data.get('url'),data.get('source'),data.get('medium'),data.get('campaign'),data.get('content',''))
        with self.lock:
            self.state['links']=[url,*[x for x in self.state['links'] if x!=url]][:100];self.save()
        return url

def campaign_performance(rows,campaign,start,end):
    """Compare equal calendar windows using recorded daily metrics only."""
    if not isinstance(campaign,str) or len(campaign)>100:raise ValueError('Choose a campaign or all campaigns.')
    try:
        first,last=dt.date.fromisoformat(start),dt.date.fromisoformat(end)
    except (ValueError,TypeError):raise ValueError('Choose valid reporting dates.') from None
    days=(last-first).days+1
    if not 1<=days<=366:raise ValueError('Choose a reporting period of 1–366 days.')
    try:previous_last=first-dt.timedelta(days=1);previous_first=first-dt.timedelta(days=days)
    except OverflowError:raise ValueError('Date is outside the supported range.') from None
    selected=[r for r in rows if not campaign or r['campaign']==campaign]
    def window(a,b):
        ar,br=a.isoformat(),b.isoformat()
        return [r for r in selected if ar<=r['date']<=br]
    def measure(rr):
        if not rr:return {'rows':0,'days':0,'totals':None}
        t=summary(rr)
        if t['clicks']>t['impressions']:t['ctr']=None
        t['conversion_per_click']=round(100*t['conversions']/t['clicks'],2) if t['clicks'] and t['conversions']<=t['clicks'] else None
        return {'rows':len(rr),'days':len({r['date'] for r in rr}),'totals':t}
    current=window(first,last);previous=window(previous_first,previous_last)
    def row(key,rr,pr):
        a,b=measure(rr),measure(pr)
        # Differences compare recorded totals, not estimates of unmeasured days.
        change={k:a['totals'][k]-b['totals'][k] for k in METRICS} if a['totals'] and b['totals'] else None
        return {'platform':key,'current':a,'previous':b,'change':change}
    platforms=[row(k,[r for r in current if r['platform']==k],[r for r in previous if r['platform']==k]) for k in sorted({r['platform'] for r in current+previous})]
    daily=[{'date':(first+dt.timedelta(days=i)).isoformat(),'measurement':measure([r for r in current if r['date']==(first+dt.timedelta(days=i)).isoformat()])} for i in range(days)]
    return {'campaign':campaign,'start':first.isoformat(),'end':last.isoformat(),'previous_start':previous_first.isoformat(),'previous_end':previous_last.isoformat(),'period_days':days,'overall':row('all',current,previous),'platforms':platforms,'daily':daily}

def advanced_dashboard(rows,campaign,start,end,platform=''):
    from social import PLATFORMS
    if not isinstance(platform,str) or (platform and platform not in PLATFORMS):raise ValueError('Choose a valid platform.')
    selected=[r for r in rows if not platform or r['platform']==platform]
    result=campaign_performance(selected,campaign,start,end)
    rr=[r for r in selected if result['start']<=r['date']<=result['end'] and (not campaign or r['campaign']==campaign)]
    groups={}
    for r in rr:groups.setdefault(r['campaign'],[]).append(r)
    result['campaigns']=sorted([{'campaign':k,'rows':len(v),'days':len({r['date'] for r in v}),'totals':summary(v)} for k,v in groups.items()],key=lambda x:x['totals']['impressions'],reverse=True)[:30]
    result['coverage_percent']=round(100*result['overall']['current']['days']/result['period_days'],1)
    result['platform']=platform
    return result
