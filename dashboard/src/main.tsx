import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import { ArrowRight, ShieldCheck } from 'lucide-react';
import { api, errorText, type AccountLogin, type AuthMode, type Capabilities, type Login } from './api';
import { Brand, Dashboard } from './Dashboard';
import './styles.css';

function App() {
  const [login, setLogin] = useState<Login | null>(null);
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  const [mode, setMode] = useState<AuthMode['mode'] | null>(null);
  const [issue, setIssue] = useState('');
  const [pending, setPending] = useState(false);
  const [revision, setRevision] = useState(0);
  const signInRequest = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void api<AuthMode>('/auth/mode', {signal: controller.signal}).then(result => {
      if (!controller.signal.aborted) setMode(result.mode);
    }).catch(error => {
      if (!controller.signal.aborted) setIssue(errorText(error));
    });
    return () => controller.abort();
  }, [revision]);

  useEffect(() => () => signInRequest.current?.abort(), []);

  const expired = useCallback(() => {
    setLogin(null);
    setCapabilities(null);
    setIssue('Your sign-in expired. Sign in again.');
  }, []);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!mode || signInRequest.current) return;
    const form = event.currentTarget;
    const fields = new FormData(form);
    const controller = new AbortController();
    signInRequest.current = controller;
    let provisional: Login | null = null;
    setPending(true);
    setIssue('');
    try {
      if (mode === 'accounts') {
        const response = await api<AccountLogin>('/auth/login', {
          method: 'POST', signal: controller.signal,
          body: {username: String(fields.get('username') ?? '').trim(), password: fields.get('password')},
        });
        provisional = {username: response.username, role: response.role, token: response.access_token, accountMode: true};
      } else {
        provisional = {username: 'Local viewer', role: 'legacy', token: String(fields.get('token') ?? '').trim(), accountMode: false};
      }
      form.reset();
      const caps = await api<Capabilities>('/status', {token: provisional.token, signal: controller.signal});
      if (controller.signal.aborted) return;
      setCapabilities(caps);
      setLogin(provisional);
    } catch (error) {
      if (provisional?.accountMode) void api<void>('/auth/logout', {token: provisional.token, method: 'POST'}).catch(() => {});
      if (!controller.signal.aborted) setIssue(errorText(error));
    } finally {
      form.reset();
      signInRequest.current = null;
      if (!controller.signal.aborted) setPending(false);
    }
  }

  function signOut() {
    const current = login;
    setLogin(null);
    setCapabilities(null);
    setIssue('');
    if (current?.accountMode) {
      void api<void>('/auth/logout', {token: current.token, method: 'POST'}).catch(() => {
        setIssue('This tab is signed out. The server could not confirm sign-out.');
      });
    }
  }

  if (login && capabilities) return <Dashboard login={login} capabilities={capabilities} onSignOut={signOut} onExpired={expired}/>;

  return <main className="sign-in">
    <section className="sign-card">
      <Brand/>
      <h1>Session monitor</h1>
      <p>Sign in to view the sessions available to your WorldLens account.</p>
      {issue && <p className="alert" role="alert">{issue}</p>}
      {!mode ? issue ? <button className="button secondary" onClick={() => {setIssue('');setRevision(value => value + 1);}}>Retry connection</button>
        : <p role="status" className="muted">Connecting to WorldLens…</p> : (
        <form onSubmit={signIn}>
          {mode === 'accounts' ? <>
            <label>Username<input name="username" autoComplete="username" required maxLength={32}/></label>
            <label>Password<input name="password" type="password" autoComplete="current-password" required maxLength={128}/></label>
          </> : <label>WorldLens access token<input name="token" type="password" autoComplete="off" required minLength={32}/></label>}
          <button className="button primary" disabled={pending}>{pending ? 'Signing in…' : 'Sign in'}<ArrowRight size={18}/></button>
        </form>
      )}
      <p className="sign-note"><ShieldCheck size={17}/> The dashboard uses the server’s session permissions.</p>
    </section>
  </main>;
}

createRoot(document.getElementById('root')!).render(<App/>);
