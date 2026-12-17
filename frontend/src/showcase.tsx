import {createRoot} from 'react-dom/client';
import {useState} from 'react';
import events from '../../backend/demo/events.csv?raw';
import adjustment from '../../backend/demo/adjustment.csv?raw';
import bank from '../../backend/demo/bank.csv?raw';
import {amount} from './api';
import './style.css';
import {Breakdown} from './Breakdown';

// Only the bundled, unquoted demo files use this format. Real imports go through FastAPI.
function read(csv:string){
  const [header,...lines]=csv.trim().split(/\r?\n/);
  const keys=header.split(',');
  return lines.map(line=>{
    const fields=line.split(',');
    if(fields.length!==keys.length || line.includes('"'))throw Error('Unexpected demo format');
    return Object.fromEntries(keys.map((key,i)=>[key,fields[i]])) as Record<string,string>;
  });
}
const original=read(events), later=read(adjustment), credits=read(bank);
const refs=[...new Set(original.map(row=>row.payout_id))];

function Showcase(){
  const [hi,language]=useState(false);
  const [ref,choose]=useState(refs[0]);
  const [after,change]=useState(false);
  const rows=(after?[...original,...later]:original).filter(row=>row.payout_id===ref);
  const groups=[...new Set(rows.map(row=>row.event_type))].map(event_type=>{
    const items=rows.filter(row=>row.event_type===event_type);
    return {event_type,amount_minor:items.reduce((n,row)=>n+BigInt(row.amount_minor),0n).toString(),
      proof:items.map(row=>row.event_id+' · '+amount(row.amount_minor)).join('  /  ')};
  });
  const expected=groups.reduce((n,row)=>n+BigInt(row.amount_minor),0n);
  const matches=credits.filter(row=>row.payout_reference===ref);
  const received=matches.length===1 ? BigInt(matches[0].amount_minor) : null;
  const difference=received===null ? null : expected-received;
  const gap=difference===null?'':amount(difference<0n?-difference:difference);
  return <main className="exhibit" lang={hi?'hi-Latn':'en'}>
    <header><strong>TALLYVRO</strong><span>{hi?'Sample records':'Sample records'}</span>
    <button className="dui-btn dui-btn-outline dui-btn-sm" onClick={()=>language(!hi)}>{hi?'English':'Hinglish'}</button></header>
    <div className="choices">
      <nav aria-label="Payout">{refs.map(id=><button key={id} aria-pressed={id===ref} onClick={()=>choose(id)}>{id}</button>)}</nav>
      {ref===refs[0] && <nav aria-label="Records">
      <button aria-pressed={!after} onClick={()=>change(false)}>{hi?'Pehle':'Original'}</button>
      <button aria-pressed={after} onClick={()=>change(true)}>{hi?'Correction ke baad':'After adjustment'}</button></nav>}
    </div>
    <section className="outcome" aria-live="polite">
      <h1>{difference===null?(hi?'Bank entry nahi mili':'No linked deposit'):difference===0n?(hi?'Poore paise aaye':'Paid in full'):
        hi?gap+(difference>0n?' kam aaye':' zyada aaye'):gap+(difference>0n?' short':' extra')}</h1>
      <p>{difference===null?(hi?'Bank statement check kijiye. Paise abhi aaye hain ya nahi, pata nahi.':'Check the statement. A missing reference leaves the payment unconfirmed.'):
      ref===refs[0] ? after?(hi?'A001 ne expected rakam ₹500 kam kar di. Bank entry wahi hai.':'Adjustment A001 reduced the expected amount by ₹500. The deposit stayed the same.'):
      (hi?'Refund aur fees pehle hi kat chuki hain. Ab correction ke baad dekhiye.':'Refunds and fees are already counted. Select After adjustment to see what changed.'):
      (hi?'Bank ki entry aur expected rakam barabar hain.':'The deposit matches the payment records.')}</p>
      <dl>{[[hi?'Aana tha':'Expected',amount(expected)],[hi?'Bank mein aaya':'Deposited',received===null?(hi?'Pata nahi':'Unknown'):amount(received)]].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
    </section>
    <Breakdown key={ref} entries={groups} hi={hi}/>
    <footer>{hi?'Sirf sample data · asli bank se connection nahi hai':'Synthetic INR records · No bank connection'}<a href="https://github.com/omdixit13/tallyvro">{hi?'Poora project':'Full project'} ↗</a></footer>
  </main>;
}
document.documentElement.dataset.appearance='dark';
createRoot(document.getElementById('root')!).render(<Showcase/>);
