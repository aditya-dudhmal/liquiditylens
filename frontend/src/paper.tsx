import {useEffect,useState,type FormEvent} from 'react'
import {ArrowRight,BookOpen,Wallet} from 'lucide-react'
import {cash,timeLabel,type ScannerRow} from './model'

const tokenKey='liquiditylens.virtual-portfolio'
type Position={symbol:string;quantity:number;basis:number;marked_value:number;unrealized_pnl:number}
type Entry={id:number;symbol:string;side:string;quantity:number;fill_price:number;notional:number;fees:number;data_time:string;note:string;realized_pnl:number}
type Portfolio={cash:number;equity:number;realized_pnl:number;opening_cash:number;step:number;max_step?:number;simulation_date:string;positions:Position[];journal:Entry[]}
class PaperError extends Error {constructor(message:string, readonly status:number){super(message)}}
async function request<T>(path:string,token:string,method='GET',body?:unknown){
  const r=await fetch(`${import.meta.env.VITE_API_BASE||''}/api/paper/${path}`,{method,headers:{...(token?{Authorization:`Bearer ${token}`}:{}),...(body===undefined?{}:{'Content-Type':'application/json'})},...(body===undefined?{}:{body:JSON.stringify(body)})})
  if(!r.ok){const error=await r.json().catch(()=>null);throw new PaperError(typeof error?.detail==='string'?error.detail:`Portfolio request failed (HTTP ${r.status}).`,r.status)}
  return r.json() as Promise<T>
}
function tokens(action:'get'|'set',token=''){
  try{if(action==='get')return sessionStorage.getItem(tokenKey)||'';if(token)sessionStorage.setItem(tokenKey,token);else sessionStorage.removeItem(tokenKey)}catch{/* A blocked storage policy does not prevent in-memory simulation. */}
  return ''
}
const color=(n:number)=>n>0?'positive':n<0?'negative':''
export function PaperWorkspace({rows,symbol,journalOnly=false}:{rows:ScannerRow[];symbol:string;journalOnly?:boolean}){
  const [token,setToken]=useState(()=>tokens('get')),[portfolio,setPortfolio]=useState<Portfolio|null>(null)
  const [cashStart,setCashStart]=useState('10000'),[selected,setSelected]=useState(symbol),[side,setSide]=useState('buy'),[qty,setQty]=useState('1')
  const [editing,setEditing]=useState<number|null>(null),[note,setNote]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('')
  useEffect(()=>{
    if(!token)return
    let active=true
    request<Portfolio>('account',token).then(data=>{if(active)setPortfolio(data)}).catch(e=>{if(!active)return;if(e instanceof PaperError&&[401,404].includes(e.status)){tokens('set');setPortfolio(null);setToken('');setError('Your previous simulation is no longer available. Start a new virtual portfolio.')}else setError((e as Error).message)})
    return ()=>{active=false}
  },[token])
  useEffect(()=>{setSelected(symbol)},[symbol])
  async function perform(action:()=>Promise<void>){
    setBusy(true);setError('')
    try{await action();return true}
    catch(e){setError(e instanceof Error?e.message:'The simulation request failed.');return false}
    finally{setBusy(false)}
  }
  async function create(e:FormEvent){
    e.preventDefault();await perform(async()=>{const p=await request<{token:string}>('account','','POST',{initial_cash:Number(cashStart)});tokens('set',p.token);setToken(p.token)})
  }
  function mutate(path:string,body:unknown,method='POST'){
    return perform(async()=>{await request(path,token,method,body);setPortfolio(await request<Portfolio>('account',token))})
  }
  return <div className="stack">
    {error&&<div className="paper-alert" role="alert">{error}</div>}
    {!token&&<section className="panel"><div className="panel-head"><div><h2>Start a virtual portfolio</h2><p>Practice with synthetic daily bars, not real money.</p></div><div className="metric-icon"><Wallet size={18}/></div></div><form className="sim-form paper-start" onSubmit={create}><div className="field-grid"><label>Starting virtual cash ($)<input type="number" required min="100" max="10000000" step="100" value={cashStart} onChange={e=>setCashStart(e.target.value)}/></label></div><button className="button primary" type="submit" disabled={busy}>{busy?'Creating…':'Start simulation'}</button><p className="form-note">This browser tab holds the session. The portfolio may reset if the hosting instance restarts.</p></form></section>}
    {token&&!portfolio&&!error&&<div className="empty">Loading virtual portfolio…</div>}
    {token&&!portfolio&&error&&<button className="button secondary" onClick={()=>{tokens('set');setToken('');setError('')}}>Clear saved session</button>}
    {portfolio&&<>
      <section className="panel"><div className="panel-head"><div><h2>Portfolio summary</h2><p>Synthetic bar {portfolio.step+1} of {(portfolio.max_step??59)+1} · {timeLabel(portfolio.simulation_date,true)}</p></div>{!journalOnly&&<button className="button primary" disabled={busy||portfolio.step>=(portfolio.max_step??59)} onClick={()=>void mutate('advance',{bars:1})}>Next bar <ArrowRight size={14}/></button>}</div><div className="indicator-grid"><div><span>Starting cash</span><strong className="mono">{cash(portfolio.opening_cash)}</strong></div><div><span>Cash balance</span><strong className="mono">{cash(portfolio.cash)}</strong></div><div><span>Marked equity</span><strong className="mono">{cash(portfolio.equity)}</strong></div><div><span>Realized P&amp;L</span><strong className={`mono ${color(portfolio.realized_pnl)}`}>{cash(portfolio.realized_pnl)}</strong></div></div></section>
      {!journalOnly&&<div className="two-col equal">
        <section className="panel"><div className="panel-head"><div><h2>Simulated order</h2><p>Fills use the current synthetic closing price.</p></div></div><form className="sim-form" onSubmit={e=>{e.preventDefault();void mutate('order',{symbol:selected,side,quantity:Number(qty)})}}><div className="field-grid"><label>Symbol<select value={selected} onChange={e=>setSelected(e.target.value)}>{(rows.length?rows.map(r=>r.symbol):[symbol]).sort().map(s=><option key={s}>{s}</option>)}</select></label><label>Side<select value={side} onChange={e=>setSide(e.target.value)}><option value="buy">Buy</option><option value="sell">Sell</option></select></label><label>Shares<input type="number" min="1" max="1000000" step="1" required value={qty} onChange={e=>setQty(e.target.value)}/></label></div><button className="button primary run" disabled={busy}>Record virtual {side}</button></form></section>
        <section className="panel"><div className="panel-head"><div><h2>Open positions</h2><p>Marked against the current simulation bar.</p></div></div>{portfolio.positions.length?<div className="table-wrap"><table><thead><tr><th>Symbol</th><th>Shares</th><th>Cost basis</th><th>Marked value</th><th>Unrealized</th></tr></thead><tbody>{portfolio.positions.map(p=><tr key={p.symbol}><td><b>{p.symbol}</b></td><td className="mono">{p.quantity}</td><td className="mono">{cash(p.basis)}</td><td className="mono">{cash(p.marked_value)}</td><td className={`mono ${color(p.unrealized_pnl)}`}>{cash(p.unrealized_pnl)}</td></tr>)}</tbody></table></div>:<div className="empty">No open positions.</div>}</section>
      </div>}
      <section className="panel"><div className="panel-head"><div><h2>Trading journal</h2><p>Record observations about your virtual fills.</p></div><div className="metric-icon"><BookOpen size={18}/></div></div>{portfolio.journal.length?<div className="journal-list">{portfolio.journal.map(j=><article className="journal-entry" key={j.id}><div><strong>{j.symbol}</strong><span className="chip">{j.side.toUpperCase()}</span><span className="mono">{j.quantity} × {cash(j.fill_price)}</span><small>{timeLabel(j.data_time,true)}</small></div>{editing===j.id?<form onSubmit={e=>{e.preventDefault();void mutate(`journal/${j.id}`,{note},'PATCH').then(ok=>{if(ok)setEditing(null)})}}><label className="sr" htmlFor={`note-${j.id}`}>Note for order {j.id}</label><textarea id={`note-${j.id}`} maxLength={2000} value={note} onChange={e=>setNote(e.target.value)}/><div><button className="button primary" disabled={busy}>Save note</button><button type="button" className="button secondary" onClick={()=>setEditing(null)}>Cancel</button></div></form>:<div className="journal-note"><p>{j.note||'No note yet.'}</p><button className="button secondary" onClick={()=>{setEditing(j.id);setNote(j.note||'')}}>{j.note?'Edit note':'Add note'}</button></div>}</article>)}</div>:<div className="empty">No fills to review yet.</div>}</section>
    </>}
  </div>
}
