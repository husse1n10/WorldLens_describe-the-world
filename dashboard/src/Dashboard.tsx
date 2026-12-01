import { useCallback, useState } from 'react';
import {
  Activity, ChevronRight, CircleUserRound, Clock3, Eye,
  History, LayoutDashboard, LogOut, RefreshCw, ShieldCheck, Smartphone, Users, Video, X,
} from 'lucide-react';
import {
  api, ApiError, displayDate, displayTime, errorText, isAccessError, sessionPath,
  type Account, type Capabilities, type Capture, type Items, type Login,
  type Question, type Session, type SessionAccess,
} from './api';
import { LiveView } from './LiveView';
import { EmergencyAlerts } from './EmergencyAlerts';
import { buildMemory, Memory, type MemoryItem } from './Memory';
import { usePolling } from './usePolling';

export function Brand() {
  return <div className="brand"><span className="brand-mark"><Eye size={23}/></span><span>WorldLens</span></div>;
}

export function Dashboard({login, capabilities, onSignOut, onExpired}: {
  login: Login;
  capabilities: Capabilities;
  onSignOut: () => void;
  onExpired: () => void;
}) {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [issue, setIssue] = useState('');
  const [directory, setDirectory] = useState(false);

  usePolling(true, String(refresh), async signal => {
    try {
      const response = await api<Items<Session>>('/sessions', {token: login.token, signal});
      if (signal.aborted) return;
      setSessions(response.items);
      setSelectedId(previous => previous && response.items.some(s => s.id === previous)
        ? previous : response.items[0]?.id ?? null);
      setIssue('');
    } catch (error) {
      if (signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) onExpired();
      else {
        setSessions([]);
        setIssue(errorText(error));
      }
    } finally {
      if (!signal.aborted) setLoaded(true);
    }
  });

  const selected = sessions.find(session => session.id === selectedId);
  const liveCount = sessions.filter(session => session.streaming).length;
  const isAdmin = login.role === 'admin';

  return <div className="workspace">
    <a className="skip-link" href="#main">Skip to session monitor</a>
    <aside className="sidebar">
      <Brand/>
      <nav aria-label="Dashboard navigation">
        <button className={!directory ? 'nav-item active' : 'nav-item'} onClick={() => setDirectory(false)} aria-current={!directory ? 'page' : undefined}><LayoutDashboard size={19}/> Overview</button>
        {login.role === 'admin' && <button className={directory ? 'nav-item active' : 'nav-item'} onClick={() => setDirectory(true)} aria-current={directory ? 'page' : undefined}><Users size={19}/> Accounts</button>}
      </nav>
      <div className="sidebar-bottom">
        <div className="account">
          <span className="avatar"><CircleUserRound size={19}/></span>
          <span><strong>{login.username}</strong><small>{login.role === 'admin' ? 'Administrator' : 'Viewer'}</small></span>
          <button className="icon-button" aria-label="Sign out" onClick={onSignOut}><LogOut size={17}/></button>
        </div>
      </div>
    </aside>
    <main id="main" tabIndex={-1}>
      <header className="topbar"><div className="breadcrumb"><span>WorldLens</span><ChevronRight size={14}/><strong>{directory ? 'Accounts' : 'Overview'}</strong></div>
        <span className={issue ? 'badge' : 'badge connected'}><i/>{issue ? 'Connection unavailable' : 'Connected'}</span>
      </header>
      <div className="content">
        {isAdmin && capabilities.admin_assistance && <EmergencyAlerts token={login.token} onExpired={onExpired}
          onSelect={id => {setSelectedId(id); setDirectory(false); setRefresh(value => value + 1);}}/>}
        {directory ? <Accounts token={login.token} onExpired={onExpired}/> : <>
          <div className="page-heading">
            <div><h1>Session monitor</h1><p>View live phone sessions and their protected history.</p></div>
            <button className="button secondary" onClick={() => setRefresh(value => value + 1)}><RefreshCw size={16}/> Refresh</button>
          </div>
          <div className="metrics" aria-label="Session summary">
            <Metric icon={Activity} label="Live sessions" value={loaded && !issue ? liveCount : '—'}/>
            <Metric icon={History} label="Available sessions" value={loaded && !issue ? sessions.length : '—'}/>
            <Metric icon={Clock3} label="Capture retention" value={capabilities.retention_minutes ? `${capabilities.retention_minutes} min` : '—'}/>
          </div>
          {issue && <p className="alert" role="alert">{issue}</p>}
          <div className="monitor-layout">
            {selected ? <SessionWorkspace
              key={selected.id} session={selected} token={login.token} capabilities={capabilities} isAdmin={isAdmin} onExpired={onExpired}
              onDeleted={() => {setSessions(all => all.filter(s => s.id !== selected.id)); setRefresh(value => value + 1);}}/>
              : <section className="panel no-session"><Video size={25} strokeWidth={1.5}/><h2>Live camera</h2><p role="status">{loaded ? 'Select an available session to view its camera and history.' : 'Looking for sessions…'}</p></section>}
            <section className="panel sessions" aria-labelledby="sessions-title">
              <header className="panel-heading"><div className="panel-title"><Smartphone size={18}/><h2 id="sessions-title">Phone sessions</h2></div><span className="count">{sessions.length}</span></header>
              {sessions.length ? <ul>{sessions.map(session => (
                <li key={session.id}><button className="session-row" aria-pressed={session.id === selectedId} onClick={() => setSelectedId(session.id)}>
                  <span className="session-icon"><Smartphone size={17}/></span>
                  <span className="session-copy"><strong>{session.owner || 'Phone session'}</strong><small>{displayDate(session.created_at)} · {displayTime(session.created_at)}</small></span>
                  <span className={session.streaming ? 'badge badge-live' : 'badge'}><i/>{session.streaming ? 'Live' : 'Off'}</span>
                </button></li>
              ))}</ul> : <p className="padded muted">{loaded ? 'No sessions you can view right now.' : 'Loading sessions…'}</p>}
              <footer className="sessions-footer"><ShieldCheck size={16}/> Access follows WorldLens session permissions.</footer>
            </section>
          </div>
        </>}
      </div>
    </main>
  </div>;
}

function Metric({icon: Icon, label, value}: {icon: typeof Activity; label: string; value: number | string}) {
  return <div className="metric"><span className="metric-icon"><Icon size={20}/></span><div><span>{label}</span><strong>{value}</strong></div></div>;
}

function SessionWorkspace({session, token, capabilities, isAdmin, onExpired, onDeleted}: {
  session: Session; token: string; capabilities: Capabilities; isAdmin: boolean; onExpired: () => void; onDeleted: () => void;
}) {
  const [view, setView] = useState<SessionAccess | null>(null);
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [issue, setIssue] = useState('');
  const [confirm, setConfirm] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const hideSession = useCallback((error: unknown) => {
    if (error instanceof ApiError && error.status === 401) { onExpired(); return; }
    setView(null);
    setItems([]);
    setLoaded(false);
    setIssue(isAccessError(error) ? 'This session is no longer available.' : errorText(error));
  }, [onExpired]);

  const failedPhoto = useCallback((error: unknown) => {
    if (error instanceof ApiError && error.status === 404) return;
    hideSession(error);
  }, [hideSession]);

  usePolling(!deleting, session.id, async signal => {
    try {
      const auth = {token, signal};
      const path = sessionPath(session.id);
      const current = await api<SessionAccess>(path, auth);
      if (signal.aborted) return;
      if (current.consent !== 'allowed') throw new ApiError(403, 'Permission was withdrawn.');
      setView(current);
      const [frames, questions] = await Promise.all([
        api<Items<Capture>>(`/history?session_id=${encodeURIComponent(session.id)}&recent=true&limit=30`, auth),
        api<Items<Question>>(`${path}/questions`, auth),
      ]);
      if (signal.aborted) return;
      setItems(buildMemory(frames.items, questions.items));
      setLoaded(true);
      setIssue('');
    } catch (error) {
      if (!signal.aborted) hideSession(error);
    }
  });

  async function erase() {
    setDeleting(true);
    setConfirm(false);
    setView(null);
    setItems([]);
    try {
      const result = await api<{files_pending_cleanup?: number}>(sessionPath(session.id), {token, method: 'DELETE'});
      if (result.files_pending_cleanup) {
        setIssue('Access was revoked. Some files are still awaiting cleanup.');
      } else onDeleted();
    } catch (error) {
      hideSession(error);
    } finally { setDeleting(false); }
  }

  return <>
    <div className="camera-slot">
      {view ? <LiveView session={{...session, streaming: session.streaming && view.streaming}} token={token} capabilities={capabilities} isAdmin={isAdmin} onAccessLost={hideSession}/>
        : <section className="panel no-session"><Video size={25} strokeWidth={1.5}/><h2>Live camera</h2><p role="status">{issue || (deleting ? 'Deleting the session…' : 'Checking session access…')}</p></section>}
    </div>
    {view && <div className="memory-slot">
      <Memory items={items} ready={loaded} token={token} canAsk={view.can_manage} onAccessLost={failedPhoto}/>
      {view.can_manage && <div className="session-manage">
        {!confirm ? <button className="button quiet danger" onClick={() => setConfirm(true)}>Delete this session</button>
          : <div className="alert" role="group" aria-label="Confirm deletion">
            <p>This deletes the session’s photos and answers and stops its live stream.</p>
            <button className="button destructive" onClick={() => void erase()}>Delete session</button>{' '}
            <button className="button secondary" onClick={() => setConfirm(false)}><X size={15}/> Cancel</button>
          </div>}
      </div>}
    </div>}
  </>;
}

function Accounts({token, onExpired}: {token: string; onExpired: () => void}) {
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  const [issue, setIssue] = useState('');
  const [refresh, setRefresh] = useState(0);
  usePolling(true, String(refresh), async signal => {
    try {
      const response = await api<Items<Account>>('/auth/users', {token, signal});
      if (!signal.aborted) {setAccounts(response.items); setIssue('');}
    } catch (error) {
      if (signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) onExpired();
      else {setIssue(errorText(error)); setAccounts(null);}
    }
  }, 60_000);
  return <>
    <div className="page-heading">
      <div><h1>Accounts</h1><p>Registered WorldLens accounts and their roles.</p></div>
      <button className="button secondary" onClick={() => setRefresh(value => value + 1)}><RefreshCw size={16}/> Refresh</button>
    </div>
    <section className="panel">
      <header className="panel-heading"><div className="panel-title"><Users size={18}/><h2>Registered accounts</h2></div>{accounts && <span className="count">{accounts.length}</span>}</header>
      {issue ? <p className="alert" role="alert">{issue}</p>
        : accounts?.length ? <ul className="directory-list">{accounts.map(account => (
          <li key={account.username}><CircleUserRound size={19}/><strong>{account.username}</strong><span className="badge">{account.role}</span></li>
        ))}</ul> : <p className="padded muted" role="status">{accounts ? 'No registered accounts.' : 'Loading accounts…'}</p>}
    </section>
  </>;
}
