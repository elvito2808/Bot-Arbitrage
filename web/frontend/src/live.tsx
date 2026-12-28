import {useEffect,useRef,useState} from "react";

type Requester=<T>(path:string,init?:RequestInit)=>Promise<T>;
type Props={panel:"prices"|"logs"|"connections";request:Requester;csrf:string;expire:()=>void};
const workers=[
 ["metis_netswap","NetSwap","Metis"],["cronos_mmfinance_v2","MMFinance","Cronos"],
 ["polygon_quickswap_v2","QuickSwap","Polygon"],["celo_ubeswap_v2","Ubeswap","Celo"]
] as const;
type Health={venue:string;status:string;at:number;latency_ms:number|null;chain_id:number|null;block:number|null;reason:string;source:string};
type Quote={venue:string;base:string;quote:string;amount:string;buy_price:string|null;sell_price:string|null;buy_cost:string|null;sell_revenue:string|null;reserve_base:string|null;reserve_quote:string|null;fee_bps:number|null;block:number|null;block_hash:string|null;observed_at:number;expires_at:number;latency_ms:number|null;router:string;buy_deviation_pct:string|null;sell_deviation_pct:string|null};
type Live={permissions:string;worker:string;server_time:number;state:string;mode:string|null;price_state:string;quotes:Quote[];last_at:number|null;applied:string|null;health:Health[];slot:"primary"|"backup"|null;backup_available:boolean;can_select:boolean;revision:string;selection_revision:string;probe:{completed_at:number;health:Health[]}|null};
type Log={id:string;at:number;code:string;level:string;message:string;block:number|null;worker:string};
type Logs={available:boolean;page:number;more:boolean;events:Omit<Log,"worker">[]};
type Sample={data:Live;received:number};
const time=(t:number|null)=>t===null?"—":new Date(t*1000).toLocaleString();
const duration=(t:number|null)=>t===null?"—":Math.round(t)+" ms";
const name=(id:string)=>workers.find(w=>w[0]===id)?.[1]??id;
const statusCode=(e:unknown)=>typeof e==="object"&&e!==null&&"status" in e?e.status:0;
const labels:Record<string,string>={read_ok:"Read completed",read_failed:"Read unavailable",quote_failed:"Quote cycle failed",disabled:"Disabled",wrong_chain:"Wrong chain",probe_failed:"Probe failed",rate_limited:"Rate limited",unknown:"Not observed",engine_read:"Engine read",quote_cycle:"Quote cycle",provider_probe:"Public provider probe",telegram_poll:"Telegram long poll",matched:"Router matched (worker-reported)",reserve_calculation:"Reserve calculation (not Router comparison)",not_applicable:"Not applicable"};
function HealthTable({rows}:{rows:Health[]}) {
 return <div className="overflow-x-auto"><table><thead><tr><th>Connection</th><th>Status</th><th>Source / duration</th><th>Chain / block</th><th>Observed</th><th>Result</th></tr></thead><tbody>
 {rows.map(h=><tr key={h.venue}><td>{h.venue}</td><td><span className={"live-state "+h.status}>{h.status}</span></td><td>{labels[h.source]} · {duration(h.latency_ms)}</td><td>{h.chain_id??"—"} / {h.block??"—"}</td><td>{time(h.at)}</td><td>{labels[h.reason]}</td></tr>)}
 </tbody></table></div>;
}
function PriceCard({sample,worker,now}:{sample:Sample|undefined;worker:typeof workers[number];now:number}) {
 const data=sample?.data;
 const serverNow=sample?sample.data.server_time+(now-sample.received)/1000:0;
 const quotes=data?.quotes.filter(q=>q.observed_at<=serverNow&&serverNow<q.expires_at)??[];
 const state=!data?"disconnected":quotes.length?"fresh":data.price_state==="fresh"?"expired":data.price_state;
 return <section className="surface live-card"><div className="live-heading"><h2>{worker[1]} <small className="muted">{worker[2]}</small></h2><span className={"live-state "+state}>{state}</span></div>
 <p className="muted">{data?.state??"unknown"} · {data?.mode??"mode unknown"} · Last quote {time(data?.last_at??null)}</p>
 {data?.applied&&<p className="muted">Applied configuration <code>{data.applied.slice(0,12)}</code></p>}
 {!quotes.length?<p className="empty-table">No current quote available.</p>:quotes.map((q,i)=><div className="quote-card" key={q.venue+q.quote+q.amount+i}>
 <div className="live-heading"><h3>{q.venue} · {q.base}/{q.quote}</h3><span className="muted">Expires in {Math.max(0,Math.floor(q.expires_at-serverNow))}s</span></div>
 <p>Volume: {q.amount} {q.base}</p><div className="live-prices">
 <div><small>BUY · {q.quote}/{q.base}</small><strong>{q.buy_price??"—"}</strong><small>Total: {q.buy_cost??"—"} {q.quote}</small></div>
 <div><small>SELL · {q.quote}/{q.base}</small><strong>{q.sell_price??"—"}</strong><small>Total: {q.sell_revenue??"—"} {q.quote}</small></div></div>
 <dl className="details"><dt>Observed</dt><dd>{time(q.observed_at)}</dd><dt>Expires</dt><dd>{time(q.expires_at)}</dd><dt>Observation age</dt><dd>{Math.max(0,Math.floor(serverNow-q.observed_at))}s</dd>
 <dt>Pool reserves</dt><dd>{q.reserve_base===null?"—":q.reserve_base+" "+q.base+" / "+q.reserve_quote+" "+q.quote}</dd>
 <dt>Pool fee</dt><dd>{q.fee_bps===null?"Not reported":q.fee_bps/100+"% ("+q.fee_bps+" bps)"}</dd><dt>Effective price deviation (incl. pool fee)</dt><dd>Buy {q.buy_deviation_pct===null?"—":q.buy_deviation_pct+"%"} · Sell {q.sell_deviation_pct===null?"—":q.sell_deviation_pct+"%"}</dd><dt>Quote cycle duration</dt><dd>{duration(q.latency_ms)}</dd>
 <dt>Block / hash</dt><dd>{q.block??"—"} <code>{q.block_hash??""}</code></dd><dt>Router status</dt><dd>{labels[q.router]}</dd></dl>
 {q.venue==="KuCoin"&&<p className="muted">Gross depth-based quote, before exchange fees.</p>}
 </div>)}
 </section>;
}
export function LivePanels({panel,request,csrf,expire}:Props){
 const [samples,setSamples]=useState<Record<string,Sample>>({});
 const [logs,setLogs]=useState<Record<string,Log[]>>({});
 const [logState,setLogState]=useState<Record<string,string>>({});
 const [pages,setPages]=useState<Record<string,number>>({});
 const [more,setMore]=useState<Record<string,boolean>>({});
 const [selected,setSelected]=useState<string[]>(workers.map(w=>w[0]));
 const [level,setLevel]=useState("all"),[query,setQuery]=useState(""),[from,setFrom]=useState(""),[to,setTo]=useState("");
 const [paused,setPaused]=useState(false),[follow,setFollow]=useState(true),[now,setNow]=useState(Date.now());
 const [busy,setBusy]=useState(""),[notice,setNotice]=useState(""),[confirm,setConfirm]=useState<{data:Live;slot:"primary"|"backup"}|null>(null);
 const [refresh,setRefresh]=useState(0);
 const scroll=useRef<HTMLDivElement>(null);
 useEffect(()=>{const timer=window.setInterval(()=>setNow(Date.now()),500);return()=>window.clearInterval(timer)},[]);
 useEffect(()=>{
  let active=true;let timer:number|undefined;const abort=new AbortController();
  if(panel==="logs"&&paused)return;
  async function poll(){
   await Promise.all(workers.map(async ([id])=>{
    try{
     if(panel==="logs"){
      const d=await request<Logs>("/logs/"+id+"?page=0",{signal:abort.signal});
      if(!active)return;
      setLogState(x=>({...x,[id]:d.available?"connected":"unavailable"}));
      setMore(x=>({...x,[id]:x[id]??d.more}));setPages(x=>({...x,[id]:x[id]??0}));
      setLogs(x=>{const merged=new Map((x[id]??[]).map(e=>[e.id,e]));d.events.forEach(e=>merged.set(e.id,{...e,worker:id}));
       return {...x,[id]:[...merged.values()].sort((a,b)=>b.at-a.at||b.id.localeCompare(a.id)).slice(0,160)}});
     }else{
      const requested=Date.now();
      const data=await request<Live>("/live/"+id,{signal:abort.signal});
      if(active)setSamples(x=>({...x,[id]:{data,received:requested}}));
     }
    }catch(e){if(!active)return;if(statusCode(e)===401){expire();return;}
      if(panel==="logs")setLogState(x=>({...x,[id]:"disconnected"}));
      else setSamples(x=>{const next={...x};delete next[id];return next});
    }
   }));
   if(active)timer=window.setTimeout(poll,3000);
  }
  void poll();return()=>{active=false;abort.abort();window.clearTimeout(timer)};
 },[panel,request,expire,paused,refresh]);
 useEffect(()=>{if(follow&&scroll.current)scroll.current.scrollTop=0},[logs,follow]);
 async function older(){
  setBusy("history");
  try{
   for(const id of selected){
    const page=(pages[id]??0)+1;if(page>3||!more[id])continue;
    const d=await request<Logs>("/logs/"+id+"?page="+page);
    setPages(x=>({...x,[id]:page}));setMore(x=>({...x,[id]:d.more}));
    setLogs(x=>{const merged=new Map((x[id]??[]).map(e=>[e.id,e]));d.events.forEach(e=>merged.set(e.id,{...e,worker:id}));return {...x,[id]:[...merged.values()].sort((a,b)=>b.at-a.at).slice(0,160)}});
   }
  }catch(e){if(statusCode(e)===401)expire();else setNotice("History unavailable; reconnect will continue.")}
  finally{setBusy("")}
 }
 async function mutate(id:string,action:string,body:object){
  setBusy(id);setNotice("");setConfirm(null);
  try{await request("/connections/"+id+"/"+action,{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":csrf},body:JSON.stringify(body)});
   setNotice(action==="probe"?"Probe completed. Review the measured result below.":"RPC slot saved. The next worker start uses this slot.");
  }catch(e){if(statusCode(e)===401)expire();else setNotice(statusCode(e)===409?"Denied or busy. Recheck status; probes are limited to one every 30 seconds.":"Outcome unavailable. Refresh before trying again.")}
  finally{setBusy("");setRefresh(x=>x+1)}
 }
 const filtered=selected.flatMap(id=>logs[id]??[]).filter(e=>(level==="all"||e.level===level)&&(!from||e.at>=new Date(from).getTime()/1000)&&(!to||e.at<=new Date(to).getTime()/1000)&&(!query||[name(e.worker),e.level,e.message,e.code,String(e.block??"")].join(" ").toLowerCase().includes(query.toLowerCase()))).sort((a,b)=>b.at-a.at);
 function download(){
  const quote=(s:unknown)=>'"'+String(s??"").replaceAll('"','""')+'"';
  const csv=["Time,Worker,Level,Message,Block",...filtered.map(e=>[new Date(e.at*1000).toISOString(),name(e.worker),e.level,e.message,e.block].map(quote).join(","))].join("\r\n");
  const url=URL.createObjectURL(new Blob([csv],{type:"text/csv;charset=utf-8"}));
  const a=document.createElement("a");a.href=url;a.download="worker-logs.csv";a.click();window.setTimeout(()=>URL.revokeObjectURL(url),1000);
 }
 if(panel==="prices")return <div className="grid gap-4"><div className="notice">Live engine observations · refresh every 3 seconds. Expired prices are hidden. Token units are not converted to USD. Network fees are excluded. Effective price deviation includes the pool fee; it is a display metric from the reported reserves and quote.</div>
 {workers.map(w=><PriceCard key={w[0]} worker={w} sample={samples[w[0]]} now={now}/>)}</div>;
 if(panel==="logs")return <section className="surface"><div className="live-heading"><h2>Worker events</h2><button className="secondary" onClick={()=>setPaused(!paused)}>{paused?"Resume":"Pause"}</button></div>
 <p className="muted">Structured engine events, newest first. Rolling history: up to 160 events per worker; no raw journal or secrets.</p>
 <div className="live-filter">{workers.map(([id,n])=><label key={id}><input type="checkbox" checked={selected.includes(id)} onChange={e=>setSelected(x=>e.target.checked?[...x,id]:x.filter(v=>v!==id))}/>{n} · {logState[id]??"unknown"}</label>)}</div>
 <div className="live-filter"><label>Severity<select value={level} onChange={e=>setLevel(e.target.value)}><option value="all">All</option>{["INFO","WARNING","ERROR"].map(l=><option key={l}>{l}</option>)}</select></label>
 <label>Search<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Event or block"/></label><label>From<input type="datetime-local" value={from} onChange={e=>setFrom(e.target.value)}/></label><label>To<input type="datetime-local" value={to} onChange={e=>setTo(e.target.value)}/></label></div>
 <div className="worker-actions"><button className="secondary" disabled={!!busy||!selected.some(id=>(pages[id]??0)<3&&more[id])} onClick={older}>Load older</button><button className="secondary" disabled={!filtered.length} onClick={download}>Download filtered CSV</button><label><input type="checkbox" checked={follow} onChange={e=>setFollow(e.target.checked)}/>Follow newest</label></div>
 {notice&&<p role="status">{notice}</p>}<div className="log-scroll overflow-x-auto" ref={scroll}><table><thead><tr><th>Time</th><th>Worker</th><th>Level</th><th>Message</th><th>Block</th></tr></thead><tbody>{filtered.map(e=><tr key={e.worker+e.id}><td>{time(e.at)}</td><td>{name(e.worker)}</td><td>{e.level}</td><td>{e.message}</td><td>{e.block??"—"}</td></tr>)}{!filtered.length&&<tr><td colSpan={5} className="empty-table">No matching recorded events.</td></tr>}</tbody></table></div>
 </section>;
 return <div className="grid gap-4"><div className="notice">Observe engine health or run a fixed public read test. No orders, private API permission tests, or automatic RPC failover. Backup endpoints must be provisioned locally. Telegram duration is long-poll time, not network RTT.</div>
 {notice&&<p className="notice" role="status">{notice}</p>}
 {confirm&&<section className="confirm-box" role="alertdialog" aria-label="Confirm RPC selection"><h2>Select {confirm.slot} RPC for {name(confirm.data.worker)}?</h2><p>Only a stopped worker with boot disabled can change endpoints. Shared NetSwap and QuickSwap also require journal reconciliation. This does not start the worker.</p><div className="worker-actions"><button className="secondary" onClick={()=>setConfirm(null)}>Cancel</button><button className="primary" onClick={()=>mutate(confirm.data.worker,"select",{slot:confirm.slot,expected:confirm.data.revision,selection_revision:confirm.data.selection_revision})}>Confirm selection</button></div></section>}
 {workers.map(([id,n,network])=>{const sample=samples[id];const d=sample?.data;const stalled=!!sample&&now-sample.received>15000;return <section className="surface" key={id}><div className="live-heading"><h2>{n} <small className="muted">{network}</small></h2><span className="muted">{d?.state??"Disconnected"}</span></div>
 {d?<><HealthTable rows={stalled?d.health.map(h=>({...h,status:"stale",reason:"unknown"})):d.health}/><div className="worker-actions"><span>Selected RPC: <strong>{d.slot??"Unknown"}</strong> · Backup {d.backup_available?"provisioned":"unavailable"}</span>
 <button className="secondary" disabled={!!busy||!!confirm||stalled||!d.slot} onClick={()=>mutate(id,"probe",{})}>{busy===id?"Waiting…":"Test public connection"}</button>
 <button className="secondary" disabled={!!busy||!!confirm||stalled||!d.can_select||d.slot==="primary"} onClick={()=>setConfirm({data:d,slot:"primary"})}>Select primary</button>
 <button className="secondary" disabled={!!busy||!!confirm||stalled||!d.can_select||!d.backup_available||d.slot==="backup"} onClick={()=>setConfirm({data:d,slot:"backup"})}>Select backup</button></div>
 {d.probe&&<><h3>Last public test · {time(d.probe.completed_at)}</h3><HealthTable rows={d.probe.health}/></>}
 {(id==="metis_netswap"||id==="polygon_quickswap_v2"&&d.mode!=="Read-only")&&<p className="muted">KuCoin private API permissions: {d.permissions==="verified"?"Spot and account read verified by existing managed Normal startup":d.permissions==="failed"?"Existing managed Normal startup check failed":"Not observed in this invocation"}. No private probe is initiated by the dashboard.</p>}</>:<p className="empty-table">Connection data unavailable. Reconnecting…</p>}</section>})}</div>;
}
