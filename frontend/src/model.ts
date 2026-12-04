export interface Bar {time:string;open:number;high:number;low:number;close:number;volume:number}
export interface Pattern {id?:string;time:string;type:string;direction:string;status:string;low:number;high:number;score:number;explanation?:string|string[]|Record<string,unknown>;formed_at?:string;updated_at?:string}
export interface ScannerRow {symbol:string;company?:string;sector?:string;price:number;change_pct:number;relative_volume?:number|null;rsi?:number|null;trend?:string;pattern?:Pattern|null;score?:number|null;updated_at?:string}
export interface Ticker {bars:Bar[];analysis:{indicators:Record<string,unknown>;trend?:string;patterns:Pattern[];structure?:unknown[]}; data_mode?:string;source?:string}
export interface Equity {time:string;equity:number;benchmark?:number}
export interface Backtest {metrics:Record<string,unknown>;equity_curve:Equity[];trades?:Record<string,unknown>[];assumptions?:unknown;benchmark?:unknown}
export const patternLabels:Record<string,string>={order_block:'Order block',liquidity_sweep:'Liquidity sweep',fair_value_gap:'Fair value gap',liquidity_zone:'Liquidity zone'}
export const cash=(v:unknown)=> typeof v==='number' && Number.isFinite(v)?new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:2}).format(v):'—'
export const signed=(v:unknown,digits=2)=>typeof v==='number' && Number.isFinite(v)?`${v>0?'+':''}${v.toFixed(digits)}%`:'—'
export const finite=(v:unknown,digits=1)=>typeof v==='number' && Number.isFinite(v)?v.toFixed(digits):'—'
export const humanize=(v:string)=>v.replaceAll('_',' ').replace(/^[a-z]/,x=>x.toUpperCase())
export const timeLabel=(v:string,short=false)=>{
  const d=new Date(v)
  return Number.isNaN(+d)?'—':new Intl.DateTimeFormat('en-US',short?{month:'short',day:'numeric',timeZone:'UTC'}:{month:'short',day:'numeric',year:'numeric',hour:'2-digit',minute:'2-digit',hour12:false,timeZone:'UTC'}).format(d)
}
export function filterRows(rows:ScannerRow[], filters:{query:string;sector:string;pattern:string;minScore:number;key:'symbol'|'price'|'change_pct'|'score'|'rsi'|'relative_volume';descending:boolean}) {
  const q=filters.query.trim().toLowerCase()
  return rows.filter(r=>(!q||[r.symbol,r.company,r.sector].some(v=>v?.toLowerCase().includes(q)))&&(!filters.sector||filters.sector===r.sector)&&(!filters.pattern||filters.pattern===r.pattern?.type)&&(!filters.minScore||(r.score??r.pattern?.score??-Infinity)>=filters.minScore)).sort((a,b)=>{
    const get=(x:ScannerRow)=>filters.key==='score'?(x.score??x.pattern?.score):x[filters.key]
    const present=(v:string|number|null|undefined)=>typeof v==='number'&&!Number.isFinite(v)?null:v
    const x=present(get(a)),y=present(get(b))
    if(x==null||y==null) return x==null?(y==null?a.symbol.localeCompare(b.symbol):1):-1
    return (typeof x==='number'&&typeof y==='number'?x-y:String(x).localeCompare(String(y)))*(filters.descending?-1:1)||a.symbol.localeCompare(b.symbol)
  })
}
export function windowBars<T>(values:T[],count:number,offset:number):T[]{
  const end=Math.max(Math.min(count,values.length),values.length-Math.max(0,offset))
  return values.slice(Math.max(0,end-count),end)
}
export async function api<T>(path:string,signal?:AbortSignal,body?:unknown):Promise<T>{
  const response=await fetch((import.meta.env.VITE_API_BASE||'')+path,{signal, ...(body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})})
  if(!response.ok){
    const detail=await response.json().catch(()=>null)
    const message=typeof detail?.detail==='string'?detail.detail:Array.isArray(detail?.detail)?detail.detail.map((v:{msg?:string})=>v.msg).filter(Boolean).join('; '):null
    throw new Error(message||`The server returned HTTP ${response.status}.`)
  }
  return response.json() as Promise<T>
}
