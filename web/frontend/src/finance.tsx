import {useEffect,useState,useRef} from "react";

type Mode="Dry-Run"|"Normal";
type Requester=<T>(path:string,init?:RequestInit)=>Promise<T>;
type Props={request:Requester;expire:()=>void};
type Row={venue:"NetSwap"|"QuickSwap"|"KuCoin";asset:string;available:string;held:string|null;protected:string|null;reserve_low:boolean|null};
type Frame={id:string;mode:Mode;at:number;expires_at:number;rows:Row[]};
type Opp={route:string;side:string;at:number;expires_at:number;amount:string;threshold:string;estimate:string|null;decision:string;funding:string;
 dex_price:string|null;cex_price:string|null;buy_total:string|null;sell_total:string|null;dex_cost:string|null;cex_cost:string|null;dex_floor:string|null;cex_floor:string|null;gross_spread:string|null};
type Finance={mode:Mode|null;state:string;server_time:number;observed:boolean;opportunities:Opp[];balance:Frame|null};
type History={mode:Mode;available:boolean;frames:Frame[];page:number;more:boolean;stored_inventory:Row[]|null};
type Leg={venue:string;operation:string;status:string;identity:string|null;order_id:string|null;net:string|null;cash:string|null;price:string|null;fee:{asset:string;amount:string}[]};
type Trade={id:string;mode:Mode;route:string;side:string;state:string;started_at:number|null;settled_at:number|null;amount:string;pnl:string|null;estimated_pnl?:string;actions:Leg[];balance_reset:boolean|null};
type Page={mode:Mode;records:Trade[];next:number|null};
type Summary={mode:Mode;day:string;summary:{count:number;complete:number;active:number;pnl_known:number;pnl_unknown:number;pnl:string|null;daily_count:number;daily_pnl_known:number;daily_pnl_unknown:number;daily_pnl:string|null;undated:number}};
type Health={venue:string;status:string;at:number};
type Signal={id:string;name:string;health:Health[];events:{id:string;at:number;level:string;message:string}[];connected:boolean};
const names=[["metis_netswap","NetSwap"],["cronos_mmfinance_v2","MMFinance"],["polygon_quickswap_v2","QuickSwap"],["celo_ubeswap_v2","Ubeswap"]] as const;
const modes:Mode[]=["Dry-Run","Normal"];
const states=["ACTIVE","COMPLETE","FIRST_FAILED","ABORTED","FAILED","INCOMPLETE_FINAL","INCOMPLETE"];
const decisions:Record<string,string>={below_threshold:"Below threshold",candidate:"Candidate evaluated",funding_unknown:"Funding unknown",insufficient_funds:"Insufficient funds",preflight_blocked:"Preflight/admission blocked",admitted:"Admitted to execution",filled_dry_run:"Hypothetical fill recorded",expired:"Freshness check failed",already_recorded:"Already recorded",insufficient_paper_funds:"Insufficient paper funds",blocked:"Admission blocked",not_eligible:"Not eligible",quote_unavailable:"Quote unavailable",route_filled:"Other direction already filled"};
const format=(v:string|null|undefined)=>v??"—";
const time=(v:number|null|undefined)=>v==null?"—":new Date(v*1000).toLocaleString();
const age=(v:number,t:number)=>Math.max(0,Math.floor(t-v));
const status=(e:unknown)=>typeof e==="object"&&e!==null&&"status" in e?e.status:0;
const dexName=(route:string)=>route==="USDC.e"?"QuickSwap":"NetSwap";
const baseSymbol=(route:string)=>route==="USDC.e"?"ORBS":"METIS";
const direction=(o:{side:string;route:string})=>o.side==="buy"?"BUY "+dexName(o.route)+" → SELL KuCoin":"BUY KuCoin → SELL "+dexName(o.route);
const value=(n:string|null|undefined)=>n==null?"—":n+" USDT";
function Pane({title,children}:{title:string;children:React.ReactNode}){return <section className="surface"><h2>{title}</h2>{children}</section>}
function ModePicker({mode,change}:{mode:Mode;change:(m:Mode)=>void}){return <div className="finance-tabs" role="group" aria-label="Execution mode">{modes.map(m=><button key={m} type="button" className={m===mode?"primary":"secondary"} aria-pressed={m===mode} onClick={()=>change(m)}>{m}</button>)}</div>}
function usePoll<T>(path:string,request:Requester,expire:()=>void,delay=5000){
 const [sample,setSample]=useState<{data:T;received:number;path:string}|null>(null);
 const [failed,setFailed]=useState(false);
 const [revision,setRevision]=useState(0);
 useEffect(()=>{let active=true;let timer:number|undefined;const abort=new AbortController();
  const run=async()=>{const received=Date.now();try{const data=await request<T>(path,{signal:abort.signal});
   if(active){setSample({data,received,path});setFailed(false)}
  }catch(e){if(active){setSample(null);setFailed(true);if(status(e)===401)expire()}}
  if(active)timer=window.setTimeout(run,delay)};
  void run();return()=>{active=false;abort.abort();window.clearTimeout(timer)};
 },[path,request,expire,delay,revision]);
 return {sample:sample?.path===path?sample:null,failed,refresh:()=>setRevision(x=>x+1)};
}
function useCurrent({request,expire}:Props){
 const {sample,failed,refresh}=usePoll<Finance>("/finance/live",request,expire);
 const [now,setNow]=useState(Date.now());
 useEffect(()=>{const t=window.setInterval(()=>setNow(Date.now()),500);return()=>window.clearInterval(t)},[]);
 const t=sample?sample.data.server_time+(now-sample.received)/1000:0;
 const stalled=!!sample&&now-sample.received>15000;
 const active=sample&&!stalled?sample.data:null;
 const opportunities=active?.opportunities.filter(o=>o.at<=t&&t<o.expires_at)??[];
 const balance=active?.balance&&active.balance.at<=t&&t<active.balance.expires_at?active.balance:null;
 return {data:active,opportunities,balance,now:t,failed:failed||stalled,refresh};
}
function BalanceTable({rows}:{rows:Row[]}){
 return <div className="overflow-x-auto"><table><thead><tr><th>Venue</th><th>Asset</th><th>Available / inventory</th><th>Exchange held</th><th>Protected reserve</th><th>Reserve state</th></tr></thead><tbody>
 {rows.map(r=><tr key={r.venue+r.asset}><td>{r.venue}</td><td>{r.asset}</td><td className="finance-number">{r.available}</td><td className="finance-number">{format(r.held)}</td><td className="finance-number">{format(r.protected)}</td><td>{r.reserve_low===true?<span className="live-state failed">Below reserve</span>:r.reserve_low===false?<span className="live-state success">Reserve covered</span>:"—"}</td></tr>)}
 {!rows.length&&<tr><td colSpan={6} className="empty-table">No observed balance rows.</td></tr>}</tbody></table></div>;
}
export function Opportunities(props:Props){
 const {data,opportunities,now,failed,refresh}=useCurrent(props);
 const [route,setRoute]=useState("all"),[side,setSide]=useState("all");
 const rows=opportunities.filter(r=>(route==="all"||r.route===route)&&(side==="all"||r.side===side));
 return <div className="grid gap-4"><div className="notice">NetSwap and QuickSwap can evaluate arbitrage independently against the common KuCoin cache in shared mode. MMFinance and Ubeswap remain read-only. Estimates use the configured USDT-denominated policy; they are not execution promises.</div>
 <Pane title="Current evaluations"><div className="live-heading"><span className="muted">{data?.mode??"Mode unknown"} · {failed?"Disconnected; reconnecting":data?.state??"Awaiting observation"}</span><button className="secondary" onClick={refresh}>Refresh</button></div>
 <div className="live-filter"><label>Route<select value={route} onChange={e=>setRoute(e.target.value)}><option value="all">All routes</option><option>m.USDT</option><option>m.USDC</option><option value="USDC.e">ORBS/USDC.e</option></select></label>
 <label>Direction<select value={side} onChange={e=>setSide(e.target.value)}><option value="all">Both directions</option><option value="buy">Buy DEX</option><option value="sell">Sell DEX</option></select></label></div>
 {!rows.length&&<p className="empty-table">No current evaluated opportunity. Quotes may be unavailable, expired, disabled or awaiting a cycle.</p>}
 <div className="finance-opps">{rows.map(o=><article className="quote-card" key={o.route+o.side}>
 <div className="live-heading"><h3>{baseSymbol(o.route)}/{o.route}</h3><span className={"live-state "+(["candidate","admitted","filled_dry_run"].includes(o.decision)?"success":o.decision==="below_threshold"?"stale":"failed")}>{decisions[o.decision]}</span></div>
 <p>{direction(o)} · {o.amount} {baseSymbol(o.route)}</p>
 <div className="live-prices"><div><small>Engine estimated result</small><strong>{value(o.estimate)}</strong></div><div><small>Profit threshold</small><strong>{value(o.threshold)}</strong></div></div>
 <dl className="details"><dt>{dexName(o.route)} price ({o.route}/{baseSymbol(o.route)})</dt><dd>{format(o.dex_price)}</dd><dt>KuCoin price (USDT/{baseSymbol(o.route)})</dt><dd>{format(o.cex_price)}</dd>
 <dt>Funding</dt><dd>{o.funding}</dd><dt>Gross buy / sell (venue token units)</dt><dd>{format(o.buy_total)} / {format(o.sell_total)}</dd>
 <dt>Gross spread (engine 1:1 estimate)</dt><dd>{format(o.gross_spread)}</dd><dt>Reported incremental DEX / CEX costs</dt><dd>{format(o.dex_cost)} / {format(o.cex_cost)}</dd><dt>Normal DEX / CEX signed cash floors</dt><dd>{format(o.dex_floor)} / {format(o.cex_floor)}</dd>
 <dt>Observed</dt><dd>{time(o.at)} · {age(o.at,now)}s ago</dd><dt>Expires</dt><dd>{time(o.expires_at)}</dd></dl>
 <p className="muted">{data?.mode==="Dry-Run"?"Hypothetical assessment only; pool fee already embedded in DEX quote.":"Cash floors include the engine’s existing policy bounds; separate costs may not be reported."}</p></article>)}</div></Pane></div>;
}
export function Balances(props:Props){
 const {data,balance,failed,refresh}=useCurrent(props);
 const [mode,setMode]=useState<Mode>("Dry-Run"),[page,setPage]=useState(0);
 const hist=usePoll<History>("/finance/balances?"+new URLSearchParams({mode,page:String(page)}),props.request,props.expire,15000);
 const historical=hist.sample?.data;
 const current=balance?.mode===mode?balance:null;
 return <div className="grid gap-4"><div className="notice">Separate paper inventory and observed real accounts. Values stay in their own asset units. No transfer, withdrawal or synthetic allocation; NetSwap routes share their wallet and both trading workers share one KuCoin account.</div>
 <Pane title="Balance scope"><ModePicker mode={mode} change={m=>{setMode(m);setPage(0)}}/><p className="muted">Service mode: {data?.mode??"Unknown"} · {failed?"Disconnected; reconnecting":data?.state??"Unavailable"}</p></Pane>
 <Pane title={mode==="Dry-Run"?"Current paper inventory":"Current real balances"}><div className="live-heading"><span className="muted">{current?"Observed "+time(current.at)+" · valid until "+time(current.expires_at):"No matching current balance frame"}</span><button className="secondary" onClick={refresh}>Refresh</button></div>
 {current?<BalanceTable rows={current.rows}/>:<p className="empty-table">Current balances unavailable. Historical values below are not current funds.</p>}
 <p className="muted">Wallet and paper amounts do not claim exchange-style holds; the reserve is the configured native-token floors (METIS and POL). Internal engine reservations are not reported as exchange holds.</p></Pane>
 {mode==="Dry-Run"&&historical?.stored_inventory&&<Pane title="Persisted paper ledger (last stored)"><BalanceTable rows={historical.stored_inventory}/><p className="muted">Read from SQLite paper inventory. This storage has no recorded update timestamp; not a current observation.</p></Pane>}
 <Pane title="Balance observation history"><div className="worker-actions"><button className="secondary" disabled={page===0} onClick={()=>setPage(p=>p-1)}>Newer</button><button className="secondary" disabled={!historical?.more} onClick={()=>setPage(p=>p+1)}>Older</button><span>Page {page+1}</span></div>
 <p className="muted">Up to 24 samples per mode. Historical snapshots do not authorize any operation.</p>
 {historical?.frames.map(f=><details key={f.id} className="finance-history"><summary>{time(f.at)} · {f.rows.length} observed assets</summary><BalanceTable rows={f.rows}/></details>)}
 {!historical?.frames.length&&<p className="empty-table">{hist.failed||historical&&!historical.available?"History unavailable":"No recorded samples"}</p>}</Pane></div>;
}
function PnlCard({result,mode}:{result:Summary|null;mode:Mode}){
 const s=result?.summary;
 return <div className="surface finance-summary"><h2>{mode==="Dry-Run"?"Dry-Run · hypothetical":"Normal · realized journal"}</h2>
 <div className="live-prices"><div><small>Recorded P&L sum</small><strong>{value(s?.pnl)}</strong><small>{s?s.pnl_known+" valued · "+s.pnl_unknown+" unvalued terminal records":"Unavailable"}</small></div>
 <div><small>UTC day {result?.day??"—"}</small><strong>{value(s?.daily_pnl)}</strong><small>{s?s.daily_pnl_known+" valued · "+s.daily_pnl_unknown+" unvalued today":"Unavailable"}</small></div></div>
 <p className="muted">{s?s.count+" records · "+s.complete+" complete · "+s.active+" unresolved":"Journal unavailable"}{s&&s.undated>0?" · "+s.undated+" terminal records lack recorded dates":""}</p>
 <p className="muted">{mode==="Dry-Run"?"Sum of recorded engine estimates, not real account profit.":"Only recorded realized amounts are summed; owner estimates and missing values are excluded, not zero."}</p></div>;
}
function TradeTable({rows,compact=false}:{rows:Trade[];compact?:boolean}){
 return <div className="grid gap-2">{rows.map(t=><details key={t.id} className="finance-history trade-detail"><summary>
 <span><strong>{baseSymbol(t.route)}/{t.route}</strong><small>{direction(t)}</small></span><span>{t.mode}</span><span className={"live-state "+(t.state==="COMPLETE"?"success":t.state==="ACTIVE"?"stale":"failed")}>{t.mode==="Dry-Run"?"Hypothetical fill":t.state}</span><span className="finance-number">{value(t.pnl??t.estimated_pnl)}{t.estimated_pnl!==undefined&&<small>Estimated · fixed gas</small>}</span><small>{time(t.settled_at??t.started_at)}</small></summary>
 <dl className="details"><dt>Trade ID</dt><dd className="finance-number">{t.id}</dd><dt>Requested volume</dt><dd>{t.amount} {baseSymbol(t.route)}</dd><dt>Recorded start</dt><dd>{time(t.started_at)}</dd><dt>Recorded settlement</dt><dd>{time(t.settled_at)}</dd><dt>{t.mode==="Normal"?"Realized P&L":"Estimated paper P&L"}</dt><dd>{value(t.pnl)}</dd>{t.estimated_pnl!==undefined&&<><dt>Owner estimate (fixed gas)</dt><dd>{value(t.estimated_pnl)}</dd></>}{t.balance_reset&&<><dt>Paper balance reset</dt><dd>Recorded before hypothetical fill</dd></>}</dl>
 {!t.actions.length&&<p className="muted">No durable action recorded.</p>}
 {t.actions.map((a,i)=><div className="quote-card" key={i}><div className="live-heading"><h3>{a.venue} · {a.operation}</h3><span className="live-state">{a.status}</span></div>
 <dl className="details"><dt>{a.status==="hypothetical"?"Hypothetical volume":"Observed net volume"}</dt><dd>{format(a.net)} {baseSymbol(t.route)}</dd><dt>{a.status==="hypothetical"?"Hypothetical gross cash":"Recorded signed cash"}</dt><dd>{format(a.cash)} {a.venue!=="KuCoin"?t.route:"USDT"}</dd><dt>Observed price ({a.venue!=="KuCoin"?t.route:"USDT"}/{baseSymbol(t.route)})</dt><dd>{format(a.price)}</dd><dt>Fees (asset units)</dt><dd>{a.fee.map(f=>f.amount+" "+f.asset).join(" · ")||"Not recorded"}</dd><dt>{a.venue!=="KuCoin"?"Transaction hash (durable intent)":"Client order ID"}</dt><dd className="finance-number">{format(a.identity)}</dd>{a.venue==="KuCoin"&&<><dt>Exchange order ID</dt><dd className="finance-number">{format(a.order_id)}</dd></>}</dl></div>)}
 </details>)}{!rows.length&&<p className="empty-table">{compact?"No recent records":"No matching recorded trades"}</p>}</div>;
}
function csvCell(value:unknown){
 let s=String(value??"");if(/^[=+\-@\t\r\n]/.test(s)&&!/^[-+]?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?$/.test(s))s="'"+s;
 return '"'+s.replaceAll('"','""')+'"';
}
function exportCSV(rows:Trade[],mode:Mode){
 const csv=["id,mode,route,direction,state,started_utc,settled_utc,base_asset,volume_base,pnl_usdt,estimated_pnl_usdt,balance_reset,actions_json",
 ...rows.map(t=>[t.id,t.mode,t.route,t.side,t.state,t.started_at===null?"":new Date(t.started_at*1000).toISOString(),t.settled_at===null?"":new Date(t.settled_at*1000).toISOString(),baseSymbol(t.route),t.amount,t.pnl,t.estimated_pnl,t.balance_reset,JSON.stringify(t.actions)].map(csvCell).join(","))].join("\r\n");
 const url=URL.createObjectURL(new Blob([csv],{type:"text/csv;charset=utf-8"}));
 const a=document.createElement("a");a.href=url;a.download=mode==="Normal"?"normal-trades.csv":"dry-run-trades.csv";a.click();window.setTimeout(()=>URL.revokeObjectURL(url),1000);
}
export function Trades(props:Props){
 const [mode,setMode]=useState<Mode>("Dry-Run"),[route,setRoute]=useState("all"),[state,setState]=useState("all"),[since,setSince]=useState(""),[until,setUntil]=useState("");
 const [cursors,setCursors]=useState<(number|null)[]>([null]),[message,setMessage]=useState(""),[exporting,setExporting]=useState(false);
 const exportingRef=useRef(false);
 const params=new URLSearchParams({mode,route,state});if(since)params.set("since",since);if(until)params.set("until",until);
 const valid=!since||!until||since<=until;
 const cursor=cursors[cursors.length-1];const pageParams=new URLSearchParams(params);if(cursor!=null)pageParams.set("before",String(cursor));
 const path="/finance/trades?"+pageParams;
 const result=usePoll<Page>(path,props.request,props.expire,10000);
 const totals=usePoll<Summary>("/finance/summary?"+new URLSearchParams({mode}),props.request,props.expire,20000);
 const rows=valid?result.sample?.data.records??[]:[];
 function changed(){setCursors([null]);setMessage("")}
 async function download(){
  if(!valid||exportingRef.current)return;exportingRef.current=true;setExporting(true);setMessage("");
  const all:Trade[]=[];let before:number|null=null;
  try{
   do{const p=new URLSearchParams(params);if(before!==null)p.set("before",String(before));const data=await props.request<Page>("/finance/trades?"+p);
      all.push(...data.records);before=data.next;
   }while(before!==null&&all.length<500);
   if(all.length){exportCSV(all.slice(0,500),mode);setMessage(before!==null||all.length>500?"Exported first 500 matching records; additional history exists.":"Exported "+all.length+" matching records.")}
   else setMessage("No matching records to export.");
  }catch(e){if(status(e)===401)props.expire();else setMessage("Export interrupted; no partial file downloaded.")}
  finally{exportingRef.current=false;setExporting(false)}
 }
 return <div className="grid gap-4"><div className="notice">Records come directly from separate paper and Normal journals. Legacy Normal records may not have timestamps. Unresolved actions are shown as such, not guessed successful. Costs and P&L use recorded token/engine units.</div>
 <PnlCard result={totals.sample?.data??null} mode={mode}/><Pane title="Trade journal"><ModePicker mode={mode} change={m=>{setMode(m);changed()}}/>
 <div className="live-filter"><label>Route<select value={route} onChange={e=>{setRoute(e.target.value);changed()}}><option value="all">All routes</option><option>m.USDT</option><option>m.USDC</option><option value="USDC.e">ORBS/USDC.e</option></select></label>
 <label>Status<select value={state} onChange={e=>{setState(e.target.value);changed()}}><option value="all">All statuses</option>{states.map(s=><option key={s}>{s}</option>)}</select></label>
 <label>From (UTC)<input type="date" value={since} onChange={e=>{setSince(e.target.value);changed()}}/></label><label>To (UTC)<input type="date" value={until} onChange={e=>{setUntil(e.target.value);changed()}}/></label></div>
 <p className="muted">Date filters use recorded start date; undated legacy records appear only without dates. Select a record for action details.</p>
 {!valid&&<p role="alert" className="error">Start date must not follow end date.</p>}
 <div className="worker-actions"><button className="secondary" disabled={cursors.length===1||exporting} onClick={()=>setCursors(x=>x.slice(0,-1))}>Newer</button><button className="secondary" disabled={!valid||result.sample?.data.next==null||exporting} onClick={()=>{const n=result.sample?.data.next;if(n!=null)setCursors(x=>[...x,n])}}>Older</button><span>Page {cursors.length}</span><button className="secondary" disabled={!valid||exporting} onClick={result.refresh}>Refresh</button><button className="secondary" disabled={!valid||exporting} onClick={download}>{exporting?"Exporting…":"Download filtered CSV (max 500)"}</button></div>
 {message&&<p role="status">{message}</p>}
 {valid&&(result.failed?<p className="empty-table">Journal unavailable. Reconnecting…</p>:<TradeTable rows={rows}/>)}</Pane></div>;
}
export function FinanceDashboard(props:Props){
 const current=useCurrent(props);
 const paper=usePoll<Summary>("/finance/summary?mode=Dry-Run",props.request,props.expire,20000);
 const normal=usePoll<Summary>("/finance/summary?mode=Normal",props.request,props.expire,20000);
 const recentPaper=usePoll<Page>("/finance/trades?mode=Dry-Run",props.request,props.expire,20000);
 const recentNormal=usePoll<Page>("/finance/trades?mode=Normal",props.request,props.expire,20000);
 const [signals,setSignals]=useState<Signal[]>([]);
 const {request,expire}=props;
 useEffect(()=>{let active=true;let timer:number|undefined;const abort=new AbortController();
 async function poll(){const results:Signal[]=[];
  for(const [id,name] of names){try{
    const live=await request<{health:Health[]}>("/live/"+id,{signal:abort.signal});
    const log=await request<{available:boolean;events:Signal["events"]}>("/logs/"+id+"?page=0",{signal:abort.signal});
    results.push({id,name,health:live.health,events:log.events.slice(0,3),connected:true});
   }catch(e){if(!active)return;if(status(e)===401){expire();return}results.push({id,name,health:[],events:[],connected:false})}}
  if(active){setSignals(results);timer=window.setTimeout(poll,15000)}}
 void poll();return()=>{active=false;abort.abort();window.clearTimeout(timer)};
 },[request,expire]);
 const eligible=current.opportunities.filter(o=>["admitted","filled_dry_run"].includes(o.decision)||(o.decision==="candidate"&&o.funding==="sufficient")).length;
 const events=signals.flatMap(s=>s.events.map(e=>({...e,name:s.name,key:s.id+e.id}))).sort((a,b)=>b.at-a.at).slice(0,6);
 return <div className="grid gap-4"><div className="metrics"><div className="metric"><span>Current evaluated directions</span><strong>{current.opportunities.length||"—"}</strong><small>{current.data?.mode??"Mode unknown"}</small></div>
 <div className="metric"><span>Qualified among observed</span><strong>{current.opportunities.length?eligible:"—"}</strong><small>Engine evaluations, not guaranteed fills</small></div>
 <div className="metric"><span>Current balance assets</span><strong>{current.balance?.rows.length??"—"}</strong><small>{current.balance?.mode??"No current frame"}</small></div>
 <div className="metric"><span>Unresolved Normal records</span><strong>{normal.sample?.data.summary.active??"—"}</strong><small>Journal state</small></div></div>
 <div className="finance-summary-grid"><PnlCard mode="Dry-Run" result={paper.sample?.data??null}/><PnlCard mode="Normal" result={normal.sample?.data??null}/></div>
 <Pane title="Current balances">{current.balance?<><p className="muted">{current.balance.mode} · {time(current.balance.at)}</p><BalanceTable rows={current.balance.rows}/></>:<p className="empty-table">No verified current balance frame.</p>}</Pane>
 <Pane title="Recent trade records"><h3>Normal</h3>{recentNormal.failed?<p>Normal journal unavailable.</p>:<TradeTable compact rows={recentNormal.sample?.data.records.slice(0,2)??[]}/>}<h3>Dry-Run</h3>{recentPaper.failed?<p>Dry-Run journal unavailable.</p>:<TradeTable compact rows={recentPaper.sample?.data.records.slice(0,2)??[]}/>}<p className="muted">Absent or disconnected journals are not zero trades.</p></Pane>
 <Pane title="Connection observations"><div className="overflow-x-auto"><table><thead><tr><th>Worker</th><th>Connection</th><th>Observed status</th><th>Time</th></tr></thead><tbody>{signals.map(s=>s.health.length?s.health.map(h=><tr key={s.id+h.venue}><td>{s.name}</td><td>{h.venue}</td><td>{h.status}</td><td>{time(h.at)}</td></tr>):<tr key={s.id}><td>{s.name}</td><td>—</td><td>Unavailable</td><td>—</td></tr>)}</tbody></table></div>{!signals.length&&<p className="empty-table">Waiting for connection observations.</p>}</Pane>
 <Pane title="Recent worker events"><div className="overflow-x-auto"><table><thead><tr><th>Time</th><th>Worker</th><th>Severity</th><th>Event</th></tr></thead><tbody>{events.map(e=><tr key={e.key}><td>{time(e.at)}</td><td>{e.name}</td><td>{e.level}</td><td>{e.message}</td></tr>)}</tbody></table></div>{!events.length&&<p className="empty-table">No observed recent events.</p>}</Pane></div>;
}
