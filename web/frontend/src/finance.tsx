import {useEffect,useState,useRef} from "react";
import {PANEL_REFRESH} from "./panel_schedule";

type Mode="Dry-Run"|"Normal";
type Requester=<T>(path:string,init?:RequestInit)=>Promise<T>;
type Props={request:Requester;expire:()=>void};
type Row={venue:"NetSwap"|"QuickSwap"|"KuCoin";asset:string;available:string;held:string|null;protected:string|null;reserve_low:boolean|null};
type Frame={id:string;mode:Mode;at:number;expires_at:number;rows:Row[]};
type LatestBalance={mode:Mode;frame:Frame|null;sampled_at:number|null};
type Leg={venue:string;operation:string;status:string;identity:string|null;order_id:string|null;net:string|null;cash:string|null;price:string|null;fee:{asset:string;amount:string}[]};
type Trade={id:string;mode:Mode;route:string;side:string;state:string;started_at:number|null;settled_at:number|null;amount:string;pnl:string|null;estimated_pnl?:string;actions:Leg[];balance_reset:boolean|null};
type Page={mode:Mode;records:Trade[];next:number|null};
type Summary={mode:Mode;day:string;summary:{count:number;complete:number;active:number;pnl_known:number;pnl_unknown:number;pnl:string|null;daily_count:number;daily_pnl_known:number;daily_pnl_unknown:number;daily_pnl:string|null;undated:number}};
type Health={venue:string;status:string;at:number};
type Signal={id:string;name:string;health:Health[];events:{id:string;at:number;level:string;message:string}[];connected:boolean};
const names=[["metis_netswap","NetSwap"],["cronos_mmfinance_v2","MMFinance"],["polygon_quickswap_v2","QuickSwap"],["celo_ubeswap_v2","Ubeswap"]] as const;
const modes:Mode[]=["Dry-Run","Normal"];
const format=(v:string|null|undefined)=>v??"—";
const time=(v:number|null|undefined)=>v==null?"—":new Date(v*1000).toLocaleString();
const status=(e:unknown)=>typeof e==="object"&&e!==null&&"status" in e?e.status:0;
const dexName=(route:string)=>route==="USDC.e"?"QuickSwap":"NetSwap";
const baseSymbol=(route:string)=>route==="USDC.e"?"ORBS":"METIS";
const direction=(o:{side:string;route:string})=>o.side==="buy"?"BUY "+dexName(o.route)+" → SELL KuCoin":"BUY KuCoin → SELL "+dexName(o.route);
const value=(n:string|null|undefined)=>n==null?"—":n+" USDT";
function Pane({title,children}:{title:string;children:React.ReactNode}){return <section className="surface"><h2>{title}</h2>{children}</section>}
function ModePicker({mode,change}:{mode:Mode;change:(m:Mode)=>void}){return <div className="finance-tabs" role="group" aria-label="Execution mode">{modes.map(m=><button key={m} type="button" className={m===mode?"primary":"secondary"} aria-pressed={m===mode} onClick={()=>change(m)}>{m}</button>)}</div>}
function usePoll<T>(path:string,request:Requester,expire:()=>void,delay:number|null){
 const [sample,setSample]=useState<{data:T;received:number;path:string}|null>(null);
 const [failed,setFailed]=useState(false);
 const [revision,setRevision]=useState(0);
 useEffect(()=>{let active=true;let timer:number|undefined;const abort=new AbortController();
  const run=async()=>{const received=Date.now();try{const data=await request<T>(path,{signal:abort.signal});
   if(active){setSample({data,received,path});setFailed(false)}
  }catch(e){if(active){setSample(null);setFailed(true);if(status(e)===401)expire()}}
  if(active&&delay!==null)timer=window.setTimeout(run,delay)};
  void run();return()=>{active=false;abort.abort();window.clearTimeout(timer)};
 },[path,request,expire,delay,revision]);
 return {sample:sample?.path===path?sample:null,failed,refresh:()=>setRevision(x=>x+1)};
}
function BalanceTable({rows}:{rows:Row[]}){
 return <div className="overflow-x-auto"><table><thead><tr><th>Venue</th><th>Asset</th><th>Available / inventory</th><th>Exchange held</th><th>Protected reserve</th><th>Reserve state</th></tr></thead><tbody>
 {rows.map(r=><tr key={r.venue+r.asset}><td>{r.venue}</td><td>{r.asset}</td><td className="finance-number">{r.available}</td><td className="finance-number">{format(r.held)}</td><td className="finance-number">{format(r.protected)}</td><td>{r.reserve_low===true?<span className="live-state failed">Below reserve</span>:r.reserve_low===false?<span className="live-state success">Reserve covered</span>:"—"}</td></tr>)}
 {!rows.length&&<tr><td colSpan={6} className="empty-table">No observed balance rows.</td></tr>}</tbody></table></div>;
}
function SavedBalance({result,failed,mode}:{result:LatestBalance|null;failed:boolean;mode:Mode}){
 const frame=result?.frame;
 return <><h3>{mode==="Normal"?"Normal · last observed real balance":"Dry-Run · last stored paper balance"}</h3>
 {frame?<><p className="muted">Saved {time(result?.sampled_at)} · observations from {time(frame.at)}. Stored snapshot, not live funds.</p><BalanceTable rows={frame.rows}/></>:<p className="empty-table">{failed?"Saved balance unavailable":"No balance sample saved yet."}</p>}</>;
}
export function Balances(props:Props){
 const [mode,setMode]=useState<Mode>("Dry-Run");
 const saved=usePoll<LatestBalance>("/finance/latest-balance?"+new URLSearchParams({mode}),props.request,props.expire,PANEL_REFRESH.balances);
 return <div className="grid gap-4"><Pane title="Latest saved balances"><div className="live-heading"><ModePicker mode={mode} change={setMode}/><button className="secondary" onClick={saved.refresh}>Refresh</button></div>
 <p className="muted">One stored snapshot per mode, sampled every 30 minutes from existing engine observations. No additional balance request is made.</p>
 <SavedBalance result={saved.sample?.data??null} failed={saved.failed} mode={mode}/></Pane></div>;
}
function PnlCard({result,mode}:{result:Summary|null;mode:Mode}){
 const s=result?.summary;
 return <div className="surface finance-summary"><h2>{mode==="Dry-Run"?"Dry-Run · hypothetical":"Normal · realized journal"}</h2>
 <div className="live-prices"><div><small>Recorded P&L sum</small><strong>{value(s?.pnl)}</strong><small>{s?s.pnl_known+" valued · "+s.pnl_unknown+" unvalued terminal records":"Unavailable"}</small></div>
 <div><small>UTC day {result?.day??"—"}</small><strong>{value(s?.daily_pnl)}</strong><small>{s?s.daily_pnl_known+" valued · "+s.daily_pnl_unknown+" unvalued today":"Unavailable"}</small></div></div>
 <p className="muted">{s?s.complete+" completed arbitrages":"Journal unavailable"}{s&&s.undated>0?" · "+s.undated+" terminal records lack recorded dates":""}</p>
 <p className="muted">{mode==="Dry-Run"?"Sum of recorded engine estimates, not real account profit.":"Completed trades only; recorded realized amounts are summed. Missing or estimated amounts are not counted as realized."}</p></div>;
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
 const [mode,setMode]=useState<Mode>("Dry-Run"),[route,setRoute]=useState("all"),[since,setSince]=useState(""),[until,setUntil]=useState("");
 const [cursors,setCursors]=useState<(number|null)[]>([null]),[message,setMessage]=useState(""),[exporting,setExporting]=useState(false);
 const exportingRef=useRef(false);
 const params=new URLSearchParams({mode,route,state:"COMPLETE"});if(since)params.set("since",since);if(until)params.set("until",until);
 const valid=!since||!until||since<=until;
 const cursor=cursors[cursors.length-1];const pageParams=new URLSearchParams(params);if(cursor!=null)pageParams.set("before",String(cursor));
 const path="/finance/trades?"+pageParams;
 const result=usePoll<Page>(path,props.request,props.expire,PANEL_REFRESH.trades);
 const totals=usePoll<Summary>("/finance/summary?"+new URLSearchParams({mode,completed:"true"}),props.request,props.expire,PANEL_REFRESH.trades);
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
 return <div className="grid gap-4"><div className="notice">Completed arbitrages only · refresh every hour. Realized Normal profit is separate from simulated Dry-Run results. Pending, failed and incomplete attempts remain in the execution journals and error logs.</div>
 <PnlCard result={totals.sample?.data??null} mode={mode}/><Pane title="Trade journal"><ModePicker mode={mode} change={m=>{setMode(m);changed()}}/>
 <div className="live-filter"><label>Route<select value={route} onChange={e=>{setRoute(e.target.value);changed()}}><option value="all">All routes</option><option>m.USDT</option><option>m.USDC</option><option value="USDC.e">ORBS/USDC.e</option></select></label>
 <label>From (UTC)<input type="date" value={since} onChange={e=>{setSince(e.target.value);changed()}}/></label><label>To (UTC)<input type="date" value={until} onChange={e=>{setUntil(e.target.value);changed()}}/></label></div>
 <p className="muted">Date filters use recorded start date; undated legacy records appear only without dates. Select a record for action details.</p>
 {!valid&&<p role="alert" className="error">Start date must not follow end date.</p>}
 <div className="worker-actions"><button className="secondary" disabled={cursors.length===1||exporting} onClick={()=>setCursors(x=>x.slice(0,-1))}>Newer</button><button className="secondary" disabled={!valid||result.sample?.data.next==null||exporting} onClick={()=>{const n=result.sample?.data.next;if(n!=null)setCursors(x=>[...x,n])}}>Older</button><span>Page {cursors.length}</span><button className="secondary" disabled={!valid||exporting} onClick={()=>{result.refresh();totals.refresh()}}>Refresh</button><button className="secondary" disabled={!valid||exporting} onClick={download}>{exporting?"Exporting…":"Download filtered CSV (max 500)"}</button></div>
 {message&&<p role="status">{message}</p>}
 {valid&&(result.failed?<p className="empty-table">Journal unavailable. Use Refresh.</p>:<TradeTable rows={rows}/>)}</Pane></div>;
}
export function FinanceDashboard(props:Props){
 // Parent Dashboard owns the single 3-minute refresh rhythm. All requests
 // are made once per dashboard sample (or explicit manual refresh).
 const paper=usePoll<Summary>("/finance/summary?mode=Dry-Run&completed=true",props.request,props.expire,null);
 const normal=usePoll<Summary>("/finance/summary?mode=Normal&completed=true",props.request,props.expire,null);
 const recentPaper=usePoll<Page>("/finance/trades?mode=Dry-Run&state=COMPLETE",props.request,props.expire,null);
 const recentNormal=usePoll<Page>("/finance/trades?mode=Normal&state=COMPLETE",props.request,props.expire,null);
 const dryBalance=usePoll<LatestBalance>("/finance/latest-balance?mode=Dry-Run",props.request,props.expire,null);
 const realBalance=usePoll<LatestBalance>("/finance/latest-balance?mode=Normal",props.request,props.expire,null);
 const [signals,setSignals]=useState<Signal[]>([]);
 const {request,expire}=props;
 useEffect(()=>{let active=true;const abort=new AbortController();
 async function load(){const results:Signal[]=[];
  for(const [id,name] of names){try{
    const live=await request<{health:Health[]}>("/live/"+id,{signal:abort.signal});
    const log=await request<{available:boolean;events:Signal["events"]}>("/logs/"+id+"?page=0&limit=20",{signal:abort.signal});
    results.push({id,name,health:live.health,events:log.events.slice(0,3),connected:true});
   }catch(e){if(!active)return;if(status(e)===401){expire();return}results.push({id,name,health:[],events:[],connected:false})}}
  if(active)setSignals(results)}
 void load();return()=>{active=false;abort.abort()};
 },[request,expire]);
 const events=signals.flatMap(s=>s.events.map(e=>({...e,name:s.name,key:s.id+e.id}))).sort((a,b)=>b.at-a.at).slice(0,6);
 return <div className="grid gap-4">
 <div className="finance-summary-grid"><PnlCard mode="Dry-Run" result={paper.sample?.data??null}/><PnlCard mode="Normal" result={normal.sample?.data??null}/></div>
 <Pane title="Latest saved balances"><SavedBalance mode="Normal" result={realBalance.sample?.data??null} failed={realBalance.failed}/><SavedBalance mode="Dry-Run" result={dryBalance.sample?.data??null} failed={dryBalance.failed}/></Pane>
 <Pane title="Recent completed trades"><h3>Normal</h3>{recentNormal.failed?<p>Normal journal unavailable.</p>:<TradeTable compact rows={recentNormal.sample?.data.records.slice(0,2)??[]}/>}<h3>Dry-Run</h3>{recentPaper.failed?<p>Dry-Run journal unavailable.</p>:<TradeTable compact rows={recentPaper.sample?.data.records.slice(0,2)??[]}/>}</Pane>
 <Pane title="Connection observations"><div className="overflow-x-auto"><table><thead><tr><th>Worker</th><th>Connection</th><th>Observed status</th><th>Time</th></tr></thead><tbody>{signals.map(s=>s.health.length?s.health.map(h=><tr key={s.id+h.venue}><td>{s.name}</td><td>{h.venue}</td><td>{h.status}</td><td>{time(h.at)}</td></tr>):<tr key={s.id}><td>{s.name}</td><td>—</td><td>Unavailable</td><td>—</td></tr>)}</tbody></table></div>{!signals.length&&<p className="empty-table">Waiting for connection observations.</p>}</Pane>
 <Pane title="Recent worker events"><div className="overflow-x-auto"><table><thead><tr><th>Time</th><th>Worker</th><th>Severity</th><th>Event</th></tr></thead><tbody>{events.map(e=><tr key={e.key}><td>{time(e.at)}</td><td>{e.name}</td><td>{e.level}</td><td>{e.message}</td></tr>)}</tbody></table></div>{!events.length&&<p className="empty-table">No observed recent events.</p>}</Pane></div>;
}
