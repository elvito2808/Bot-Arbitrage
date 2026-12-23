import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import { Configuration } from "./configuration";
import { LivePanels } from "./live";
import { FinanceDashboard, Opportunities, Balances, Trades } from "./finance";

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
type Action = "start" | "stop" | "restart" | "enable_boot" | "disable_boot" | "select_dry_run";
type Worker = { id: string; name: string; network: string; chain_id: number; markets: string[]; baseline: string;
  state: string; mode: string | null; controls_available: boolean; observed_at: number | null; reason: string;
  pid: number | null; uptime_seconds: number | null; reboot_intent: boolean | null; actions: Action[];
  revision: string | null; invocation: string | null; configuration_revision:string|null; configured_markets:string[]|null };
type Overview = { workers: Worker[]; running_count: number | null; balances: unknown; trades: unknown;
  opportunities: unknown; observed_at: number | null; engine_connected: boolean; control_connected: boolean };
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
const actionLabels: Record<Action,string> = {
  start:"Start", stop:"Safe Stop", restart:"Restart", enable_boot:"Enable on boot",
  disable_boot:"Disable on boot", select_dry_run:"Select Dry-Run",
};
const reasonLabels: Record<string,string> = { available:"", unavailable:"State unavailable",
  not_installed:"Unit not installed", transitioning:"Service transitioning", normal_cli_required:"Normal start requires local CLI",
  mode_unknown:"Mode not verified", boot_state_unknown:"Boot intent unknown", broker_disconnected:"Control channel unavailable", busy:"Another control is in progress" };
function uptime(seconds: number | null) {
  if(seconds === null) return "—"; const days=Math.floor(seconds/86400), h=Math.floor(seconds%86400/3600), m=Math.floor(seconds%3600/60);
  return [days ? days+"d" : "",h+"h",m+"m"].filter(Boolean).join(" ");
}
function WorkersTable({ workers, controls, busy, onAction }: { workers: Worker[]; controls?: boolean; busy?: boolean;
  onAction?: (w: Worker, action: Action) => void }) {
  return <div className="overflow-x-auto"><table><thead><tr><th>Worker / network</th><th>Market</th><th>Configured mode / type</th><th>Status</th><th>PID / uptime</th><th>Reboot intent</th>{controls && <th>Actions</th>}</tr></thead>
    <tbody>{workers.map(w => <tr key={w.id}><td><strong>{w.name}</strong><small className="block muted">{w.network} · {w.chain_id}</small></td>
      <td>{w.markets.map(m => <div key={m}>{m}</div>)}{w.configuration_revision===null&&<small className="block muted">Catalog market</small>}</td>
      <td>{w.mode ?? (w.baseline === "managed" ? "Managed · unknown" : "Read-only · unknown")}</td>
      <td><span className={"state " + (w.state==="active"?"state-active":w.state==="failed"?"state-failed":"")}><span className="dot" aria-hidden="true"/>{w.state === "unknown" ? "Not observed" : w.state}</span>
        <small className="block muted">{w.observed_at===null?"No observation":time(w.observed_at)}</small>
        {reasonLabels[w.reason] && <small className="block muted">{reasonLabels[w.reason]}</small>}</td>
      <td>{w.pid ?? "—"}<small className="block muted">{uptime(w.uptime_seconds)}</small></td>
      <td>{w.reboot_intent===null?"Unknown":w.reboot_intent?"Run":"Do not run"}</td>
      {controls && <td><div className="worker-actions">{w.actions.length ? w.actions.map(action=>
        <button key={action} className={action==="stop"?"secondary danger":"secondary"} disabled={busy || !w.revision}
          aria-label={actionLabels[action]+" "+w.name} onClick={()=>onAction?.(w,action)}>{actionLabels[action]}</button>) :
        <span className="muted">Unavailable</span>}</div></td>}</tr>)}</tbody></table>
  </div>;
}
const pending: Record<Exclude<Panel, "dashboard" | "workers" | "configuration" | "security" | "prices" | "logs" | "connections" | "opportunities" | "balances" | "trades">, { phase: string; description: string; headers: string[] }> = {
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
  const [confirmation,setConfirmation] = useState<{worker:Worker;action:Action}|null>(null);
  const [operationBusy,setOperationBusy] = useState(false);
  const [notice,setNotice] = useState("");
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
  useEffect(()=>{if(active!=="dashboard")return;const timer=window.setInterval(()=>{void refresh()},15000);return()=>window.clearInterval(timer)},[active,refresh]);
  async function execute() {
    if(!confirmation || operationBusy || !confirmation.worker.revision)return;
    const {worker,action}=confirmation;
    setConfirmation(null);setOperationBusy(true);setNotice("");setError("");
    try {
      await request("/workers/"+encodeURIComponent(worker.id)+"/actions",{method:"POST",
        headers:{"Content-Type":"application/json","X-CSRF-Token":session.csrf_token},
        body:JSON.stringify({action,expected:worker.revision})});
      setNotice(actionLabels[action]+" · "+worker.name+": verified.");
    } catch(e) {
      if(e instanceof ApiError && e.status===401){expire();return;}
      setNotice(e instanceof ApiError && e.status===409 ?
        "Action denied or state changed. Check the refreshed status before choosing another action." :
        "Outcome not verified. Check the refreshed status; do not retry automatically.");
    } finally {await refresh();setOperationBusy(false);}
  }
  function navigate(event: React.MouseEvent, target: Panel) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
    event.preventDefault(); window.history.pushState({}, "", "/" + target); setActive(target);setNavOpen(false);setConfirmation(null);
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
      <div className="sidebar-bottom"><span className="dot" /> Dashboard data · F05</div>
    </aside>
    <div className="workspace">
      <header className="topbar"><button className="mobile-menu secondary" onClick={()=>setNavOpen(!navOpen)} aria-expanded={navOpen} aria-label="Toggle menu">☰</button>
        <span className="breadcrumb">Control Center <span className="muted">/</span> {title}</span>
        <div className="top-actions"><State text={overview?.control_connected?"Control connected":"Control unavailable"} /><button className="secondary" onClick={logout}>Sign out</button></div>
      </header>
      <main className="content"><div className="page-title"><div><h1>{title}</h1><p className="muted">Bot-Arbitrage</p></div>
        {(active==="dashboard" || active==="workers") && <button className="secondary" disabled={busy || operationBusy} onClick={refresh}>{busy ? "Loading…" : "Refresh"}</button>}</div>
        {error && <p className="error" role="alert">{error}</p>}
        {active === "dashboard" && <>
          <div className="metrics"><div className="metric"><span>Registered workers</span><strong>{overview?.workers.length ?? "—"}</strong><small>Configured catalog</small></div>
            <div className="metric"><span>Running workers</span><strong>{overview?.running_count ?? "—"}</strong><small>{overview?.running_count===null || overview?.running_count===undefined?"Incomplete observations":"Observed service state"}</small></div>
            <div className="metric"><span>Control link</span><strong>{overview?.control_connected?"Online":"—"}</strong><small>Restricted broker</small></div>
            <div className="metric"><span>Service observation</span><strong>{overview?.observed_at?new Date(overview.observed_at*1000).toLocaleTimeString():"—"}</strong><small>Catalog status</small></div>
          </div>
          <Section title="Worker status">{overview ? <WorkersTable workers={overview.workers} /> : <p className="muted">Worker catalog unavailable.</p>}</Section>
          <FinanceDashboard request={request} expire={expire}/>
        </>}
        {active === "workers" && <Section title="Registered workers">
          <div className="notice"><p>NetSwap uses cooperative Safe Stop and Dry-Run only for web Start/Restart. Other workers are read-only; active service status is not trading readiness.</p>
            {!overview?.control_connected && <p>Control channel unavailable. No action can be sent.</p>}</div>
          {notice && <p className="notice" role="status">{notice}</p>}
          {operationBusy && <p role="status" className="notice">Waiting for verified service outcome. Do not repeat the operation.</p>}
          {confirmation && <div className="confirm-box" role="alertdialog" aria-label="Confirm worker operation">
            <h2>{actionLabels[confirmation.action]} {confirmation.worker.name}?</h2>
            <p className="muted">{confirmation.action==="stop"?"This requests a safe stop and clears reboot intent. It does not force-kill the service.":confirmation.action==="select_dry_run"?"Requires stopped, reconciled NetSwap. This does not start the service.":"This changes only the selected worker. The observed state will be rechecked before execution."}</p>
            <div className="worker-actions"><button className="secondary" onClick={()=>setConfirmation(null)}>Cancel</button><button className="primary" onClick={execute}>Confirm {actionLabels[confirmation.action]}</button></div>
          </div>}
          {overview ? <WorkersTable workers={overview.workers} controls busy={busy || operationBusy || !!confirmation}
            onAction={(worker,action)=>setConfirmation({worker,action})}/> : <p className="muted">Worker catalog unavailable.</p>}</Section>}
        {active === "security" && <Security session={session} expire={expire} />}
        {active === "configuration" && <Configuration request={request} csrf={session.csrf_token} expire={expire} />}
        {(active==="prices" || active==="logs" || active==="connections") && <LivePanels key={active} panel={active} request={request} csrf={session.csrf_token} expire={expire} />}
        {active==="opportunities"&&<Opportunities request={request} expire={expire}/>}
        {active==="balances"&&<Balances request={request} expire={expire}/>}
        {active==="trades"&&<Trades request={request} expire={expire}/>}
        {active !== "dashboard" && active !== "workers" && active !== "configuration" && active !== "security" && active !== "prices" && active !== "logs" && active !== "connections" && active !== "opportunities" && active !== "balances" && active !== "trades" && <PendingPanel panel={active} />}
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
