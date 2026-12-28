import {useEffect, useState} from "react";

type Scalar=string|number|boolean|null;
type Values=Record<string,Scalar>;
type Field={key:string;label:string;kind:string;unit:string;inherit:boolean;editable:boolean;group:string;
  min?:number;max?:number;choices?:string[]};
type Version={version:string;saved_at:number};
type View={scope:string;values:Values;effective:Values;source:string;revision:string;version:string;
  fixed:Record<string,string|number>;history:Version[];history_count:number;history_page:number;effective_version:string;writable:boolean;reason:string;fields:Field[]};
type Result={result:string;config:View|null;version:Values|null};
type Requester=<T>(path:string,init?:RequestInit)=>Promise<T>;
type Confirmation={action:"save"|"restore"|"backup";values?:Values;version?:string};
const scopes=[
  ["general","General defaults","Shared settings"],
  ["metis_netswap","NetSwap","Metis"],
  ["cronos_mmfinance_v2","MMFinance","Cronos"],
  ["polygon_quickswap_v2","QuickSwap","Polygon"],
  ["celo_ubeswap_v2","Ubeswap","Celo"],
] as const;
function labelValue(v:Scalar|undefined) {
  return v===null?"Inherit":v===undefined?"—":typeof v==="boolean"?(v?"Enabled":"Disabled"):String(v);
}
function formatDate(sec:number){return new Date(sec*1000).toLocaleString();}
function differences(view:View,values:Values) {
  return view.fields.filter(f=>values[f.key]!==view.values[f.key]);
}

export function Configuration({request,csrf,expire}:{request:Requester;csrf:string;expire:()=>void}) {
  const [scope,setScope]=useState<string>("general");
  const [view,setView]=useState<View|null>(null);
  const [draft,setDraft]=useState<Values>({});
  const [loading,setLoading]=useState(true);
  const [notice,setNotice]=useState("");
  const [error,setError]=useState("");
  const [confirm,setConfirm]=useState<Confirmation|null>(null);
  const [preview,setPreview]=useState<{version:string;values:Values}|null>(null);
  const [reload,setReload]=useState(0);
  const [mutating,setMutating]=useState(false);
  const dirty=!!view&&differences(view,draft).length>0;
  const disabled=loading||mutating||!!confirm;
  function failed(e:unknown,operation=false) {
    const status=(e as {status?:number})?.status;
    if(status===401){expire();return;}
    setError(status===422?"Invalid values. Check field types, decimal precision and route settings.":
      status===409?"Configuration changed or a worker is not safely stopped. Reload and review before retrying.":
      operation?"Outcome not verified. Reload the current configuration before making another change.":
      "Configuration unavailable. Check the restricted control channel.");
  }
  useEffect(()=>{
    let live=true;
    setLoading(true);setError("");setView(null);setDraft({});setPreview(null);setConfirm(null);
    request<Result>("/configuration/"+scope).then(r=>{
      if(!live)return;
      if(!r.config)throw Error("Unavailable");
      setView(r.config);setDraft(r.config.values);
    }).catch(e=>{if(live)failed(e);}).finally(()=>{if(live)setLoading(false);});
    return ()=>{live=false;};
  },[scope,reload,request,expire]);
  function selectScope(next:string) {
    if(next===scope||disabled)return;
    if(dirty&&!window.confirm("Discard unsaved configuration changes?"))return;
    setNotice("");setError("");setScope(next);
  }
  function change(f:Field,v:Scalar){
    setDraft(old=>{
      const changed={...old,[f.key]:v};
      if(f.key==="usdc_present"&&!v)Object.assign(changed,{usdc_enabled:false,usdc_amount:"50",usdc_profit_threshold:"0.15"});
      return changed;
    });
  }
  async function historyPage(page:number){
    if(!view||disabled)return;
    setLoading(true);setError("");setPreview(null);
    try{
      const r=await request<Result>("/configuration/"+scope+"?page="+page);
      if(!r.config||r.config.revision!==view.revision){setError("Current settings changed. Reload to review.");setView(null);return;}
      setView(r.config);
    }catch(e){failed(e);}finally{setLoading(false);}
  }
  async function versionDetail(version:string){
    setLoading(true);setError("");setPreview(null);
    try {
      const r=await request<Result>("/configuration/"+scope+"/versions/"+version);
      if(!r.version||!r.config)throw Error("Unavailable");
      // Stale live view requires refreshing before restore.
      if(r.config.revision!==view?.revision){setError("Current settings changed. Reload before restoring.");setView(null);return;}
      setPreview({version,values:r.version});
    }catch(e){failed(e);}finally{setLoading(false);}
  }
  async function commit(){
    if(!view||!confirm||mutating)return;
    const {action,values,version}=confirm;
    setConfirm(null);setMutating(true);setError("");setNotice("");
    try {
      const r=await request<Result>("/configuration/"+scope+"/"+action,{
        method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":csrf},
        body:JSON.stringify({expected:view.revision,...(action==="save"?{values}:action==="restore"?{version}:{})})
      });
      if(!r.config||r.result!=="success")throw Error("Unverified");
      setView(r.config);if(action!=="backup")setDraft(r.config.values);setPreview(null);
      setNotice(action==="backup"?"Backup verified. Saved settings are unchanged.":action==="restore"?
        "Previous settings restored and verified. Start the worker explicitly to apply.":"Configuration saved and verified. Start the worker explicitly to apply.");
    }catch(e){
      failed(e,true);
      // Do not keep actionable stale data after any uncertain mutation.
      if((e as {status?:number})?.status!==422){setView(null);setDraft({});setPreview(null);}
    }finally{setMutating(false);}
  }
  const changes=view?differences(view,draft):[];
  return <div className="config-layout">
    <nav className="config-scopes" aria-label="Configuration scopes">{scopes.map(([id,name,detail])=>
      <button key={id} type="button" className={"config-scope "+(scope===id?"config-selected":"")} aria-pressed={scope===id}
        disabled={disabled&&scope!==id} onClick={()=>selectScope(id)}><strong>{name}</strong><small>{detail}</small></button>)}</nav>
    <div className="config-body">
      <section className="surface config-section">
        <div className="config-header"><div><h2>{scopes.find(s=>s[0]===scope)?.[1]} configuration</h2>
          <p className="muted">{scope==="general"?"Shared KuCoin price validity, execution group selection, and inherited peer timing. Save while services are safely stopped.":"Saved operational settings. No order or service start is sent by this panel."}</p></div>
          <button className="secondary" disabled={disabled} onClick={()=>{if(!dirty||window.confirm("Discard unsaved changes?")){setNotice("");setReload(n=>n+1);}}}>Reload</button></div>
        {scope==="general"&&draft.shared_execution===true&&<p className="notice">NetSwap and QuickSwap share one service and KuCoin account. Group lifecycle controls affect both; route switches remain independent. Normal remains outside the Dry-Run trial and requires explicit local approval, protected credentials and operational safety checks.</p>}
        {scope==="polygon_quickswap_v2"&&<p className="muted">Shared execution uses fixed ORBS/USDC.e (10,000 ORBS). Configure minimum profit, POL fee cap and protected POL reserve before starting. The owner-fixed network expense in profit calculations is 0.004471 USDT per attempted swap.</p>}
        {notice&&<p role="status" className="notice">{notice}</p>}
        {error&&<p role="alert" className="error">{error}</p>}
        {loading&&!view&&<p className="muted">Loading configuration…</p>}
        {!view&&!loading&&!error&&<p className="muted">No configuration observation.</p>}
        {view&&<>
          <div className="config-meta"><div><span className="muted">Source</span><strong>{view.source==="service.json"?"Managed service.json":view.source==="defaults"?"Built-in defaults":"Saved profile"}</strong></div>
            <div><span className="muted">Saved version</span><code>{view.version.slice(0,12)}</code></div>
            <div><span className="muted">Resolved next-start version</span><code>{view.effective_version.slice(0,12)}</code></div>
            <div><span className="muted">Editing</span><strong className={view.writable?"good":"muted"}>{view.writable?"Stopped · editable":"Stop required"}</strong></div></div>
          {!view.writable&&<p className="notice">Safely stop affected workers and clear reboot intent before saving or restoring. Reading and backing up remain available.</p>}
          <p className="muted config-help">Effective values below are resolved for the next start, not a claim about a running instance.</p>
          <form onSubmit={e=>{e.preventDefault();if(!disabled&&view.writable&&dirty)setConfirm({action:"save",values:{...draft}});}}>
            {Array.from(new Set(view.fields.map(f=>f.group))).map(group=><fieldset className="config-fieldset" key={group}><legend>{group}</legend>
              <div className="config-grid">{view.fields.filter(f=>f.group===group).map(f=>{
                const v=draft[f.key];const inherited=v===null;const routeDisabled=scope==="metis_netswap"&&f.key.startsWith("usdc_")&&f.key!=="usdc_present"&&!draft.usdc_present;
                const locked=disabled||!view.writable||!f.editable||!!routeDisabled;
                const baseId="setting-"+f.key;
                return <div className="config-field" key={f.key}>
                  <label htmlFor={baseId}>{f.label}{f.unit&&<small className="muted"> ({f.unit})</small>}</label>
                  {f.inherit&&<label className="inherit-check"><input aria-label={"Inherit "+f.label} type="checkbox" checked={inherited}
                    disabled={locked} onChange={e=>change(f,e.target.checked?null:view.effective[f.key]!)}/>Inherit general</label>}
                  {f.kind==="boolean"||f.kind==="choice"?<select id={baseId} disabled={locked||inherited} value={labelValue(inherited?view.effective[f.key]:v)}
                    onChange={e=>change(f,f.kind==="boolean"?e.target.value==="Enabled":e.target.value)}>
                    {(f.kind==="boolean"?["Enabled","Disabled"]:f.choices??[]).map(option=><option key={option}>{option}</option>)}</select>:
                    <input id={baseId} disabled={locked||inherited} type={f.kind==="integer"?"number":"text"}
                      inputMode={f.kind==="decimal"?"decimal":f.kind==="integer"?"numeric":"text"}
                      required min={f.min} max={f.max} step={f.kind==="integer"?1:undefined}
                      maxLength={f.kind==="address"?42:f.kind==="symbol"?20:76}
                      value={String((inherited?view.effective[f.key]:v)??"")}
                      onChange={e=>change(f,f.kind==="integer"?(e.target.value===""?"":Number(e.target.value)):e.target.value)}/>}
                  <small className="muted">{!f.editable?"Policy locked · ":routeDisabled?"Route not configured · ":""}Effective: {labelValue(view.effective[f.key])}</small>
                </div>;
              })}</div></fieldset>)}
            <div className="config-actions"><button type="submit" className="primary" disabled={disabled||!view.writable||!dirty}>Review changes ({changes.length})</button>
              <button type="button" className="secondary" disabled={disabled||!dirty} onClick={()=>setDraft(view.values)}>Discard changes</button>
              <button type="button" className="secondary" disabled={disabled} onClick={()=>setConfirm({action:"backup"})}>Back up saved settings</button></div>
          </form>
        </>}
      </section>
      {view&&<section className="surface config-section"><h2>Version history</h2>
        <p className="muted config-help">Previous public settings are archived before every change. Backups exclude credentials and balances.</p>
        <div className="overflow-x-auto"><table><thead><tr><th>Version</th><th>Archived</th><th>Action</th></tr></thead><tbody>
          {view.history.map(v=><tr key={v.version}><td><code>{v.version.slice(0,12)}</code>{v.version===view.version&&<small className="block muted">Current</small>}</td><td>{formatDate(v.saved_at)}</td>
            <td><button className="secondary" disabled={disabled} onClick={()=>versionDetail(v.version)}>Preview</button></td></tr>)}
          {!view.history.length&&<tr><td colSpan={3} className="empty-table">No archived versions yet</td></tr>}</tbody></table></div>
        {view.history_count>20&&<div className="config-actions">
          <button className="secondary" disabled={disabled||view.history_page===0} onClick={()=>historyPage(view.history_page-1)}>Newer</button>
          <span className="muted">{view.history_page+1} / {Math.ceil(view.history_count/20)} pages</span>
          <button className="secondary" disabled={disabled||(view.history_page+1)*20>=view.history_count} onClick={()=>historyPage(view.history_page+1)}>Older</button>
        </div>}
        {preview&&<div className="confirm-box"><h2>Compare {preview.version.slice(0,12)} with saved settings</h2><Diff view={view} values={preview.values}/>
          {preview.values.mode!==view.values.mode&&<p className="notice">Mode changes cannot be restored from a backup.</p>}
          <div className="config-actions"><button className="secondary" onClick={()=>setPreview(null)}>Close preview</button>
            <button className="primary" disabled={disabled||!view.writable||preview.values.mode!==view.values.mode||!differences(view,preview.values).length}
              onClick={()=>setConfirm({action:"restore",version:preview.version,values:preview.values})}>Review restore</button></div></div>}
      </section>}
      <section className="surface config-section"><h2>Protected settings</h2>
        {view&&Object.keys(view.fixed).length>0&&<div className="overflow-x-auto"><table><thead><tr><th>Fixed adapter setting</th><th>Value</th></tr></thead><tbody>
          {Object.entries(view.fixed).map(([key,value])=><tr key={key}><td>{key.replaceAll("_"," ")}</td><td><code>{value}</code></td></tr>)}</tbody></table>
          <p className="muted config-help">Source: pinned adapter code. NetSwap default pair is not an observation of any local deployment manifest.</p></div>}
        <dl className="details"><dt>Network and deployment identity</dt><dd>Chain ID, Router, Factory, code hashes and protocol constants are pinned to each adapter. Peer token and pool addresses above may be changed while stopped.</dd>
          <dt>RPC endpoints and credentials</dt><dd>Private RPC URLs, exchange keys, signing keys and Telegram credentials remain managed through local protected workflows. Not downloaded or included in backups.</dd>
          <dt>Execution and recovery</dt><dd>Normal activation, approval markers, journal paths, OS permissions and service safety policies are not ordinary editable fields.</dd>
          <dt>Other panels</dt><dd>Balances, connection management, notification, monitoring, deployment backup and security settings are integrated in later phases.</dd></dl></section>
    </div>
    {confirm&&view&&<div className="config-modal-backdrop"><section className="surface config-modal" role="alertdialog" aria-modal="true" aria-label="Confirm configuration change">
      <h2>{confirm.action==="save"?"Save configuration?":confirm.action==="restore"?"Restore archived settings?":"Back up saved settings?"}</h2>
      <p className="muted config-help">{confirm.action==="backup"?"Archive the current saved version, not unsaved form edits.": "The current settings are backed up first. No worker starts automatically. State and revision are verified again."}</p>
      {confirm.values&&<Diff view={view} values={confirm.values}/>}
      <div className="config-actions"><button className="secondary" onClick={()=>setConfirm(null)}>Cancel</button><button className="primary" onClick={commit}>Confirm {confirm.action}</button></div>
    </section></div>}
  </div>;
}

function Diff({view,values}:{view:View;values:Values}) {
  const changes=differences(view,values);
  return changes.length?<div className="overflow-x-auto"><table><thead><tr><th>Setting</th><th>Saved</th><th>Selected</th></tr></thead><tbody>
    {changes.map(f=><tr key={f.key}><td>{f.label}</td><td>{labelValue(view.values[f.key])}</td><td>{labelValue(values[f.key])}</td></tr>)}</tbody></table></div>:<p className="muted">No differences from saved settings.</p>;
}
