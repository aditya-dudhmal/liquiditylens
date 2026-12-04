import { test } from 'node:test'
import assert from 'node:assert/strict'
import { filterRows,windowBars,cash,signed,finite,timeLabel, type ScannerRow } from '../src/model.ts'
const rows:ScannerRow[]=[
  {symbol:'Z',company:'Alpha',sector:'Technology',price:10,change_pct:.36,rsi:55,relative_volume:2,score:75,pattern:{type:'order_block',score:75,time:'2025-11-11',direction:'bullish',status:'confirmed',low:9,high:10}},
  {symbol:'A',company:'Beta',sector:'Financials',price:3,change_pct:-3.12,rsi:33,relative_volume:null,score:null,pattern:null},
  {symbol:'V',company:'Vector',sector:'Technology',price:4,change_pct:2,rsi:null,relative_volume:1.9,score:52,pattern:{type:'liquidity_sweep',score:52,time:'2025-11-11',direction:'bearish',status:'confirmed',low:4,high:5}},
]
const base={query:'',sector:'',pattern:'',minScore:0,key:'change_pct' as const,descending:true}
test('scan filters compose and search is case insensitive and trimmed',()=>{
  assert.deepEqual(filterRows(rows,{...base,query:'  alpHA ',sector:'Technology',pattern:'order_block',minScore:70}).map(r=>r.symbol),['Z'])
  assert.deepEqual(filterRows(rows,{...base,sector:'Financials',minScore:1}),[])
})
test('column sorting keeps missing values last in both directions',()=>{
  assert.deepEqual(filterRows(rows,{...base,key:'rsi'}).map(r=>r.symbol),['Z','A','V'])
  assert.deepEqual(filterRows(rows,{...base,key:'rsi',descending:false}).map(r=>r.symbol),['A','Z','V'])
})
test('percent inputs already represent percentage points',()=>{
  assert.equal(signed(-3.12),'-3.12%')
  assert.equal(signed(.36),'+0.36%')
  assert.equal(signed(0),'0.00%')
})
test('chart range pans left without wrap and clips at series edges',()=>{
  assert.deepEqual(windowBars([1,2,3,4,5],3,0),[3,4,5])
  assert.deepEqual(windowBars([1,2,3,4,5],3,1),[2,3,4])
  assert.deepEqual(windowBars([1,2,3,4,5],3,100),[1,2,3])
  assert.deepEqual(windowBars([1,2],3,1),[1,2])
})
test('missing and invalid display values are not turned into zeros',()=>{
  assert.equal(finite(null),'—')
  assert.equal(cash(NaN),'—')
  assert.equal(signed(Infinity),'—')
  assert.equal(timeLabel('invalid'),'—')
})
test('timestamps render in UTC regardless of browser timezone',()=>{
  assert.match(timeLabel('2025-11-11T23:30:00-06:00',true),/Nov 12/)
})
