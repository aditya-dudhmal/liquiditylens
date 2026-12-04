import {useId,useMemo,useState} from 'react'
import { ArrowLeft,ArrowRight, Minus,Plus } from 'lucide-react'
import { type Bar,type Pattern,type Equity, cash,timeLabel,windowBars } from './model'
const width=1000, right=76, left=12, priceTop=18, priceBottom=237, volumeBottom=306
export function CandleChart({bars,patterns,overlays}:{bars:Bar[];patterns:Pattern[];overlays:Set<string>}) {
  const [count,setCount]=useState(65),[offset,setOffset]=useState(0),[hover,setHover]=useState<number|null>(null)
  const maxOffset=Math.max(0,bars.length-count)
  const scope=windowBars(bars,count,offset)
  const selected=scope[hover??scope.length-1]
  const visible=useMemo(()=>patterns.filter(p=>overlays.has(p.type)&&!['expired','invalidated','filled'].includes(p.status)&&Number.isFinite(p.low)&&Number.isFinite(p.high)).slice(-8),[patterns,overlays])
  if(!scope.length)return <div className="empty chart-empty">No candles in this time range.</div>
  const min=Math.min(...scope.map(b=>b.low)),max=Math.max(...scope.map(b=>b.high)),buffer=Math.max((max-min)*.12,.01)
  const low=min-buffer, high=max+buffer, margin=width-right, step=(margin-left)/scope.length
  const at=(n:number)=>left+step*(n+.5)
  const y=(p:number)=>priceTop+(high-p)/(high-low)*(priceBottom-priceTop)
  const peak=Math.max(1,...scope.map(b=>b.volume))
  const last=scope[scope.length-1].close
  const start=bars.length-Math.min(maxOffset,Math.max(0,offset))-scope.length
  const sma=scope.map((_,i)=>{const n=start+i;if(n<19)return '';const avg=bars.slice(n-19,n+1).reduce((v,b)=>v+b.close,0)/20;return `${at(i)},${y(avg)}`}).filter(Boolean).join(' ')
  const intraday=scope[0].time.slice(0,10)===scope.at(-1)?.time.slice(0,10)
  const axisTime=(t:string)=>intraday?new Intl.DateTimeFormat('en-US',{hour:'2-digit',minute:'2-digit',hour12:false,timeZone:'UTC'}).format(new Date(t)):timeLabel(t,true)
  const zoom=(d:number)=>{setCount(n=>Math.max(10,Math.min(Math.max(65,bars.length),n+d)));setOffset(0);setHover(null)}
  return <>
    <div className="chart-meta"><div><span>{timeLabel(selected.time)}</span><span>O <b>{cash(selected.open)}</b></span><span>H <b>{cash(selected.high)}</b></span><span>L <b>{cash(selected.low)}</b></span><span>C <b>{cash(selected.close)}</b></span></div><div className="chart-tools"><button aria-label="Pan left" title="Pan left" disabled={offset>=maxOffset} onClick={()=>setOffset(x=>Math.min(maxOffset,x+Math.round(count/3)))}><ArrowLeft size={14}/></button><button aria-label="Pan right" title="Pan right" disabled={!offset} onClick={()=>setOffset(x=>Math.max(0,x-Math.round(count/3)))}><ArrowRight size={14}/></button><button aria-label="Zoom out" title="Zoom out" onClick={()=>zoom(15)}><Minus size={14}/></button><button aria-label="Zoom in" title="Zoom in" onClick={()=>zoom(-15)}><Plus size={14}/></button></div></div>
    <svg className="chart-svg" viewBox={`0 0 ${width} 333`} role="img" aria-label="Candlestick and volume chart" onPointerLeave={()=>setHover(null)} onPointerMove={e=>{const bounds=e.currentTarget.getBoundingClientRect();const px=(e.clientX-bounds.left)/bounds.width*width;setHover(Math.max(0,Math.min(scope.length-1,Math.floor((px-left)/step))))}}>
      {Array.from({length:6},(_,i)=>{const p=high-(high-low)*i/5;return <g key={i}><line x1={left} x2={margin} y1={y(p)} y2={y(p)} className="grid-line"/><text x={margin+9} y={y(p)+4} className="axis">{p.toFixed(2)}</text></g>})}
      {Array.from({length:7},(_,i)=>{const index=Math.round((scope.length-1)*i/6),px=at(index);return <g key={i}><line x1={px} x2={px} y1={priceTop} y2={volumeBottom} className="grid-line"/><text x={px} y={326} textAnchor={i===0?'start':i===6?'end':'middle'} className="axis">{axisTime(scope[index].time)}</text></g>})}
      {visible.map((p,i)=>{const idx=scope.findIndex(b=>b.time>=(p.formed_at||p.time));if(idx<0||p.low>high||p.high<low)return null;const py=y(Math.min(high,p.high));const h=Math.max(2,y(Math.max(low,p.low))-py);return <rect key={p.id||i} x={at(idx)} y={py} width={margin-at(idx)} height={h} className={p.direction==='bullish'?'bull-zone':'bear-zone'}><title>{p.type.replaceAll('_',' ')} · {p.status}</title></rect>})}
      <line x1={left} x2={margin} y1={253} y2={253} className="grid-line"/>
      {scope.map((b,i)=>{const px=at(i), cw=Math.max(1,step*.63), cls=b.close>=b.open?'up':'down', vh=b.volume/peak*43;return <g key={b.time} className={cls}><line x1={px} x2={px} y1={y(b.high)} y2={y(b.low)}/><rect x={px-cw/2} y={Math.min(y(b.open),y(b.close))} width={cw} height={Math.max(1,Math.abs(y(b.open)-y(b.close)))}/><rect x={px-cw/2} y={volumeBottom-vh} width={cw} height={vh} opacity=".28"/></g>})}
      {overlays.has('sma20')&&sma&&<polyline className="sma-line" points={sma}/>}
      <line x1={left} x2={margin} y1={y(last)} y2={y(last)} className="last-line"/>
      <rect x={margin+3} y={y(last)-9} width={right-7} height={18} rx="3" className="price-label"/><text x={margin+right/2} y={y(last)+4} textAnchor="middle" className="price-val">{last.toFixed(2)}</text>
      {hover!==null&&<line x1={at(hover)} x2={at(hover)} y1={priceTop} y2={volumeBottom} className="crosshair"/>}
    </svg>
  </>
}
export function EquityChart({values}:{values:Equity[]}) {
  const id=useId()
  if(values.length<2)return <div className="empty">Not enough equity points to plot.</div>
  const all=values.flatMap(p=>p.benchmark==null?[p.equity]:[p.equity,p.benchmark]),floor=Math.min(...all),ceil=Math.max(...all),delta=Math.max(1,ceil-floor),x=(i:number)=>20+i*850/(values.length-1),y=(v:number)=>18+(ceil-v)/delta*137
  const points=values.map((p,i)=>`${x(i)},${y(p.equity)}`).join(' ')
  const bm=values.map((p,i)=>p.benchmark==null?null:`${x(i)},${y(p.benchmark)}`).filter(Boolean).join(' ')
  return <svg className="chart-svg" viewBox="0 0 970 200" role="img" aria-label="Simulated equity curve"><defs><linearGradient id={id} x1="0" x2="0" y1="0" y2="1"><stop stopColor="#90efbd" stopOpacity=".20"/><stop offset="1" stopColor="#90efbd" stopOpacity="0"/></linearGradient></defs>{[0,.25,.5,.75,1].map(i=><g key={i}><line x1="20" x2="870" y1={y(ceil-delta*i)} y2={y(ceil-delta*i)} className="grid-line"/><text x="882" y={y(ceil-delta*i)+4} className="axis">{cash(ceil-delta*i)}</text></g>)}<polygon points={`20,158 ${points} 870,158`} fill={`url(#${id})`}/><polyline points={points} className="equity-line"/>{bm&&<polyline points={bm} className="benchmark-line"/>}<text x="20" y="181" className="axis">{timeLabel(values[0].time,true)}</text><text x="870" y="181" textAnchor="end" className="axis">{timeLabel(values[values.length-1].time,true)}</text></svg>
}
