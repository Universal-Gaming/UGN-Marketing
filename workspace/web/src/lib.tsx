import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { DateTime } from 'luxon'
import { AlertTriangle, CheckCircle2, Eye, Info, X, XCircle } from 'lucide-react'

export type Any = any
let csrf = ''
export const setCsrf = (c: string) => { csrf = c }

export async function api(path: string, method = 'GET', body?: Any): Promise<Any> {
  const raw = body instanceof Blob
  const r = await fetch('/api' + path, {
    method, headers: { ...(method !== 'GET' ? { 'x-csrf': csrf } : {}), ...(body !== undefined && !raw ? { 'content-type': 'application/json' } : {}) },
    body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
  }).catch(() => { throw new Error('The studio isn’t answering. Is it still running?') })
  const d = r.headers.get('content-type')?.includes('json') ? await r.json() : null
  if (r.status === 401 && path !== '/login') { window.dispatchEvent(new Event('signedout')) }
  if (!r.ok) throw new Error(typeof d?.detail === 'string' ? d.detail : `Something went wrong (error ${r.status}).`)
  return d
}

/** Uploads with progress, which fetch can't report. */
export function upload(path: string, file: File, on: (p: number) => void): Promise<Any> {
  return new Promise((ok, no) => {
    const x = new XMLHttpRequest()
    x.open('POST', '/api' + path); x.setRequestHeader('x-csrf', csrf)
    x.upload.onprogress = e => e.lengthComputable && on(e.loaded / e.total)
    x.onload = () => { let d: Any = null; try { d = JSON.parse(x.responseText) } catch { /* not json */ } x.status < 300 ? ok(d) : no(new Error(d?.detail || 'The upload didn’t work.')) }
    x.onerror = () => no(new Error('The upload was cut off.'))
    x.send(file)
  })
}

// --- app-wide state
export const App = createContext<Any>(null)
export const useApp = () => useContext(App)
export function go(to: string) { history.pushState(null, '', to); window.dispatchEvent(new Event('popstate')); window.scrollTo(0, 0) }
export function A({ to, children, ...p }: Any) {
  return <a href={to} {...p} onClick={e => { if (e.ctrlKey || e.metaKey || e.shiftKey) return; e.preventDefault(); p.onClick?.(); go(to) }}>{children}</a>
}

export function useLoad<T = Any>(path: string | null, every = 0): [T | null, () => void, string] {
  const [d, set] = useState<T | null>(null); const [err, setErr] = useState(''); const n = useRef(0)
  const load = useCallback(() => {
    if (!path) return
    const me = ++n.current
    api(path).then(x => { if (me === n.current) { set(x); setErr('') } }, e => { if (me === n.current) setErr(e.message) })
  }, [path])
  useEffect(() => { set(null); setErr(''); load() }, [load])
  useEffect(() => { if (!every) return; const t = setInterval(() => document.hidden || load(), every); return () => clearInterval(t) }, [load, every])
  return [d, load, err]
}

/** Runs an action, shows its error, and stops double clicks. */
export function useAct() {
  const { say } = useApp(); const [busy, set] = useState(false); const on = useRef(false)
  const run = async (f: () => Promise<Any>, done?: string) => {
    if (on.current) return
    on.current = true; set(true)
    try { const r = await f(); if (done) say(done); return r ?? true } catch (e: Any) { say(e.message, true) } finally { on.current = false; set(false) }
  }
  return [run, busy] as const
}

// --- time: always shown in the person's own time zone
export const when = (iso: string | null, tz: string, f = "ccc d LLL, h:mm a") => iso ? DateTime.fromISO(iso).setZone(tz).toFormat(f) : 'No date'
export const toInput = (iso: string | null, tz: string) => iso ? DateTime.fromISO(iso).setZone(tz).toFormat("yyyy-LL-dd'T'HH:mm") : ''
export const fromInput = (v: string, tz: string) => v ? DateTime.fromISO(v, { zone: tz }).toISO() : null
export const size = (b: number) => b > 1e9 ? (b / 1e9).toFixed(1) + ' GB' : b > 1e6 ? (b / 1e6).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1e3)) + ' KB'
export const secs = (s: number) => `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, '0')}`

/** Browsers only offer the clipboard on secure addresses, so home Wi-Fi needs the older way. */
export async function copyText(t: string) {
  if (navigator.clipboard) return navigator.clipboard.writeText(t)
  const a = document.createElement('textarea'); a.value = t; a.style.position = 'fixed'; a.style.opacity = '0'; document.body.append(a); a.select()
  const ok = document.execCommand('copy'); a.remove(); if (!ok) throw new Error()
}

// --- pieces
export const STATUS: Record<string, [string, string]> = {
  idea: ['Idea', ''], draft: ['Draft', ''], production: ['In production', 'info'], review: ['Waiting for review', 'warn'], changes: ['Changes asked for', 'bad'], approved: ['Approved', 'good'],
  scheduled: ['Scheduled', 'acc'], publishing: ['Going out', 'info'], published: ['Published', 'good'], failed: ['Needs attention', 'bad'], cancelled: ['Cancelled', ''],
  queued: ['Queued', 'acc'], ready: ['Post it by hand', 'warn'], unknown: ['Check if it posted', 'bad'], missed: ['Missed', 'bad'], running: ['Working', 'info'], sending: ['Sending', 'info'], done: ['Done', 'good'], healthy: ['Working', 'good'],
  ok: ['Connected', 'good'], manual: ['By hand', ''], error: ['Problem', 'bad'], revoked: ['Disconnected', ''], active: ['Active', 'good'], pending: ['Pending', 'warn'], left: ['Left', ''], retired: ['Retired', ''], paused: ['Paused', 'warn'], archived: ['Archived', ''],
}
export const Pill = ({ s }: { s: string }) => <span className={'pill ' + (STATUS[s]?.[1] || '')}><i />{STATUS[s]?.[0] || s}</span>
export const F = ({ l, hint, children }: { l: string; hint?: ReactNode; children: ReactNode }) => <label className="f"><span>{l}</span>{children}{hint && <small>{hint}</small>}</label>
export const Check = ({ v, on, children, disabled }: Any) => <label className="check"><input type="checkbox" checked={!!v} disabled={disabled} onChange={e => on(e.target.checked)} /><span>{children}</span></label>
export const Note = ({ kind = '', children }: { kind?: string; children: ReactNode }) => <div className={'note ' + kind}>{kind === 'good' ? <CheckCircle2 /> : kind === 'info' ? <Info /> : <AlertTriangle />}<div>{children}</div></div>
export const Empty = ({ children }: { children: ReactNode }) => <div className="empty">{children}</div>
export const Wait = ({ err }: { err?: string }) => err ? <Note kind="bad">{err}</Note> : <Empty>Loading…</Empty>
export function Head({ t, sub, children }: Any) { useEffect(() => { document.title = t + ' · UGN Marketing' }, [t]); return <div className="head"><h1>{t}</h1><span className="grow" />{children}{sub && <p>{sub}</p>}</div> }

export function Modal({ t, close, wide, children }: Any) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const was = document.activeElement as HTMLElement
    ref.current?.querySelector<HTMLElement>('input,select,textarea,button:not(.icon)')?.focus()
    const k = (e: KeyboardEvent) => e.key === 'Escape' && close()
    addEventListener('keydown', k); return () => { removeEventListener('keydown', k); was?.focus?.() }
  }, [])
  return <div className="back" onMouseDown={e => e.target === e.currentTarget && close()}><div ref={ref} className={'modal' + (wide ? ' wide' : '')} role="dialog" aria-modal="true" aria-label={t}><header><h2>{t}</h2><button className="icon" onClick={close} aria-label="Close"><X /></button></header>{children}</div></div>
}

export function Checks({ list }: { list: Any[] }) {
  const rank: Any = { fail: 0, review: 1, warn: 2, pass: 3 }
  const ic: Any = { fail: <XCircle className="badtext" aria-label="Must fix" />, review: <Eye className="warntext" aria-label="A person needs to look" />, warn: <AlertTriangle className="warntext" aria-label="Worth a look" />, pass: <CheckCircle2 className="goodtext" aria-label="OK" /> }
  return <div className="checks">{[...list].sort((a, b) => rank[a.level] - rank[b.level]).map((c, i) => <div key={i}>{ic[c.level]}<span>{c.label}{c.detail && <small>{c.detail}</small>}{c.fix && c.level !== 'pass' && <small>{c.fix}</small>}</span></div>)}</div>
}

export function Pic({ m, alt }: { m: Any; alt?: string }) { return m.has_preview ? <img loading="lazy" src={`/api/media/${m.id}/preview`} alt={alt ?? (m.alt || m.name)} /> : <span className="ph">{m.kind === 'audio' ? 'Sound' : m.kind === 'subtitle' ? 'Subtitles' : m.kind}</span> }

/** Pick files from the library. */
export function Picker({ kind, multi, done, close }: { kind: string; multi?: boolean; done: (m: Any[]) => void; close: () => void }) {
  const { ws } = useApp(); const [q, setQ] = useState(''); const [d, reload] = useLoad(`/ws/${ws.id}/media?kind=${kind}&q=${encodeURIComponent(q)}`); const [sel, set] = useState<Any[]>([])
  return <Modal t="Choose from the library" close={close} wide><div className="form"><div className="row"><input style={{ flex: 1 }} placeholder="Search by name or tag" value={q} onChange={e => setQ(e.target.value)} /><Uploader after={reload} /></div>
    {!d ? <Wait /> : !d.items.length ? <Empty>Nothing here yet. Upload something to start.</Empty> : <div className="shelf">{d.items.map((m: Any) => { const on = sel.some(x => x.id === m.id); return <button key={m.id} className={'item' + (on ? ' on' : '')} aria-pressed={on} onClick={() => multi ? set(on ? sel.filter(x => x.id !== m.id) : [...sel, m]) : done([m])}><div className="pic"><Pic m={m} /></div><div className="c"><b>{m.name}</b><span className="mute">{m.width ? `${m.width}×${m.height}` : ''}{m.duration ? ` ${secs(m.duration)}` : ''}</span></div></button> })}</div>}
    {multi && <div className="row"><button className="btn p" disabled={!sel.length} onClick={() => done(sel)}>Add {sel.length || ''}</button></div>}</div></Modal>
}

export function Uploader({ after, folder = '', label = 'Upload' }: Any) {
  const { ws, say, can } = useApp(); const [p, set] = useState<number | null>(null); const inp = useRef<HTMLInputElement>(null)
  if (!can('create')) return null
  const send = async (files: FileList) => {
    for (const f of files) {
      try { set(0); const r = await upload(`/ws/${ws.id}/media?name=${encodeURIComponent(f.name)}&folder=${encodeURIComponent(folder)}`, f, set); say(r.duplicate ? `“${f.name}” is already in the library as “${r.name}”.` : `Added “${r.name}”.`) } catch (e: Any) { say(`${f.name}: ${e.message}`, true) }
    }
    set(null); after?.(); if (inp.current) inp.current.value = ''
  }
  return <><input ref={inp} type="file" multiple hidden onChange={e => e.target.files && send(e.target.files)} /><button className="btn p" disabled={p !== null} onClick={() => inp.current?.click()}>{p === null ? label : p >= 1 ? 'Checking the file…' : `Uploading ${Math.round(p * 100)}%`}</button></>
}

/** Clicks per day: stacked columns, one hue per destination, with a hover readout. */
export function ClickChart({ days }: { days: Any[] }) {
  const box = useRef<HTMLDivElement>(null); const [w, setW] = useState(600); const [h, setH] = useState<number | null>(null)
  useEffect(() => { const o = new ResizeObserver(e => setW(e[0].contentRect.width)); box.current && o.observe(box.current); return () => o.disconnect() }, [])
  const H = 180, L = 34, B = 24, top = Math.max(4, ...days.map(d => d.website + d.discord)); const step = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2500, 5000, 10000, 50000, 100000].find(s => top / s <= 4) || top; const max = Math.ceil(top / step) * step
  const bw = (w - L) / days.length, y = (v: number) => (H - B) * (1 - v / max) + 6, t = Math.min(24, Math.max(2, bw - 2))
  const lab = (d: string) => DateTime.fromISO(d).toFormat('d LLL'), every = Math.ceil(days.length / Math.max(2, Math.floor(w / 80)))
  const cap = (x: number, y0: number, y1: number, round: boolean) => { const r = round ? Math.min(4, t / 2, y1 - y0) : 0; return `M${x},${y1}V${y0 + r}Q${x},${y0} ${x + r},${y0}H${x + t - r}Q${x + t},${y0} ${x + t},${y0 + r}V${y1}Z` }
  return <div ref={box} style={{ position: 'relative' }}><div className="legend"><span><i style={{ background: 'var(--c1)' }} />Website</span><span><i style={{ background: 'var(--c2)' }} />Discord invite</span></div>
    <svg className="chart" width={w} height={H + 8} role="img" aria-label="Link clicks per day" onMouseLeave={() => setH(null)}>
      {Array.from({ length: Math.round(max / step) + 1 }, (_, i) => i * step).map(v => <g key={v}><line x1={L} x2={w} y1={y(v)} y2={y(v)} stroke="var(--line)" /><text x={L - 7} y={y(v) + 4} textAnchor="end">{v.toLocaleString()}</text></g>)}
      {days.map((d, i) => { const x = L + i * bw + (bw - t) / 2, a = d.website, b = d.discord; return <g key={d.day} onMouseEnter={() => setH(i)}><rect x={L + i * bw} y={0} width={bw} height={H} fill={h === i ? 'var(--up)' : 'transparent'} />{a > 0 && <path d={cap(x, y(a), y(0), !b)} fill="var(--c1)" />}{b > 0 && <path d={cap(x, y(a + b), y(a) - (a ? 2 : 0), true)} fill="var(--c2)" />}{i % every === 0 && <text x={L + i * bw + bw / 2} y={H + 2} textAnchor={i === 0 ? 'start' : 'middle'}>{lab(d.day)}</text>}</g> })}
    </svg>{h !== null && <div className="tip" style={{ left: Math.min(L + h * bw, w - 150), top: 26 }}><b>{lab(days[h].day)}</b><br />Website {days[h].website}<br />Discord {days[h].discord}</div>}</div>
}
