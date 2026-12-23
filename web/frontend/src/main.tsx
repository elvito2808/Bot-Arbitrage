import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

const apiRoot = "/api/v1";
const panels = [
  ["dashboard", "Dashboard", "⌂", "Overview"],
  ["workers", "Workers", "◈", "Bot control"],
  ["configuration", "Configuration", "⚙", "Bot control"],
  ["prices", "Live Prices", "↕", "Markets"],
  ["opportunities", "Opportunities", "↗", "Markets"],
  ["logs", "Live Logs", "≡", "Operations"],
  ["balances", "Balances", "▤", "Markets"],
  ["trades", "Trade History", "◷", "Markets"],
  ["connections", "Connections", "↔", "Operations"],
  ["notifications", "Notifications", "◉", "Operations"],
  ["system", "System Monitor", "▥", "Operations"],
  ["updates", "Updates & Backup", "⇧", "Administration"],
  ["security", "Security", "◇", "Administration"],
] as const;
type Panel = typeof panels[number][0];
type Session = { username: string; created_at: number; absolute_expires_at: number; csrf_token: string };
type Worker = { id: string; name: string; network: string; chain_id: number; markets: string[]; baseline: string;
  state: string; mode: string | null; controls_available: boolean; observed_at: number | null; reason: string };
type Overview = { workers: Worker[]; running_count: number | null; balances: unknown; trades: unknown;
  opportunities: unknown; observed_at: number | null; engine_connected: boolean };
type Audit = { id: number; at: number; event: string; result: string };
class ApiError extends Error {
  status: number;
  constructor(status: number) { super("Request failed"); this.status = status; }
}
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(apiRoot + path, { ...init, credentials: "same-origin", cache: "no-store" });
  if (!response.ok) throw new ApiError(response.status);
  return response.json() as Promise<T>;
}
function currentPanel(): Panel {
  const path = location.pathname.slice(1) || "dashboard";
  return panels.find(p => p[0] === path)?.[0] ?? "dashboard";
}
function time(value: number) { return new Date(value * 1000).toLocaleString(); }
function SignIn({ onSignedIn }: { onSignedIn: (session: Session) => void }) {
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  async function submit(event: React.FormEvent) {
    event.preventDefault(); setLoading(true); setError("");
    try {
      const session = await request<Session>("/auth/login", { method: "POST",
        headers: {"Content-Type": "application/json"}, body: JSON.stringify({ username, password }) });
      setPassword(""); onSignedIn(session);
    } catch (e) {
      setError(e instanceof ApiError && e.status === 429 ? "Too many attempts. Try again in five minutes." :
        e instanceof ApiError && e.status === 401 ? "Invalid username or password." : "Unable to sign in. Check the connection.");
      setPassword("");
    } finally { setLoading(false); }
  }
  return <main className="login-shell"><div className="login-panel">
    <Brand />
    <h1>Sign in</h1><p className="muted">Access the Bot-Arbitrage control center.</p>
    <form className="flex flex-col gap-4 mt-7" onSubmit={submit}>
      <label>Username<input autoComplete="username" value={username} required maxLength={64}
        onChange={e => setUsername(e.target.value)} /></label>
      <label>Password<input type="password" autoComplete="current-password" value={password}
        required maxLength={256} onChange={e => setPassword(e.target.value)} /></label>
      {error && <p role="alert" className="error">{error}</p>}
      <button className="primary" type="submit" disabled={loading}>{loading ? "Signing in…" : "Sign in"}</button>
    </form>
  </div></main>;
}
function Brand() {
  return <div className="brand"><div className="mark" aria-hidden="true">B</div><div><strong>Bot-Arbitrage</strong><small>CONTROL CENTER</small></div></div>;
}
function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="surface"><h2>{title}</h2>{children}</section>;
}
function State({ text }: { text: string }) { return <span className="state"><span aria-hidden="true" className="dot" />{text}</span>; }
function WorkersTable({ workers, controls }: { workers: Worker[]; controls?: boolean }) {
  return <div className="overflow-x-auto"><table><thead><tr><th>Worker / network</th><th>Market</th><th>Baseline</th><th>Status</th>{controls && <th>Actions</th>}</tr></thead>
    <tbody>{workers.map(w => <tr key={w.id}><td><strong>{w.name}</strong><small className="block muted">{w.network} · {w.chain_id}</small></td>
      <td>{w.markets.map(m => <div key={m}>{m}</div>)}</td>
      <td>{w.baseline === "managed" ? "Managed service" : "Read-only diagnostic"}</td>
      <td><State text={w.state === "unknown" ? "Not observed" : w.state} /></td>
      {controls && <td><button className="secondary" disabled aria-label={"Start " + w.name}>Start</button></td>}</tr>)}</tbody></table>
  </div>;
}
const pending: Record<Exclude<Panel, "dashboard" | "workers" | "security">, { phase: string; description: string; headers: string[] }> = {
  configuration: {phase:"F03", description:"Configuration adapters are not connected. No settings have been loaded or changed.", headers:["Setting", "Effective value", "Source", "Applies"]},
  prices: {phase:"F04", description:"Quote streaming is not connected. No live prices have been received.", headers:["Worker", "Market", "Buy", "Sell", "Observed at"]},
  opportunities: {phase:"F05", description:"No opportunity feed is connected. Missing observations are not zero-profit opportunities.", headers:["Worker", "Direction", "Estimated result", "Decision"]},
  logs: {phase:"F04", description:"The log reader is not connected. No worker logs have been retrieved.", headers:["Time", "Worker", "Level", "Message"]},
  balances: {phase:"F05", description:"Balance adapters are not connected. Real and paper inventories are unavailable.", headers:["Worker", "Venue", "Asset", "Mode", "Available"]},
  trades: {phase:"F05", description:"The trade journal is not connected. No trade records have been read.", headers:["Time", "Worker", "Mode", "Direction", "Status", "Result"]},
  connections: {phase:"F04", description:"Connection diagnostics are not connected. No RPC, exchange or Telegram probe has run.", headers:["Connection", "Worker", "Status", "Latency"]},
  notifications: {phase:"F06", description:"The Telegram companion is not connected. Test messages are disabled.", headers:["Time", "Event", "Delivery"]},
  system: {phase:"F06", description:"Server telemetry is not connected. Resource usage has not been measured.", headers:["Metric", "Value", "Sample time"]},
  updates: {phase:"F07", description:"Deployment and backup management are not connected. No production changes are possible from this dashboard.", headers:["Operation", "Version", "Status", "Time"]},
};
function PendingPanel({ panel }: { panel: keyof typeof pending }) {
  const p = pending[panel];
  return <Section title={panels.find(x => x[0] === panel)?.[1] ?? ""}>
    <div className="notice"><State text={"Not connected · " + p.phase} /><p>{p.description}</p></div>
    <div className="overflow-x-auto"><table><thead><tr>{p.headers.map(h => <th key={h}>{h}</th>)}</tr></thead>
      <tbody><tr><td colSpan={p.headers.length} className="empty-table">Data unavailable</td></tr></tbody></table></div>
  </Section>;
}
function Security({ session, expire }: { session: Session; expire: () => void }) {
  const [events, setEvents] = useState<Audit[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { let active = true;
    request<{events: Audit[]}>("/audit").then(r => {if(active)setEvents(r.events);})
      .catch(e => { if (!active)return; if(e instanceof ApiError && e.status === 401)expire();else setError("Audit unavailable"); });
    return () => {active=false;};
  }, [expire]);
  return <div className="grid gap-4">
    <Section title="Current session"><dl className="details"><dt>Owner</dt><dd>{session.username}</dd><dt>Signed in</dt><dd>{time(session.created_at)}</dd>
      <dt>Absolute expiry</dt><dd>{time(session.absolute_expires_at)}</dd><dt>MFA</dt><dd>Not enabled · F08</dd></dl></Section>
    <Section title="Authentication audit">
      {error && <p role="alert" className="error">{error}</p>}
      <div className="overflow-x-auto"><table><thead><tr><th>Time</th><th>Event</th><th>Result</th></tr></thead><tbody>
        {events?.map(event => <tr key={event.id}><td>{time(event.at)}</td><td>{event.event}</td><td>{event.result}</td></tr>)}
        {(!events || events.length === 0) && <tr><td colSpan={3} className="empty-table">{events ? "No events" : "Audit unavailable"}</td></tr>}
      </tbody></table></div>
    </Section>
  </div>;
}
function Workspace({ session, expire }: { session: Session; expire: () => void }) {
  const [active, setActive] = useState<Panel>(currentPanel);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  useEffect(() => {
    const pop = () => setActive(currentPanel()); window.addEventListener("popstate", pop);
    return () => window.removeEventListener("popstate", pop);
  }, []);
  const refresh = React.useCallback(async () => { setBusy(true);setError("");
    try { setOverview(await request<Overview>("/overview")); }
    catch (e) { setOverview(null); if(e instanceof ApiError && e.status === 401) expire(); else setError("Dashboard data is unavailable."); }
    finally {setBusy(false);}
  }, [expire]);
  useEffect(() => {void refresh();}, [refresh]);
  function navigate(event: React.MouseEvent, target: Panel) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
    event.preventDefault(); window.history.pushState({}, "", "/" + target); setActive(target);setNavOpen(false);
  }
  async function logout() {
    try {
      await request("/auth/logout", {method:"POST", headers:{"X-CSRF-Token":session.csrf_token}});
      expire();
    } catch (e) {
      if(e instanceof ApiError && e.status === 401)expire();else setError("Sign out could not be confirmed. Retry.");
    }
  }
  const groups = ["Overview", "Bot control", "Markets", "Operations", "Administration"];
  const title = panels.find(p => p[0] === active)?.[1];
  return <div className="app-shell">
    <aside className={"sidebar" + (navOpen ? " open" : "")}>
      <Brand /><nav aria-label="Dashboard panels">{groups.map(group => <div className="nav-group" key={group}>
        <p>{group}</p>{panels.filter(p => p[3] === group).map(([id,label,icon]) =>
          <a className={id===active ? "nav-link selected" : "nav-link"} key={id} href={"/"+id}
            aria-current={id===active ? "page" : undefined} onClick={e => navigate(e,id)}>
            <span className="nav-icon" aria-hidden="true">{icon}</span>{label}</a>)}</div>)}</nav>
      <div className="sidebar-bottom"><span className="dot" /> Foundation · F01</div>
    </aside>
    <div className="workspace">
      <header className="topbar"><button className="mobile-menu secondary" onClick={()=>setNavOpen(!navOpen)} aria-expanded={navOpen} aria-label="Toggle menu">☰</button>
        <span className="breadcrumb">Control Center <span className="muted">/</span> {title}</span>
        <div className="top-actions"><State text="Engine not connected" /><button className="secondary" onClick={logout}>Sign out</button></div>
      </header>
      <main className="content"><div className="page-title"><div><h1>{title}</h1><p className="muted">Bot-Arbitrage</p></div>
        {(active==="dashboard" || active==="workers") && <button className="secondary" disabled={busy} onClick={refresh}>{busy ? "Loading…" : "Refresh"}</button>}</div>
        {error && <p className="error" role="alert">{error}</p>}
        {active === "dashboard" && <>
          <div className="metrics"><div className="metric"><span>Registered workers</span><strong>{overview?.workers.length ?? "—"}</strong><small>Configured catalog</small></div>
            <div className="metric"><span>Running workers</span><strong>—</strong><small>Runtime not connected</small></div>
            <div className="metric"><span>Opportunities</span><strong>—</strong><small>Feed unavailable</small></div>
            <div className="metric"><span>Trade result</span><strong>—</strong><small>Journal unavailable</small></div>
          </div>
          <Section title="Worker status">{overview ? <WorkersTable workers={overview.workers} /> : <p className="muted">Worker catalog unavailable.</p>}</Section>
        </>}
        {active === "workers" && <Section title="Registered workers"><div className="notice"><p>Lifecycle control is disabled until F02. No changes will be sent to running services.</p></div>
          {overview ? <WorkersTable workers={overview.workers} controls /> : <p className="muted">Worker catalog unavailable.</p>}</Section>}
        {active === "security" && <Security session={session} expire={expire} />}
        {active !== "dashboard" && active !== "workers" && active !== "security" && <PendingPanel panel={active} />}
      </main>
    </div>
  </div>;
}
function App() {
  const [session, setSession] = useState<Session | null | undefined>(undefined);
  const [startupError, setStartupError] = useState(false);
  const expire = React.useCallback(() => setSession(null), []);
  const check = React.useCallback(() => {
    setSession(undefined); setStartupError(false);
    request<Session>("/auth/session").then(setSession).catch(e => {
      if (e instanceof ApiError && e.status === 401) setSession(null);
      else setStartupError(true);
    });
  }, []);
  useEffect(check, [check]);
  if(startupError) return <main className="login-shell"><div className="login-panel"><Brand /><p role="alert">Cannot connect to dashboard.</p><button className="secondary" onClick={check}>Retry</button></div></main>;
  if(session === undefined) return <main className="login-shell"><p>Connecting to dashboard…</p></main>;
  return session ? <Workspace session={session} expire={expire} /> : <SignIn onSignedIn={setSession} />;
}
const root = document.getElementById("root");
if(root)createRoot(root).render(<App />);
