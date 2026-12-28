import {useEffect,useRef,useState} from "react";
type Requester=<T>(path:string,init?:RequestInit)=>Promise<T>;
type Props={request:Requester;expire:()=>void;csrf:string};
const categories=["trade","opportunity","service","error","recovery"] as const;
type Category=typeof categories[number];
type Policy={enabled:boolean;minimum:string;events:Record<Category,boolean>};
type History={id:string;event:Category|"test";level:string;mode:string|null;at:number;updated_at:number;delivery:string;attempts:number};
type Notification={policy:Policy;revision:string;state:string;applied:string|null;observed_at:number|null;server_time:number;queued:number|null;history:History[];last_test:{id:string;at:number;expires_at:number}|null;can_test:boolean;cooldown:number};
type Service={id:string;state:string;result:string;pid:number|null;memory_bytes:number|null;cpu_ns:number|null;tasks:number|null;restarts:number|null;uptime:number|null;observed_at:number};
type Disk={total:number;free:number;available:number};
type Snapshot={at:number;host_at:number;host:{cpu_percent:number|null;memory:{total:number;available:number;swap_total:number;swap_free:number}|null;load:number[]|null;uptime:number|null;network:{rx_bytes:number;tx_bytes:number;rx_per_second:number;tx_per_second:number;interval:number}|null};disks:{root:Disk|null;bot_state:Disk|null};services:Service[];databases:Record<string,{bytes:number;modified_at:number}|null>;clock_sync:boolean|null;errors:{id:string;at:number;worker:string;code:string}[];log_sources:string[]};
const names:Record<string,string>={metis_netswap:"NetSwap",cronos_mmfinance_v2:"MMFinance",polygon_quickswap_v2:"QuickSwap",celo_ubeswap_v2:"Ubeswap",telegram:"Telegram companion",telegram_socket:"Telegram event socket",dashboard:"Web dashboard",control_socket:"Dashboard control socket"};
const formatTime=(v:number|null|undefined)=>v==null?"—":new Date(v*1000).toLocaleString();
const statusCode=(e:unknown)=>typeof e==="object"&&e!==null&&"status" in e?e.status:0;
const words=(s:string)=>s.replaceAll("_"," ");
const bytes=(v:number|null|undefined)=>{if(v==null)return "—";const units=["B","KiB","MiB","GiB","TiB","PiB"];let i=0;while(v>=1024&&i<units.length-1){v/=1024;i++}return v.toFixed(i===0?0:2)+" "+units[i]};
const duration=(v:number|null|undefined)=>v==null?"—":Math.floor(v/86400)+"d "+Math.floor(v%86400/3600)+"h "+Math.floor(v%3600/60)+"m";
function Pane({title,children}:{title:string;children:React.ReactNode}){return <section className="surface"><h2>{title}</h2>{children}</section>}
function usePoll<T>(path:string,request:Requester,expire:()=>void,delay:number){
 const [sample,setSample]=useState<T|null>(null),[failed,setFailed]=useState(false),[version,setVersion]=useState(0),[tick,setTick]=useState(Date.now());
 const received=useRef(0);
 useEffect(()=>{const t=window.setInterval(()=>setTick(Date.now()),1000);return()=>window.clearInterval(t)},[]);
 useEffect(()=>{let active=true;let timer:number|undefined;const abort=new AbortController();
  const run=async()=>{const start=Date.now();try{const data=await request<T>(path,{signal:abort.signal});if(active){received.current=start;setSample(data);setFailed(false)}}catch(e){if(active){setSample(null);setFailed(true);if(statusCode(e)===401)expire()}}if(active)timer=window.setTimeout(run,delay)};
  void run();return()=>{active=false;abort.abort();window.clearTimeout(timer)};
 },[path,request,expire,delay,version]);
 const stale=sample!==null&&tick-received.current>Math.max(15000,delay*6);
 return {sample:stale?null:sample,failed:failed||stale,refresh:()=>setVersion(x=>x+1)};
}
function State({value}:{value:string}){return <span className={"live-state "+(["active","sent","success","applied"].includes(value)?"success":["failed","unverified","dropped","expired","unknown"].includes(value)?"failed":"stale")}>{words(value)}</span>}
export function Notifications({request,expire,csrf}:Props){
 const {sample:s,failed,refresh}=usePoll<Notification>("/notifications",request,expire,3000);
 const [draft,setDraft]=useState<Policy|null>(null),[base,setBase]=useState<string|null>(null);
 const [busy,setBusy]=useState(false),[confirm,setConfirm]=useState<"save"|"test"|null>(null),[message,setMessage]=useState(""),[level,setLevel]=useState("all"),[category,setCategory]=useState("all"),[delivery,setDelivery]=useState("all");
 const running=useRef(false);
 const changed=draft!==null&&s!==null&&JSON.stringify(draft)!==JSON.stringify(s.policy);
 const conflict=changed&&base!==s?.revision;
 useEffect(()=>{if(s&&draft===null){setDraft(s.policy);setBase(s.revision)}else if(s&&!changed){setDraft(s.policy);setBase(s.revision)}},[s]); // preserve unsaved edits across polls
 const reload=()=>{setDraft(s?.policy??null);setBase(s?.revision??null);setMessage("");refresh()};
 async function execute(){
  if(!s||!confirm||running.current)return;
  const action=confirm;setConfirm(null);running.current=true;setBusy(true);setMessage("");
  try{
   if(action==="save"&&(!draft||conflict))throw Error();
   const r=await request<{result:string;id?:string}>("/notifications/"+action,{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":csrf},body:JSON.stringify(action==="save"?{expected:base,policy:draft}:{expected:s.revision})});
   if(action==="save"){setDraft(null);setBase(null);setMessage("Preferences saved. Waiting for companion acknowledgement.")}
   else setMessage("Test request accepted. Delivery is not confirmed until the history reports sent. Reference "+r.id);
  }catch(e){if(statusCode(e)===401)expire();else setMessage("Operation denied or outcome unverified. Refresh before retrying.")}
  finally{running.current=false;setBusy(false);refresh()}
 }
 const rows=s?.history.filter(r=>(level==="all"||r.level===level)&&(category==="all"||r.event===category)&&(delivery==="all"||r.delivery===delivery))??[];
 return <div className="grid gap-4">
 <div className="notice">Telegram sends only to the existing private owner. Bot token, user ID and chat ID remain in the protected server setup (CLI). No credential or custom message is accepted here.</div>
 <Pane title="Telegram companion"><div className="live-heading"><State value={s?.state??"unknown"}/><button className="secondary" onClick={refresh}>Refresh</button></div>
 <div className="metrics"><div className="metric"><span>Queue</span><strong>{s?.queued??"—"}</strong><small>Includes command replies</small></div><div className="metric"><span>Preferences</span><strong>{s?.applied===s?.revision&&s?.applied?"Applied":"—"}</strong><small>{s?.applied&&s.applied!==s.revision?"Saved version not yet acknowledged":"Companion observation"}</small></div></div>
 <p className="muted">{failed?"Disconnected; reconnecting":"Observed "+formatTime(s?.observed_at)}</p>
 <button className="primary" disabled={!s?.can_test||busy||!!confirm} onClick={()=>setConfirm("test")}>Send test notification</button>
 <p className="muted">{s?.cooldown?Math.ceil(s.cooldown)+" seconds until another request":s?.can_test?"One fixed test message, at most one attempt.":"Test unavailable until companion observation is current."}</p>
 {s?.last_test&&<p>Last test requested {formatTime(s.last_test.at)} · {s.history.find(x=>x.id===s.last_test?.id)?.delivery??"awaiting companion evidence"}</p>}
 </Pane>
 <Pane title="Automatic notifications">
 {draft&&s?<><label className="ops-check"><input type="checkbox" checked={draft.enabled} disabled={busy} onChange={e=>setDraft({...draft,enabled:e.target.checked})}/> Enable automatic alerts</label>
 <div className="live-filter"><label>Minimum importance<select value={draft.minimum} disabled={busy} onChange={e=>setDraft({...draft,minimum:e.target.value})}><option>INFO</option><option>WARNING</option><option>ERROR</option></select></label></div>
 <div className="ops-checks">{categories.map(c=><label key={c} className="ops-check"><input type="checkbox" checked={draft.events[c]} disabled={busy} onChange={e=>setDraft({...draft,events:{...draft.events,[c]:e.target.checked}})}/>{({trade:"Trade outcomes",opportunity:"Arbitrage opportunities",service:"Service transitions",error:"Repeated errors",recovery:"Error recovery"})[c]}</label>)}</div>
 <p className="muted">Applies to new automatic alerts from the managed trading notifier, not Telegram commands, tests or trading decisions. Previously queued messages retain their original delivery policy.</p>
 {conflict&&<p className="error">Preferences changed elsewhere; reload before saving.</p>}
 <div className="worker-actions"><button className="secondary" disabled={busy} onClick={reload}>Reload saved</button><button className="primary" disabled={!changed||conflict||busy||!!confirm} onClick={()=>setConfirm("save")}>Save preferences</button></div></>:<p className="empty-table">Preferences unavailable.</p>}
 {confirm&&<div role="alertdialog" aria-label="Confirm notification operation" className="confirm-box"><h3>{confirm==="save"?"Save notification preferences?":"Send fixed test to configured owner?"}</h3><div className="worker-actions"><button className="secondary" onClick={()=>setConfirm(null)}>Cancel</button><button className="primary" onClick={execute}>{confirm==="save"?"Confirm save":"Confirm test"}</button></div></div>}
 {message&&<p role="status">{message}</p>}
 </Pane>
 <Pane title="Delivery history"><div className="live-filter"><label>Importance<select aria-label="Importance" value={level} onChange={e=>setLevel(e.target.value)}><option value="all">All levels</option>{["INFO","WARNING","ERROR"].map(x=><option key={x}>{x}</option>)}</select></label><label>Event<select aria-label="Event" value={category} onChange={e=>setCategory(e.target.value)}><option value="all">All events</option>{[...categories,"test"].map(x=><option key={x}>{x}</option>)}</select></label><label>Delivery<select aria-label="Delivery" value={delivery} onChange={e=>setDelivery(e.target.value)}><option value="all">All statuses</option>{["queued","sent","retrying","suppressed","dropped","expired","unverified","failed"].map(x=><option key={x}>{x}</option>)}</select></label></div>
 <div className="overflow-x-auto"><table><thead><tr><th>Event time</th><th>Event</th><th>Level</th><th>Mode</th><th>Delivery</th><th>Attempts</th><th>Updated</th></tr></thead><tbody>{rows.map(r=><tr key={r.id}><td>{formatTime(r.at)}</td><td>{r.event}</td><td>{r.level}</td><td>{r.mode??"—"}</td><td><State value={r.delivery}/></td><td>{r.attempts}</td><td>{formatTime(r.updated_at)}</td></tr>)}{!rows.length&&<tr><td colSpan={7} className="empty-table">{s?.observed_at?"No matching delivery records":"Delivery history unavailable until companion is active"}</td></tr>}</tbody></table></div><p className="muted">Latest 40 tracked automatic alerts and tests; no private message bodies. Sent means Telegram accepted the request, not that the owner read it.</p></Pane></div>;
}
function Gauge({label,percent,detail}:{label:string;percent:number|null;detail:string}){
 return <div className="metric"><span>{label}</span><strong>{percent==null?"—":percent.toFixed(1)+"%"}</strong>{percent!==null&&<progress className="ops-progress" aria-label={label+" usage"} value={percent} max={100}/>}<small>{detail}</small></div>
}
export function SystemMonitor({request,expire}:Props){
 const {sample:s,failed,refresh}=usePoll<Snapshot>("/system",request,expire,10000);
 const mem=s?.host.memory,d=s?.disks.root,storage=s?.disks.bot_state,n=s?.host.network;
 const used=(total:number,available:number)=>total>0?100*(total-available)/total:null;
 return <div className="grid gap-4"><Pane title="Host resources"><div className="live-heading"><span className="muted">{failed?"Disconnected; reconnecting":"Host sample "+formatTime(s?.host_at)}</span><button className="secondary" onClick={refresh}>Refresh</button></div>
 <div className="metrics"><Gauge label="CPU" percent={s?.host.cpu_percent??null} detail="Aggregate measured utilization"/><Gauge label="RAM" percent={mem?used(mem.total,mem.available):null} detail={mem?bytes(mem.available)+" available / "+bytes(mem.total):"Unavailable"}/><Gauge label="Root disk" percent={d?used(d.total,d.free):null} detail={d?bytes(d.available)+" available": "Unavailable"}/><Gauge label="Bot state disk" percent={storage?used(storage.total,storage.free):null} detail={storage?bytes(storage.available)+" available":"Unavailable"}/></div>
 <dl className="details"><dt>Load (1 / 5 / 15 min)</dt><dd>{s?.host.load?.join(" / ")??"—"}</dd><dt>Host uptime</dt><dd>{duration(s?.host.uptime)}</dd><dt>Swap</dt><dd>{mem?bytes(mem.swap_total-mem.swap_free)+" / "+bytes(mem.swap_total):"—"}</dd><dt>Network receive / transmit</dt><dd>{n?bytes(n.rx_per_second)+"/s / "+bytes(n.tx_per_second)+"/s":"—"}</dd><dt>Network counters (non-loopback)</dt><dd>{n?bytes(n.rx_bytes)+" received / "+bytes(n.tx_bytes)+" sent":"—"}</dd><dt>Network sample interval</dt><dd>{n?n.interval+" s":"—"}</dd><dt>Server time synchronization</dt><dd>{s?.clock_sync===true?"Synchronized":s?.clock_sync===false?"Not synchronized":"Unknown"}</dd><dt>Current page transport</dt><dd>{window.location.protocol==="https:"&&window.isSecureContext?"HTTPS · secure context":"Local HTTP / not HTTPS"}</dd></dl>
 <p className="muted">Read-only host samples; no external network probes. Transport reflects this browser session, not a certificate-expiry check.</p></Pane>
 <Pane title="Service resources"><div className="overflow-x-auto"><table><thead><tr><th>Service</th><th>State</th><th>Result</th><th>PID</th><th>RAM</th><th>CPU time</th><th>Tasks</th><th>Restarts</th><th>Uptime</th><th>Observed</th></tr></thead><tbody>{s?.services.map(r=><tr key={r.id}><td>{names[r.id]}</td><td><State value={r.state}/></td><td>{words(r.result)}</td><td>{r.pid??"—"}</td><td>{bytes(r.memory_bytes)}</td><td>{r.cpu_ns==null?"—":(r.cpu_ns/1e9).toFixed(2)+" s"}</td><td>{r.tasks??"—"}</td><td>{r.restarts??"—"}</td><td>{duration(r.uptime)}</td><td>{formatTime(r.observed_at)}</td></tr>)}{!s&&<tr><td colSpan={10} className="empty-table">Service metrics unavailable</td></tr>}</tbody></table></div><p className="muted">Physical systemd units: in shared mode, both trading Workers’ resource usage belongs to NetSwap’s service; the separate QuickSwap peer is stopped. CPU is accumulated systemd time.</p></Pane>
 <Pane title="Journal files"><div className="overflow-x-auto"><table><thead><tr><th>Journal</th><th>File size</th><th>Last modified</th></tr></thead><tbody>{["paper","normal","quickswap"].map(k=><tr key={k}><td>{k==="paper"?"Dry-Run":k==="quickswap"?"QuickSwap execution":"Normal (shared KuCoin)"}</td><td>{bytes(s?.databases[k]?.bytes)}</td><td>{formatTime(s?.databases[k]?.modified_at)}</td></tr>)}</tbody></table></div><p className="muted">File metadata only; does not establish journal integrity or trade readiness.</p></Pane>
 <Pane title="Recent worker warnings and errors"><p className="muted">Structured event sources available: {s?.log_sources.length??"—"} / 4</p><div className="overflow-x-auto"><table><thead><tr><th>Time</th><th>Worker</th><th>Event</th></tr></thead><tbody>{s?.errors.map(e=><tr key={e.worker+e.id}><td>{formatTime(e.at)}</td><td>{names[e.worker]}</td><td>{words(e.code)}</td></tr>)}{!s?.errors.length&&<tr><td colSpan={3} className="empty-table">{s?.log_sources.length?"No warnings/errors in available rolling history":"Event sources unavailable"}</td></tr>}</tbody></table></div></Pane></div>;
}
