import {PANEL_REFRESH} from "./panel_schedule";
import {useEffect,useRef,useState} from "react";
type Operation="check"|"test"|"backup"|"recover"|"activate"|"rollback";
type Job={id:string;action:Operation;target:string|null;at:number;state:string;updated_at:number};
type Release={sha:string;at:number;fingerprint:string;tests:Record<string,string>};
type Backup={id:string;at:number;files:number;bytes:number;verified:boolean;recovered_at:number|null};
type Catalog={active:string|null;previous:string|null;upstream:string|null;checked_at:number|null;releases:Release[];backups:Backup[];jobs:Job[]};
type Status={catalog:Catalog;revision:string};
type Props={request:<T>(path:string,init?:RequestInit)=>Promise<T>;csrf:string;expire:()=>void};
const repo="https://github.com/elvito2808/Bot-Arbitrage";
const branch="main";
const names:Record<Operation,string>={check:"Check repository",test:"Test prepared release",backup:"Create private backup",recover:"Recover into isolated directory",activate:"Activate tested version",rollback:"Rollback code"};
const dt=(n:number|null|undefined)=>n==null?"—":new Date(n*1000).toLocaleString();
const short=(sha:string|null|undefined)=>sha?sha.slice(0,12):"—";
const status=(e:unknown)=>typeof e==="object"&&e!==null&&"status" in e?e.status:0;
const byte=(n:number)=>n<1024?n+" B":n<1048576?(n/1024).toFixed(1)+" KiB":(n/1048576).toFixed(1)+" MiB";
function State({state}:{state:string}){return <span className={"live-state "+(["success","pass","verified"].includes(state)?"success":["failed","unverified","denied","fail"].includes(state)?"failed":"stale")}>{state.replaceAll("_"," ")}</span>}
function Pane({title,children}:{title:string;children:React.ReactNode}){return <section className="surface"><h2>{title}</h2>{children}</section>}
export function Maintenance({request,csrf,expire}:Props){
 const [s,setS]=useState<Status|null>(null),[failed,setFailed]=useState(false),[refresh,setRefresh]=useState(0),[busy,setBusy]=useState(false),[message,setMessage]=useState("");
 const [confirm,setConfirm]=useState<{operation:Operation|"cancel";target:string|null;revision:string}|null>(null);
 const lock=useRef(false);
 useEffect(()=>{let active=true;let timer:number|undefined;const abort=new AbortController();
  const run=async()=>{try{const next=await request<Status>("/maintenance",{signal:abort.signal});if(active){setS(next);setFailed(false)}}catch(e){if(active){setS(null);setFailed(true);if(status(e)===401)expire()}}if(active)timer=window.setTimeout(run,PANEL_REFRESH.updates)};
  void run();return()=>{active=false;abort.abort();window.clearTimeout(timer)};
 },[request,expire,refresh]);
 const c=s?.catalog,pending=c?.jobs.find(j=>j.state==="pending"||j.state==="running"),disabled=!s||!!pending||busy||!!confirm;
 const select=(operation:Operation|"cancel",target:string|null=null)=>{if(s)setConfirm({operation,target,revision:s.revision})};
 const go=async()=>{if(!confirm||lock.current)return;const x=confirm;setConfirm(null);lock.current=true;setBusy(true);setMessage("");
  try{const r=await request<{result:string;id?:string}>("/maintenance/"+(x.operation==="cancel"?"cancel":"request"),{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":csrf},body:JSON.stringify(x.operation==="cancel"?{expected:x.revision}:{expected:x.revision,operation:x.operation,target:x.target})});setMessage(x.operation==="cancel"?"Pending request cancelled.":"Request queued for local owner confirmation. Nothing has been installed. Reference "+r.id)}
  catch(e){if(status(e)===401)expire();else setMessage("Request denied or outcome unverified. Refresh before retrying.")}
  finally{lock.current=false;setBusy(false);setRefresh(i=>i+1)}
 };
 const tested=(r:Release)=>Object.values(r.tests).every(x=>x==="pass");
 return <div className="grid gap-4 maintenance-panel">
 <div className="notice">Updates use reviewed immutable release slots. Browser actions create requests only. A local owner must execute the exact request after review; no automatic installation or service start. Full backups remain private on the server. Recovery never overwrites live trading journals.</div>
 <Pane title="Repository and active version"><div className="live-heading"><span className="muted">{failed?"Control unavailable · reconnecting":"Branch: "+branch}</span><button className="secondary" onClick={()=>setRefresh(i=>i+1)}>Refresh status</button></div>
 <div className="metrics"><div className="metric"><span>Active release</span><strong>{short(c?.active)}</strong><small>{c?.active?"Recorded code slot":"Not provisioned / unknown"}</small></div><div className="metric"><span>Previous release</span><strong>{short(c?.previous)}</strong><small>Code-only rollback</small></div><div className="metric"><span>Last checked upstream</span><strong>{short(c?.upstream)}</strong><small>{dt(c?.checked_at)}</small></div></div>
 <dl className="details"><dt>Active SHA</dt><dd className="finance-number">{c?.active??"—"}</dd><dt>Upstream SHA</dt><dd className="finance-number">{c?.upstream??"—"}</dd><dt>Repository comparison</dt><dd>{c?.active&&c.upstream&&c.active!==c.upstream?<a href={repo+"/compare/"+c.active+"..."+c.upstream} target="_blank" rel="noreferrer">Review commit changes</a>:<a href={repo+"/commits/"+branch} target="_blank" rel="noreferrer">Review branch history</a>}</dd></dl>
 <div className="worker-actions"><button className="primary" disabled={disabled} onClick={()=>select("check")}>Request repository check</button><button className="secondary" disabled={disabled||!c?.upstream} onClick={()=>select("test",c?.upstream??null)}>Request release tests</button></div></Pane>
 <Pane title="Tested release slots"><div className="overflow-x-auto"><table><thead><tr><th>Commit SHA</th><th>Core</th><th>Web</th><th>Core deps</th><th>Web deps</th><th>Frontend</th><th>Test time</th><th>Action</th></tr></thead><tbody>{c?.releases.map(r=><tr key={r.sha}><td className="finance-number">{r.sha}</td>{["core","web","core_dependencies","web_dependencies","frontend"].map(k=><td key={k}><State state={r.tests[k]??"not_run"}/></td>)}<td>{dt(r.at)}</td><td>{r.sha===c.active?"Active":<button className="secondary" disabled={disabled||!tested(r)} onClick={()=>select(r.sha===c.previous?"rollback":"activate",r.sha)}>{r.sha===c.previous?"Request rollback":"Request activation"}</button>}</td></tr>)}{!c?.releases.length&&<tr><td colSpan={8} className="empty-table">No tested releases recorded</td></tr>}</tbody></table></div><p className="muted">Activation requires all checks passed, matching sealed content, safely stopped/reconciled services, verified backup and locally provisioned release layout.</p></Pane>
 <Pane title="Private backup and recovery"><button className="primary" disabled={disabled} onClick={()=>select("backup")}>Request backup</button><div className="overflow-x-auto"><table><thead><tr><th>Backup ID</th><th>Created</th><th>Files</th><th>Size</th><th>Verification</th><th>Recovered</th><th>Action</th></tr></thead><tbody>{c?.backups.map(b=><tr key={b.id}><td className="finance-number">{b.id}</td><td>{dt(b.at)}</td><td>{b.files}</td><td>{byte(b.bytes)}</td><td><State state={b.verified?"verified":"unverified"}/></td><td>{dt(b.recovered_at)}</td><td><button className="secondary" disabled={disabled||!b.verified||b.recovered_at!==null} onClick={()=>select("recover",b.id)}>Request recovery</button></td></tr>)}{!c?.backups.length&&<tr><td colSpan={7} className="empty-table">No verified backups recorded</td></tr>}</tbody></table></div><p className="muted">Backup includes managed private configuration and state, after an idle check. Recovery verifies hashes and SQLite copies, and creates a separate root-only directory. No browser download or live journal replacement.</p></Pane>
 <Pane title="Maintenance requests">
 {pending&&<div className="notice"><State state={pending.state}/><p>{names[pending.action]} · {pending.id}</p>{pending.state==="pending"&&<><p>Execute locally after reviewing the request, using the F07 owner runbook. Local confirmation must match this request ID.</p><code>cd /opt/metis-bot &amp;&amp; sudo /opt/metis-bot/.venv/bin/python -EsB -m maintenance_admin execute {pending.id} --confirm {pending.id}</code><div className="worker-actions"><button className="secondary" disabled={busy||!!confirm} onClick={()=>select("cancel")}>Cancel pending request</button></div></>}</div>}
 {confirm&&<div role="alertdialog" aria-label="Confirm maintenance request" className="confirm-box"><h3>{confirm.operation==="cancel"?"Cancel pending request?":names[confirm.operation]+"?"}</h3>{confirm.target&&<p className="finance-number">{confirm.target}</p>}<p className="muted">This records an owner request, not execution. Local confirmation is still required.</p><div className="worker-actions"><button className="secondary" onClick={()=>setConfirm(null)}>Cancel</button><button className="primary" onClick={go}>Confirm request</button></div></div>}
 {message&&<p role="status">{message}</p>}
 <div className="overflow-x-auto"><table><thead><tr><th>Requested</th><th>Operation</th><th>Target</th><th>State</th><th>Updated</th></tr></thead><tbody>{c?.jobs.map(j=><tr key={j.id}><td>{dt(j.at)}</td><td>{names[j.action]}</td><td className="finance-number">{j.target??"—"}</td><td><State state={j.state}/></td><td>{dt(j.updated_at)}</td></tr>)}{!c?.jobs.length&&<tr><td colSpan={5} className="empty-table">No maintenance requests recorded</td></tr>}</tbody></table></div></Pane></div>;
}
