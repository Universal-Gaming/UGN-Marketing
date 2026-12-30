import { createRoot } from 'react-dom/client'
import { useCallback, useEffect, useState } from 'react'
import { BarChart3, Bell, BookOpen, CalendarDays, Clapperboard, FileText, Handshake, Image, LayoutDashboard, Link2, LogOut, Megaphone, Menu, Moon, Palette, Settings, Sun, User, ShieldCheck } from 'lucide-react'
import './style.css'
import { A, Any, App, F, Modal, api, go, setCsrf, useAct, useLoad, when } from './lib'
import { Dashboard, Reports, Links, Knowledge } from './pages/overview'
import { Calendar, Posts, PostEditor, Campaigns } from './pages/content'
import { Library, Brand, Video } from './pages/media'
import { Designs, Designer } from './pages/designer'
import { Admin } from './pages/admin'

const NAV: Any[] = [['/', 'Dashboard', LayoutDashboard], ['/calendar', 'Calendar', CalendarDays], ['/posts', 'Posts', FileText], ['/campaigns', 'Campaigns', Megaphone], ['/designer', 'Ad designer', Palette], ['/video', 'Video studio', Clapperboard],
  ['/library', 'Library', Image], ['/brand', 'Partners and brand', Handshake], ['/links', 'Links and QR', Link2], ['/reports', 'Reports', BarChart3, 'analytics'], ['/knowledge', 'Knowledge', BookOpen], ['/admin', 'Admin', Settings, 'accounts']]

function SignIn({ setup, done }: { setup: boolean; done: () => void }) {
  const [f, set] = useState({ username: '', password: '', name: '', code: '', workspace_name: '' }); const [err, setErr] = useState(''); const [busy, setBusy] = useState(false)
  const up = (k: string) => (e: Any) => set({ ...f, [k]: e.target.value })
  const send = async (e: Any) => { e.preventDefault(); setBusy(true); setErr(''); try { await api(setup ? '/setup' : '/login', 'POST', f); done() } catch (x: Any) { setErr(x.message) } setBusy(false) }
  return <div className="login"><div className="login-layout"><section className="login-art"><img src="/ugn-studios.jpeg" alt="UGN Studios" /><div><p className="brand-eyebrow">UGN STUDIOS</p><h2>Make your community impossible to miss.</h2><p>Plan campaigns, design content and manage your socials in one private workspace.</p></div></section><form className="card form" onSubmit={send}><div className="login-heading"><p className="brand-eyebrow">UGN MARKETING</p><h1>{setup ? 'Set up UGN Marketing' : 'UGN Marketing'}</h1></div>
    {setup && <><F l="Setup code" hint="Shown in the studio’s window, and in the file data/setup-code.txt"><input value={f.code} onChange={up('code')} required autoFocus /></F><F l="Community or business name"><input value={f.workspace_name} onChange={up('workspace_name')} required maxLength={100} /></F><F l="Your name"><input value={f.name} onChange={up('name')} required autoComplete="name" /></F></>}
    <F l="Username"><input value={f.username} onChange={up('username')} required autoComplete="username" autoCapitalize="none" autoFocus={!setup} /></F>
    <F l="Password" hint={setup ? 'At least 10 characters' : ''}><input type="password" value={f.password} onChange={up('password')} required autoComplete={setup ? 'new-password' : 'current-password'} /></F>
    {err && <p className="badtext" role="alert">{err}</p>}<button className="btn p" disabled={busy}>{setup ? 'Create my account' : 'Sign in'}</button><p className="login-privacy"><ShieldCheck size={16} /> Your workspace stays on your device.</p></form></div></div>
}

function Me({ close }: Any) {
  const { me, reload } = App_(); const [run, busy] = useAct(); const [f, set] = useState({ name: me.name, tz: me.tz, old_password: '', password: '' })
  const zones: string[] = (Intl as Any).supportedValuesOf?.('timeZone') || [me.tz]
  return <Modal t="Your account" close={close}><form className="form" onSubmit={e => { e.preventDefault(); run(() => api('/me', 'PATCH', { ...f, password: f.password || null }), 'Saved.').then(r => { if (r) { reload(); close() } }) }}>
    <F l="Name"><input value={f.name} onChange={e => set({ ...f, name: e.target.value })} required /></F>
    <F l="Time zone" hint="Every date and time is shown in this zone"><select value={f.tz} onChange={e => set({ ...f, tz: e.target.value })}>{[...new Set([me.tz, ...zones])].map(z => <option key={z}>{z}</option>)}</select></F>
    <F l="New password" hint="Leave empty to keep your current one"><input type="password" autoComplete="new-password" value={f.password} onChange={e => set({ ...f, password: e.target.value })} /></F>
    {f.password && <F l="Current password"><input type="password" autoComplete="current-password" value={f.old_password} onChange={e => set({ ...f, old_password: e.target.value })} required /></F>}
    <div className="row"><button className="btn p" disabled={busy}>Save</button></div></form></Modal>
}
import { useApp as App_ } from './lib'

function Notices({ close }: Any) {
  const { me, reload } = App_(); const [d] = useLoad<Any[]>('/notices')
  useEffect(() => { if (d?.some(n => !n.read)) api('/notices/read', 'POST').then(reload) }, [d])
  return <Modal t="Notifications" close={close}>{!d?.length ? <p className="mute">Nothing yet.</p> : <div className="list">{d.map(n => <A key={n.id} to={n.link || '/'} onClick={close}><span className="m"><b style={{ fontWeight: n.read ? 400 : 600 }}>{n.text}</b><small>{when(n.at, me.tz)}</small></span></A>)}</div>}</Modal>
}

function Shell() {
  const [state, setState] = useState<Any>(null); const [me, setMe] = useState<Any>(null); const [meta, setMeta] = useState<Any>(null); const [path, setPath] = useState(location.pathname + location.search)
  const [wsId, setWs] = useState(Number(localStorage.getItem('ws')) || 0); const [toast, setToast] = useState<Any>(null); const [open, setOpen] = useState(''); const [theme, setTheme] = useState(localStorage.getItem('theme') || 'dark'); const [down, setDown] = useState('')
  const load = useCallback(async () => {
    try { const s = await api('/state'); setState(s); if (s.setup) return; const m = await api('/me'); setCsrf(m.csrf); setMeta(await api('/meta')); setMe(m); setDown('') } catch (e: Any) { setMe(null); if (!/sign in/i.test(e.message)) setDown(e.message) }
  }, [])
  useEffect(() => { load(); const p = () => setPath(location.pathname + location.search), o = () => setMe(null); addEventListener('popstate', p); addEventListener('signedout', o); return () => { removeEventListener('popstate', p); removeEventListener('signedout', o) } }, [])
  useEffect(() => { document.documentElement.dataset.theme = theme; localStorage.setItem('theme', theme) }, [theme])
  useEffect(() => { if (!toast) return; const t = setTimeout(() => setToast(null), toast.bad ? 9000 : 4000); return () => clearTimeout(t) }, [toast])
  useEffect(() => { if (!me) return; const t = setInterval(() => document.hidden || api('/me').then(m => { setCsrf(m.csrf); setMe(m) }, () => {}), 30000); return () => clearInterval(t) }, [!!me])
  if (down) return <div className="login"><div className="card form"><p>{down}</p><button className="btn p" onClick={load}>Try again</button></div></div>
  if (!state) return null
  if (!me || !meta) return state.setup || !me ? <SignIn setup={state.setup} done={load} /> : null
  const ws = me.workspaces.find((w: Any) => w.id === wsId) || me.workspaces[0]
  if (!ws) return <div className="login"><div className="card form"><p>Your account isn’t in any workspace yet. Ask an administrator to add you.</p><button className="btn" onClick={() => api('/logout', 'POST').then(load)}>Sign out</button></div></div>
  const can = (c: string) => ws.caps.includes(c)
  const say = (text: string, bad = false) => setToast({ text, bad })
  const [p] = path.split('?'), seg = p.split('/')[1] || ''
  const id = Number(p.split('/')[2])
  const page = seg === '' ? <Dashboard /> : seg === 'calendar' ? <Calendar /> : seg === 'posts' ? (id || p.endsWith('/new') ? <PostEditor key={p} id={id} /> : <Posts />) : seg === 'campaigns' ? <Campaigns /> : seg === 'designer' ? (id ? <Designer key={id} id={id} /> : <Designs />) : seg === 'video' ? <Video /> : seg === 'library' ? <Library /> : seg === 'brand' ? <Brand /> : seg === 'links' ? <Links /> : seg === 'reports' && can('analytics') ? <Reports /> : seg === 'knowledge' ? <Knowledge /> : seg === 'admin' && can('accounts') ? <Admin /> : <p>There’s nothing at this address. <A to="/">Go to the dashboard</A></p>
  return <App.Provider value={{ me, ws, meta, can, say, reload: load, path }}><div className="app">
    <aside className={'side' + (open === 'nav' ? ' open' : '')}><div className="brand"><img src="/ugn-studios.jpeg" alt="UGN Studios" /><span>UGN Marketing<small>UGN STUDIOS</small></span></div>
      <nav>{[['Workspace', NAV.slice(0,4)], ['Create', NAV.slice(4,8)], ['Growth', NAV.slice(8,10)], ['Manage', NAV.slice(10)]].map(([group, items]: Any) => <div className="nav-group" key={group}><div className="nav-label">{group}</div>{items.filter((n: Any) => !n[3] || can(n[3])).map(([to, l, I]: Any) => <A key={to} to={to} className={'/' + seg === to ? 'on' : ''} aria-current={'/' + seg === to ? 'page' : undefined} onClick={() => setOpen('')}><I />{l}</A>)}</div>)}</nav><div className="side-foot"><ShieldCheck size={17} /><span>Local workspace<small>Preview 26 · UGN Studios</small></span></div></aside>
    {open === 'nav' && <div className="back" style={{ zIndex: 55 }} onClick={() => setOpen('')} />}
    <div><div className="top"><button className="icon menu" aria-label="Menu" onClick={() => setOpen('nav')}><Menu /></button><span className="wsdot" style={{ background: ws.color }} />
      <select aria-label="Workspace" style={{ width: 'auto', maxWidth: '46vw', fontWeight: 600 }} value={ws.id} onChange={e => { setWs(+e.target.value); localStorage.setItem('ws', e.target.value); if (id) go('/' + seg) }}>{me.workspaces.map((w: Any) => <option key={w.id} value={w.id}>{w.name}</option>)}</select>
      <span className="mute small hide">{ws.role}</span><span className="grow" />
      <button className="icon" aria-label={theme === 'dark' ? 'Light mode' : 'Dark mode'} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? <Sun /> : <Moon />}</button>
      <button className="icon" aria-label={`Notifications, ${me.unread} unread`} onClick={() => setOpen('bell')}><Bell />{me.unread > 0 && <b>{me.unread}</b>}</button>
      <button className="icon" aria-label="Your account" onClick={() => setOpen('me')}><User /></button><button className="icon" aria-label="Sign out" onClick={() => api('/logout', 'POST').finally(() => { setMe(null); load() })}><LogOut /></button></div>
      <main key={ws.id}>{page}</main></div>
    {open === 'me' && <Me close={() => setOpen('')} />}{open === 'bell' && <Notices close={() => setOpen('')} />}
    {toast && <div className={'toast' + (toast.bad ? ' bad' : '')} role={toast.bad ? 'alert' : 'status'}>{toast.text}</div>}
  </div></App.Provider>
}
createRoot(document.getElementById('root')!).render(<Shell />)
