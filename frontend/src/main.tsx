import { StrictMode,useEffect,useMemo,useState,type FormEvent,type ReactNode } from 'react'
import {createRoot} from 'react-dom/client'
import { Activity,BookOpen,Wallet,ArrowDown,ArrowDownRight,ArrowRight,ArrowUpRight,BarChart3,ChartCandlestick,ChevronDown,CircleHelp,Database,Download,FlaskConical,Grid2X2,Layers3,ListFilter,Menu,Radio,Search,ScanLine,ShieldCheck,SlidersHorizontal,TrendingUp } from 'lucide-react'
import { CandleChart,EquityChart } from './charts'
import {api,cash,filterRows,finite,humanize,patternLabels,signed,timeLabel,type Backtest,type Pattern,type ScannerRow,type Ticker} from './model'
import {PaperWorkspace} from './paper'
import './style.css'
const nav=[
  {id:'overview',label:'Market Overview',icon:Grid2X2},
  {id:'scanner',label:'Market Scanner',icon:ScanLine},
  {id:'charts',label:'Charting',icon:ChartCandlestick},
  {id:'heatmap',label:'Sector Heatmap',icon:Layers3},
  {id:'signals',label:'Signal Explorer',icon:Radio},
  {id:'analytics',label:'Data Analytics',icon:BarChart3},
  {id:'backtest',label:'Backtesting Lab',icon:FlaskConical},
  {id:'paper',label:'Paper Portfolio',icon:Wallet},
  {id:'journal',label:'Trading Journal',icon:BookOpen},
  {id:'system',label:'System Status',icon:Database},
] as const
type Page=typeof nav[number]['id']
type WireRow=Omit<ScannerRow,'change_pct'|'pattern'>&{change:number|null;pattern:string|Pattern|null;order_block_status?:string;change_pct?:number;direction?:string}
type Scan={rows:WireRow[];data_mode:string;timeframe:string;updated_at?:string}
type Report={sectors:{sector:string;symbols:number;change:number|null;observations:number}[];correlation:{symbols:string[];matrix:(number|null)[][]};volatility:{symbol:string;volatility:number|null;rolling_average:number|null;returns:number}[];quality:Record<string,unknown>;summary?:unknown;data_mode:string}
type SimResult=Backtest&{train?:Record<string,unknown>;test?:Record<string,unknown>;data_mode?:string}
const frames=[['1D','1D'],['1H','1H'],['15Min','15m']]
const initialPage=():Page=>{
  const k=location.hash.slice(1)
  return nav.some(n=>n.id===k)?k as Page:'overview'
}
const normalize=(row:WireRow):ScannerRow=>({...row,change_pct:row.change_pct??row.change??Number.NaN,pattern:typeof row.pattern==='string'?({type:row.pattern,direction:row.direction??row.trend??'',status:row.order_block_status??'',score:row.score??0,time:row.updated_at??'',low:0,high:0}):row.pattern})
const tone=(v:number|null|undefined)=>typeof v==='number'?(v>0?'positive':v<0?'negative':''):''
const fmtDate=(v:unknown)=>typeof v==='string'?`${timeLabel(v)} UTC`:'—'
const nicePattern=(p:string)=>patternLabels[p]||humanize(p)
function explanation(value:Pattern['explanation']):string {
  if(typeof value==='string')return value
  if(Array.isArray(value))return value.join(' ')
  if(value&&typeof value==='object')return Object.entries(value).map(([k,v])=>`${humanize(k)}: ${typeof v==='object'?JSON.stringify(v):v}`).join(' · ')
  return 'Pattern details are unavailable.'
}
function Brand(){return <div className="brand"><div className="brandmark"><Activity size={24} strokeWidth={2.6}/></div><div><strong>Liquidity<span>Lens</span></strong><small>RESEARCH TERMINAL</small></div></div>}
function Panel({title,subtitle,action,children,className=''}:{title:string;subtitle?:string;action?:ReactNode;children:ReactNode;className?:string}){return <section className={`panel ${className}`}><div className="panel-head"><div><h2>{title}</h2>{subtitle&&<p>{subtitle}</p>}</div>{action}</div>{children}</section>}
function Load({loading,error,retry,children}:{loading:boolean;error:string|null;retry?:()=>void;children:ReactNode}){if(error)return <div className="empty" role="alert">{error}{retry&&<button className="button secondary" onClick={retry}>Retry</button>}</div>;if(loading)return <div className="empty" role="status"><div className="spinner"/>Loading data…</div>;return <>{children}</>}
function useRequest<T>(path:string|null){
  const [state,set]=useState<{data:T|null;error:string|null;path:string|null}>({path:null,data:null,error:null})
  const [refresh,update]=useState(0)
  useEffect(()=>{if(!path)return;const c=new AbortController();set({path,data:null,error:null});api<T>(path,c.signal).then(data=>{if(!c.signal.aborted)set({path,data,error:null})}).catch((error:Error)=>{if(!c.signal.aborted)set({path,data:null,error:error.message})});return ()=>c.abort()},[path,refresh])
  return {data:state.path===path?state.data:null,error:state.path===path?state.error:null,loading:!!path&&(state.path!==path||(!state.data&&!state.error)),retry:()=>update(i=>i+1)}
}
function Metric({label,value,sub,icon,variant}:{label:string;value:ReactNode;sub:string;icon:ReactNode;variant?:string}){
  return <section className="metric"><div className="metric-top"><span>{label}</span><span className="metric-icon">{icon}</span></div><strong className={variant??''}>{value}</strong><small>{sub}</small></section>
}
function Scanner({rows,showFilters,select,loading,error,retry,viewAll,framesControl}:{rows:ScannerRow[];showFilters:boolean;select:(s:string)=>void;loading:boolean;error:string|null;retry:()=>void;viewAll?:()=>void;framesControl:ReactNode}){
  const [query,setQuery]=useState(''),[sector,setSector]=useState(''),[pattern,setPattern]=useState(''),[min,setMin]=useState(0),[key,setKey]=useState<'symbol'|'price'|'change_pct'|'score'|'rsi'|'relative_volume'>('change_pct'),[descending,setDescending]=useState(true)
  const listed=useMemo(()=>filterRows(rows,{query,sector,pattern,minScore:min,key,descending}),[rows,query,sector,pattern,min,key,descending])
  const sectorOptions=useMemo(()=>[...new Set(rows.map(r=>r.sector).filter((s):s is string=>!!s))].sort(),[rows])
  const cols=[['symbol','Symbol'],['price','Price'],['change_pct','Change'],['relative_volume','Rel. vol'],['rsi','RSI'],['score','Score']] as const
  const heads=(n:typeof cols[number])=><th key={n[0]} scope="col" aria-sort={key===n[0]?(descending?'descending':'ascending'):'none'}><button onClick={()=>{setDescending(key===n[0]?!descending:n[0]!=='symbol');setKey(n[0])}}>{n[1]}{key===n[0]&&<ArrowDown size={12} className={descending?'':'flip'}/>}</button></th>
  return <Panel title="Market Scanner" subtitle="Compare symbols using price action and volume." action={viewAll?<button className="button secondary" onClick={viewAll}>Open scanner <ArrowRight size={14}/></button>:framesControl}>
    {showFilters&&<div className="filters">
      <label className="searchbox"><Search size={16}/><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search ticker, company, or sector" aria-label="Search market symbols"/></label>
      <label className="select"><span className="sr">Sector</span><select value={sector} onChange={e=>setSector(e.target.value)}><option value="">All sectors</option>{sectorOptions.map(s=><option key={s}>{s}</option>)}</select><ChevronDown size={14}/></label>
      <label className="select"><span className="sr">Pattern</span><select value={pattern} onChange={e=>setPattern(e.target.value)}><option value="">All patterns</option>{Object.entries(patternLabels).map(([v,n])=><option key={v} value={v}>{n}</option>)}</select><ChevronDown size={14}/></label>
      <label className="select"><span className="sr">Minimum score</span><select value={min} onChange={e=>setMin(Number(e.target.value))}><option value={0}>Any score</option><option value={50}>Score ≥ 50</option><option value={70}>Score ≥ 70</option><option value={80}>Score ≥ 80</option></select><ChevronDown size={14}/></label>
      <span className="count"><ListFilter size={15}/>{listed.length} {listed.length===1?'result':'results'}</span>
    </div>}
    <Load loading={loading} error={error} retry={retry}>
      {!listed.length?<div className="empty">No symbols match your filters.</div>:<div className="table-wrap"><table><thead><tr>{heads(cols[0])}<th scope="col">Sector</th>{cols.slice(1,5).map(heads)}<th scope="col">Trend</th><th scope="col">Latest pattern</th><th scope="col">Block status</th>{heads(cols[5])}<th scope="col">Updated (UTC)</th></tr></thead>
      <tbody>{listed.slice(0,showFilters?undefined:8).map(row=><tr key={row.symbol}><td><button className="ticker-btn" onClick={()=>select(row.symbol)}>{row.symbol}<ArrowUpRight size={12}/></button><small>{row.company||''}</small></td><td>{row.sector||'—'}</td><td className="mono">{cash(row.price)}</td><td className={`mono ${tone(row.change_pct)}`}>{signed(row.change_pct)}</td><td className="mono">{row.relative_volume==null?'—':`${finite(row.relative_volume,2)}×`}</td><td className="mono">{finite(row.rsi)}</td><td><span className={`chip ${row.trend==='bullish'?'green':row.trend==='bearish'?'red':''}`}>{row.trend?humanize(row.trend):'—'}</span></td><td>{row.pattern?.type?nicePattern(row.pattern.type):'—'}</td><td>{row.pattern?.status?humanize(row.pattern.status):'—'}</td><td><b className="score mono">{row.score??row.pattern?.score??'—'}</b></td><td className="small">{row.updated_at?timeLabel(row.updated_at):'—'}</td></tr>)}</tbody></table></div>}
    </Load>
  </Panel>
}
function QuoteBar({rows,select}:{rows:ScannerRow[];select:(s:string)=>void}){
  const symbols=['SPY','QQQ','AAPL','NVDA','MSFT','TSLA']
  return <div className="quote-bar" aria-label="Market snapshot">{symbols.map(s=>{const r=rows.find(r=>r.symbol===s);return <button key={s} onClick={()=>select(s)}><strong>{s}</strong><span className="mono">{cash(r?.price)}</span><span className={`mono ${tone(r?.change_pct)}`}>{signed(r?.change_pct)}</span></button>})}</div>
}
function PatternList({patterns,compact=false}:{patterns:Pattern[];compact?:boolean}){
  const [selected,select]=useState<string|null>(null)
  if(!patterns.length)return <div className="empty">No matching patterns were detected in this window.</div>
  return <div className="patterns">{[...patterns].reverse().slice(0,compact?5:40).map((p,i)=>{const k=p.id??`${p.type}-${p.time}-${i}`,active=selected===k;return <article key={k} className="pattern"><button className="pattern-button" aria-expanded={active} onClick={()=>select(active?null:k)}><div className={`pattern-icon ${p.direction==='bullish'?'positive':'negative'}`}>{p.direction==='bullish'?<ArrowUpRight size={17}/>:<ArrowDownRight size={17}/>}</div><div><b>{nicePattern(p.type)}</b><small>{humanize(p.direction)} · {humanize(p.status)} · {timeLabel(p.time,true)}</small></div><strong className="score mono">{p.score}<small>/100</small></strong><ChevronDown size={15} className={active?'flip':''}/></button>{active&&<div className="pattern-details"><p>{explanation(p.explanation)}</p><span className="mono">{cash(p.low)} – {cash(p.high)}</span><small>Appearance score, not a probability of a profitable trade.</small></div>}</article>})}</div>
}
function PricePanel({symbol,onSymbol,rows,frame,framesControl,ticker,full}:{symbol:string;onSymbol:(s:string)=>void;rows:ScannerRow[];frame:string;framesControl:ReactNode;ticker:ReturnType<typeof useRequest<Ticker>>;full:boolean}){
  const [overlays,setOverlays]=useState(new Set(Object.keys(patternLabels)))
  const latest=ticker.data?.bars.at(-1),prior=ticker.data?.bars.at(-2)
  const change=latest&&prior?(latest.close/prior.close-1)*100:null
  return <Panel title="Price & structure" subtitle={rows.find(r=>r.symbol===symbol)?.company||'OHLCV candlesticks'} className="price-panel" action={framesControl}>
    <div className="chart-top"><label className="select symbol-select"><span className="sr">Chart symbol</span><select value={symbol} onChange={e=>onSymbol(e.target.value)}>{(rows.length?rows.map(r=>r.symbol):[symbol]).sort().map(s=><option key={s}>{s}</option>)}</select><ChevronDown size={14}/></label><strong className="mono">{cash(latest?.close)}</strong><span className={`mono ${tone(change)}`}>{signed(change)}</span></div>
    <Load loading={ticker.loading} error={ticker.error} retry={ticker.retry}><CandleChart key={`${symbol}-${frame}`} bars={ticker.data?.bars??[]} patterns={ticker.data?.analysis.patterns??[]} overlays={overlays}/></Load>
    <div className="overlays" aria-label="Pattern overlays">{[...Object.entries(patternLabels),['sma20','SMA 20']].map(([k,n])=><button key={k} className="overlay-toggle" aria-pressed={overlays.has(k)} onClick={()=>setOverlays(prev=>{const next=new Set(prev);if(next.has(k))next.delete(k);else next.add(k);return next})}><span/>{n}</button>)}</div>
    {full&&ticker.data&&<div className="indicator-grid">{Object.entries(ticker.data.analysis.indicators).map(([name,value])=><div key={name}><span>{humanize(name)}</span><strong className="mono">{typeof value==='number'?finite(value,2):value&&typeof value==='object'&&!Array.isArray(value)?Object.entries(value).map(([k,v])=>`${humanize(k)} ${finite(v,2)}`).join(' · '):'—'}</strong></div>)}</div>}
  </Panel>
}
function SectorHeatmap({rows,select}:{rows:ScannerRow[];select:(s:string)=>void}) {
  const groups=Object.entries(rows.filter(r=>Number.isFinite(r.change_pct)).reduce<Record<string,ScannerRow[]>>((a,r)=>{(a[r.sector||'Other']??=[]).push(r);return a},{}))
  if(!groups.length)return <div className="empty">No sector observations are available.</div>
  return <div className="heatmap">{groups.map(([sector,items])=>{if(!items?.length)return null;const avg=items.reduce((s,r)=>s+r.change_pct,0)/items.length;return <section key={sector} className="heat-group"><h3>{sector}<span className={`mono ${tone(avg)}`}>{signed(avg)}</span></h3><div>{items.map(r=><button key={r.symbol} className={r.change_pct>=0?'gain-tile':'loss-tile'} style={{backgroundColor:r.change_pct>=0?`rgba(78,202,139,${.07+Math.min(.41,Math.abs(r.change_pct)*.10)})`:`rgba(238,117,131,${.07+Math.min(.41,Math.abs(r.change_pct)*.10)})`}} onClick={()=>select(r.symbol)}><b>{r.symbol}</b><span className="mono">{signed(r.change_pct)}</span></button>)}</div></section>})}</div>
}
function ReportPanel({data,query,framesControl}:{data:Report;query:string;framesControl:ReactNode}){
  const {sectors,correlation,volatility,quality}=data
  const max=Math.max(1,...sectors.map(s=>Math.abs(s.change??0)))
  const summary=typeof data.summary==='string'?data.summary:null
  return <div className="stack">
    <Panel title="Sector performance" subtitle="Equal-weight changes among monitored symbols, not sector indices." action={<div className="panel-actions">{framesControl}<a className="button primary" href={`${import.meta.env.VITE_API_BASE||''}/api/analytics.csv?${query}`} download><Download size={15}/> Export CSV</a></div>}>{summary&&<div className="analyst-note"><CircleHelp size={17}/><p>{summary}</p></div>}<div className="sector-rows">{sectors.map(s=><div key={s.sector} className="sector-line"><span>{s.sector} <small>({s.symbols})</small></span><div><i className={(s.change??0)>=0?'green':'red'} style={{width:`${Math.abs(s.change??0)/max*100}%`}}/></div><strong className={`mono ${tone(s.change)}`}>{signed(s.change)}</strong></div>)}</div></Panel>
    <div className="two-col equal">
      <Panel title="Return correlation" subtitle="Pearson correlation on overlapping bar returns."><div className="table-wrap matrix"><table><thead><tr><th scope="col">Symbol</th>{correlation.symbols.map(s=><th scope="col" key={s}>{s}</th>)}</tr></thead><tbody>{correlation.matrix.map((row,i)=><tr key={correlation.symbols[i]}><th scope="row">{correlation.symbols[i]}</th>{row.map((r,j)=><td key={j} className="mono" style={r==null?{}:{backgroundColor:r>0?`rgba(78,202,139,${Math.abs(r)*.19})`:`rgba(238,117,131,${Math.abs(r)*.19})`}}>{finite(r,2)}</td>)}</tr>)}</tbody></table></div></Panel>
      <Panel title="Volatility & rolling averages" subtitle="Annualized sample volatility and rolling closing prices from the selected timeframe."><div className="table-wrap tall"><table><thead><tr><th scope="col">Symbol</th><th scope="col">Volatility</th><th scope="col">Rolling mean</th><th scope="col">Returns</th></tr></thead><tbody>{volatility.map(r=><tr key={r.symbol}><td><b>{r.symbol}</b></td><td className="mono">{r.volatility==null?'—':`${finite(r.volatility,2)}%`}</td><td className="mono">{cash(r.rolling_average)}</td><td className="mono">{r.returns}</td></tr>)}</tbody></table></div></Panel>
    </div>
    <Panel title="Data quality" subtitle="Validation results for this run."><div className="indicator-grid">{Object.entries(quality).map(([k,v])=><div key={k}><span>{humanize(k)}</span><strong className="mono">{Array.isArray(v)?(v.join(', ')||'None'):v==null?'—':k.includes('timestamp')?fmtDate(v):String(v)}</strong></div>)}</div></Panel>
  </div>
}
const defaults={initial_capital:10000,score_threshold:45,position_size_pct:30,stop_loss_pct:3,take_profit_pct:6,transaction_cost_bps:5,slippage_bps:2,split_pct:70}
const fields:[keyof typeof defaults,string,number,number,number][]=[
  ['initial_capital','Initial capital ($)',100,10000000,100],['score_threshold','Minimum score',0,100,1],['position_size_pct','Position size (%)',.01,100,.01],['stop_loss_pct','Stop loss (%)',.01,99,.01],['take_profit_pct','Take profit (%)',.01,99,.01],['transaction_cost_bps','Transaction cost (bps)',0,500,1],['slippage_bps','Slippage (bps)',0,500,1],['split_pct','In-sample split (%)',10,90,1],
]
const metricsOrder=['total_return','benchmark_return','max_drawdown','sharpe_ratio','win_rate','trade_count','profit_factor','annualized_return','average_gain','average_loss']
function metricValue(k:string,v:unknown){if(['total_return','benchmark_return','max_drawdown','win_rate','annualized_return'].includes(k))return signed(v);if(['average_gain','average_loss'].includes(k))return cash(v);if(k==='trade_count')return finite(v,0);return finite(v,2)}
function BacktestLab({rows,symbol,frame,mode,onSymbol}:{rows:ScannerRow[];symbol:string;frame:string;mode:string;onSymbol:(s:string)=>void}){
  const [values,set]=useState(defaults),[direction,setDir]=useState('long'),[pattern,setPattern]=useState('order_block'),[start,setStart]=useState(''),[end,setEnd]=useState('')
  const [result,setResult]=useState<SimResult|null>(null),[error,setError]=useState<string|null>(null),[working,setWorking]=useState(false),[resultLabel,setResultLabel]=useState('')
  async function submit(e:FormEvent){
    e.preventDefault();setWorking(true);setError(null);setResult(null)
    try{const payload={...values,symbol,timeframe:frame,mode,direction,pattern,start_date:start||undefined,end_date:end||undefined};const found=await api<SimResult>('/api/backtest',undefined,payload);setResult(found);setResultLabel(`${symbol} · ${frame} · ${humanize(found.data_mode||mode)}`)}
    catch(e){setError(e instanceof Error?e.message:'The simulation failed.')}
    finally{setWorking(false)}
  }
  return <div className="two-col simulation">
    <Panel title="Strategy configuration" subtitle="Choose rules before running a simulation.">
      <form className="sim-form" onSubmit={submit}>
        <div className="field-grid">
          <label>Symbol<select value={symbol} onChange={e=>onSymbol(e.target.value)}>{(rows.length?rows.map(r=>r.symbol):[symbol]).sort().map(s=><option key={s}>{s}</option>)}</select></label>
          <label>Direction<select value={direction} onChange={e=>setDir(e.target.value)}><option value="long">Long</option><option value="short">Short</option><option value="both">Both</option></select></label>
          <label>Pattern<select value={pattern} onChange={e=>setPattern(e.target.value)}><option value="any">Any eligible pattern</option>{Object.entries(patternLabels).filter(([v])=>v!=='liquidity_zone').map(([v,n])=><option key={v} value={v}>{n}</option>)}</select></label>
          <label>Timeframe<input value={frame} readOnly aria-label="Backtest timeframe"/></label>
          <label>Start date (optional)<input type="date" value={start} onChange={e=>setStart(e.target.value)}/></label><label>End date (optional)<input type="date" min={start||undefined} value={end} onChange={e=>setEnd(e.target.value)}/></label>
          {fields.map(([k,n,min,max,step])=><label key={k}>{n}<input required type="number" min={min} max={max} step={step} value={Number.isNaN(values[k])?'':values[k]} onChange={e=>set(v=>({...v,[k]:e.target.valueAsNumber}))}/></label>)}
        </div>
        <button className="button primary run" type="submit" disabled={working}><FlaskConical size={16}/>{working?'Running simulation…':'Run simulation'}</button>
        <p className="form-note">Signals use closed bars. Trades are simulated, not sent to a brokerage.</p>
      </form>
    </Panel>
    <div className="stack">
      <Panel title="Simulation results" subtitle={result?resultLabel:'Portfolio equity and buy-and-hold benchmark.'}>
        <Load loading={working} error={error}>{result?<><div className="sim-output"><div className="indicator-grid">{metricsOrder.filter(k=>k in result.metrics).map(k=><div key={k}><span>{humanize(k)}</span><strong className="mono">{metricValue(k,result.metrics[k])}</strong></div>)}</div><EquityChart values={result.equity_curve}/><div className="legend"><span><i/> Strategy</span><span><i/> Buy and hold</span></div></div></>:<div className="empty tall-empty"><div className="empty-symbol"><TrendingUp size={23}/></div><b>No simulation yet</b><span>Configure your strategy, then run a backtest to compare results.</span></div>}</Load>
      </Panel>
      {result&&<><Panel title="In-sample vs. out-of-sample" subtitle="Read out-of-sample results separately from the earlier period."><div className="walk-forward">{[['In-sample',result.train],['Out-of-sample',result.test]].map(([n,x])=>{const period=x as Record<string,unknown>|undefined,m=(period?.metrics??period) as Record<string,unknown>|undefined;return <div key={String(n)}><b>{String(n)}</b><span>Total return <strong>{signed(m?.total_return)}</strong></span><span>Trades <strong>{finite(m?.trade_count,0)}</strong></span></div>})}</div></Panel>
      <Panel title="Simulated trades" subtitle="Closed positions recorded by the backtest.">{!result.trades?.length?<div className="empty">No trades met the chosen conditions.</div>:<TradeTable rows={result.trades}/>}</Panel></>}
    </div>
  </div>
}
function TradeTable({rows}:{rows:Record<string,unknown>[]}){
  const columns=Object.keys(rows[0]||{})
  return <div className="table-wrap tall"><table><thead><tr>{columns.map(s=><th scope="col" key={s}>{humanize(s)}</th>)}</tr></thead><tbody>{rows.map((row,i)=><tr key={i}>{columns.map(k=><td className="mono" key={k}>{typeof row[k]==='number'?finite(row[k],2):row[k]==null?'—':String(row[k])}</td>)}</tr>)}</tbody></table></div>
}
const pageIntro:Record<Page,[string,string]>={overview:['Market Overview','A snapshot of price action, activity, and market structure across the watch universe.'],scanner:['Market Scanner','Filter 30 monitored symbols by price action, sector, and pattern score.'],charts:['Charting','Explore candlesticks, volume, and price-action overlays.'],heatmap:['Sector Heatmap','Compare changes across stocks and sectors in the monitored universe.'],signals:['Signal Explorer','Inspect the rules and price levels behind each detected pattern.'],analytics:['Data Analytics','Compare returns, volatility, and data quality. Export the underlying report as CSV.'],backtest:['Backtesting Lab','Run a rules-based simulation against historical or synthetic bars.'],paper:['Paper Portfolio','Practice with virtual cash and a deterministic synthetic feed.'],journal:['Trading Journal','Review simulated trades and document your observations.'],system:['System Status','Inspect API status and the data source used by this terminal.']}
const weightsDefaults={market_structure:30,volume:25,liquidity_sweep:20,momentum:15,trend_alignment:10}
function App(){
  const [page,setPage]=useState<Page>(initialPage),[symbol,setSymbol]=useState('AAPL'),[frame,setFrame]=useState('1D'),[mode,setMode]=useState('synthetic'),[mobile,setMobile]=useState(false)
  const [weightOpen,setWeightOpen]=useState(false),[weights,setWeights]=useState(weightsDefaults),[weightsDraft,setWeightsDraft]=useState(weightsDefaults),[patternFilter,setPatternFilter]=useState('')
  const health=useRequest<Record<string,unknown>>('/api/health')
  useEffect(()=>{const onHash=()=>setPage(initialPage());window.addEventListener('hashchange',onHash);return ()=>window.removeEventListener('hashchange',onHash)},[])
  const navigate=(p:Page)=>{setPage(p);setMobile(false);location.hash=p;window.scrollTo({top:0})}
  const select=(s:string)=>{setSymbol(s);navigate('charts')}
  const q=new URLSearchParams({timeframe:frame,mode}).toString()
  const opts=new URLSearchParams(Object.entries(weights).map(([k,v])=>[k,String(v)]))
  const hasCustom=Object.entries(weightsDefaults).some(([k,v])=>weights[k as keyof typeof weights]!==v)
  const scanner=useRequest<Scan>(`/api/scanner?${q}`)
  const ticker=useRequest<Ticker>(['overview','charts','signals'].includes(page)?`/api/ticker/${encodeURIComponent(symbol)}?${q}${hasCustom?'&'+opts.toString():''}`:null)
  const report=useRequest<Report>(page==='analytics'?`/api/analytics?${q}`:null)
  const rows=useMemo(()=>scanner.data?.rows.map(normalize)??[],[scanner.data])
  const adv=rows.filter(r=>r.change_pct>0).length,dec=rows.filter(r=>r.change_pct<0).length,known=rows.filter(r=>Number.isFinite(r.change_pct)),average=known.length?known.reduce((s,r)=>s+r.change_pct,0)/known.length:null
  const bullish=rows.filter(r=>r.pattern?.direction==='bullish').length,bearish=rows.filter(r=>r.pattern?.direction==='bearish').length
  const active=rows.filter(r=>r.price!=null).length, highVol=rows.filter(r=>(r.relative_volume??0)>=1.5).length
  const framesControl=<div className="segments" aria-label="Candle timeframe">{frames.map(([f,label])=><button key={f} aria-pressed={frame===f} onClick={()=>setFrame(f)}>{label}</button>)}</div>
  const capabilities=health.data?.supported_modes??health.data?.modes??health.data?.available_modes
  const modes=Array.isArray(capabilities)?capabilities.filter((v):v is string=>typeof v==='string'&&['synthetic','replay','live'].includes(v)):['synthetic']
  const shownMode=scanner.data?.data_mode??mode
  const optionsLabels:Record<string,string>={synthetic:'Synthetic demo',replay:'Historical replay',live:'Alpaca IEX'}
  const navItem=nav.find(n=>n.id===page)!
  return <div className="app">
    {mobile&&<button aria-label="Close navigation" className="scrim" onClick={()=>setMobile(false)}/>}
    <aside className={`rail ${mobile?'open':''}`}>
      <Brand/>
      <div className="rail-content"><div className="group-label">WORKSPACE</div>
      <nav aria-label="Main navigation">{nav.map((n,i)=><div key={n.id}>{i===6&&<div className="group-label second">RESEARCH LAB</div>}<button className={`nav-button ${page===n.id?'active':''}`} aria-current={page===n.id?'page':undefined} onClick={()=>navigate(n.id)}><n.icon size={18}/>{n.label}{page===n.id&&<span/>}</button></div>)}</nav></div>
      <div className="rail-foot"><div className="notice-icon"><ShieldCheck size={17}/></div><div><strong>Research only</strong><span>Not investment advice</span></div></div>
    </aside>
    <main>
      <header className="topbar"><div className="breadcrumb"><button className="menu-toggle" aria-label="Open navigation" onClick={()=>setMobile(true)}><Menu size={20}/></button><navItem.icon size={16}/><span>Workspace</span><i>/</i><b>{navItem.label}</b></div><div className="top-right"><span className="market-state"><i/>{shownMode==='synthetic'?'SIMULATED FEED':shownMode==='replay'?'HISTORICAL REPLAY':'IEX SOURCE'}</span>{modes.length>1&&<label className="select source-select"><span className="sr">Data source</span><select value={mode} onChange={e=>setMode(e.target.value)}>{modes.map(m=><option key={m} value={m}>{optionsLabels[m]}</option>)}</select><ChevronDown size={14}/></label>}</div></header>
      <QuoteBar rows={rows} select={select}/>
      <div className="content">
        <div className="intro"><div><div className="eyebrow"><span/> US EQUITIES WATCH UNIVERSE</div><h1>{pageIntro[page][0]}</h1><p>{pageIntro[page][1]}</p></div><div className="intro-action">{page==='backtest'?framesControl:<span className="update"><Activity size={14}/>{scanner.data?.updated_at?`As of ${fmtDate(scanner.data.updated_at)}`:'Awaiting bar data'}</span>}</div></div>
        <div className="data-banner"><div className="banner-icon">{shownMode==='synthetic'?<FlaskConical size={18}/>:<Database size={17}/>}</div><div><strong>{optionsLabels[shownMode]||humanize(shownMode)}</strong><p>{shownMode==='synthetic'?'Prices, volumes, and results are generated for demonstration. They are not live market data.':shownMode==='replay'?'These are historical observations, not current market prices.':'IEX is a single exchange feed, not consolidated U.S. market data.'}</p></div><span>RESEARCH MODE</span></div>
        {page==='overview'&&<div className="stack">
          <div className="metrics">
            <Metric label="Monitored symbols" value={rows.length||'—'} sub={rows.length?`${active} symbols with bar data`:'US stocks and ETFs'} icon={<Grid2X2 size={18}/>}/>
            <Metric label="Universe breadth" value={rows.length?<><span className="positive">{adv}</span><small className="metric-slash"> / </small><span className="negative">{dec}</span></>:'—'} sub="Advancing / declining" icon={<Activity size={18}/>}/>
            <Metric label="Average change" value={signed(average)} sub="Equal weighted · latest bar" variant={tone(average)} icon={<TrendingUp size={18}/>}/>
            <Metric label="Elevated volume" value={rows.length?highVol:'—'} sub="Relative volume ≥ 1.50×" icon={<BarChart3 size={18}/>}/>
          </div>
          <div className="two-col">
            <PricePanel symbol={symbol} onSymbol={setSymbol} rows={rows} frame={frame} framesControl={framesControl} ticker={ticker} full={false}/>
            <Panel title="Recent patterns" subtitle={`Latest on ${symbol} · ${bullish} bullish / ${bearish} bearish across scanner`} action={<button className="icon-button" aria-label="Open Signal Explorer" onClick={()=>navigate('signals')}><ArrowRight size={18}/></button>}><Load loading={ticker.loading} error={ticker.error} retry={ticker.retry}><PatternList compact patterns={ticker.data?.analysis.patterns??[]}/></Load><p className="panel-note">Price-action interpretations, not verified orders or order-book liquidity.</p></Panel>
          </div>
          <Scanner rows={rows} showFilters={false} select={select} {...scanner} viewAll={()=>navigate('scanner')} framesControl={framesControl}/>
        </div>}
        {page==='scanner'&&<Scanner rows={rows} showFilters select={select} {...scanner} framesControl={framesControl}/>}
        {page==='charts'&&<PricePanel symbol={symbol} onSymbol={setSymbol} rows={rows} frame={frame} framesControl={framesControl} ticker={ticker} full/>}
        {page==='heatmap'&&<Panel title="Monitored sectors" subtitle="Tile colors represent latest bar changes. Select a stock to open its chart." action={framesControl}><Load loading={scanner.loading} error={scanner.error} retry={scanner.retry}><SectorHeatmap rows={rows} select={select}/></Load></Panel>}
        {page==='signals'&&<div className="stack">
          <Panel title="Pattern history" subtitle="Scores describe rule agreement, not projected win rates." action={<button className="button secondary" onClick={()=>setWeightOpen(x=>!x)} aria-expanded={weightOpen}><SlidersHorizontal size={15}/> Score weights</button>}>
            <div className="filters"><label className="select"><span className="sr">Signal symbol</span><select value={symbol} onChange={e=>setSymbol(e.target.value)}>{(rows.length?rows.map(r=>r.symbol):[symbol]).sort().map(s=><option key={s}>{s}</option>)}</select><ChevronDown size={14}/></label><label className="select"><span className="sr">Signal type</span><select value={patternFilter} onChange={e=>setPatternFilter(e.target.value)}><option value="">All patterns</option>{Object.entries(patternLabels).map(([v,n])=><option key={v} value={v}>{n}</option>)}</select><ChevronDown size={14}/></label>{framesControl}</div>
            {weightOpen&&<form className="weight-form" onSubmit={e=>{e.preventDefault();setWeights(weightsDraft)}}><div className="field-grid">{Object.entries(weightsDraft).map(([k,v])=><label key={k}>{humanize(k)}<input value={Number.isNaN(v)?'':v} type="number" step="1" min="0" max="100" required onChange={e=>setWeightsDraft(a=>({...a,[k]:e.target.valueAsNumber}))}/></label>)}</div><button className="button primary" disabled={Object.values(weightsDraft).reduce((a,b)=>a+b,0)<=0}>Apply weights</button><button className="button secondary" type="button" onClick={()=>{setWeights(weightsDefaults);setWeightsDraft(weightsDefaults)}}>Reset</button></form>}
            <Load loading={ticker.loading} error={ticker.error} retry={ticker.retry}><PatternList key={symbol+frame+patternFilter} patterns={ticker.data?.analysis.patterns.filter(p=>!patternFilter||p.type===patternFilter)??[]}/></Load>
          </Panel>
        </div>}
        {page==='analytics'&&<Load loading={report.loading} error={report.error} retry={report.retry}>{report.data&&<ReportPanel data={report.data} query={q} framesControl={framesControl}/>}</Load>}
        {page==='backtest'&&<BacktestLab rows={rows} symbol={symbol} frame={frame} mode={mode} onSymbol={setSymbol}/>}
        {(page==='paper'||page==='journal')&&<PaperWorkspace rows={rows} symbol={symbol} journalOnly={page==='journal'}/>}
        {page==='system'&&<Panel title="Service and ingestion" subtitle="Health details reported by the backend." action={<button className="button secondary" onClick={health.retry}>Refresh</button>}><Load loading={health.loading} error={health.error} retry={health.retry}><div className="indicator-grid">{Object.entries(health.data||{}).map(([k,v])=><div key={k}><span>{humanize(k)}</span><strong>{typeof v==='object'?JSON.stringify(v):String(v)}</strong></div>)}</div></Load></Panel>}
        <footer><span>LiquidityLens · Educational market research</span><span>Bar times shown in UTC. No brokerage connection.</span></footer>
      </div>
    </main>
  </div>
}
createRoot(document.getElementById('root')!).render(<StrictMode><App/></StrictMode>)
