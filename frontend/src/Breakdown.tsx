import { useEffect, useRef, useState } from 'react';
import { amount, label, type MinorUnits } from './api';
import './breakdown.css';

type Entry = {event_type:string;amount_minor:MinorUnits;proof?:string};
const labels:Record<string,string[]> = {
  CAPTURE:['Customer payments','Customers ne diye'],
  REFUND:['Refunds','Paise lautaye'],
  FEE:['Fees','Fees kati'],
  ADJUSTMENT:['Adjustment','Baad ki correction']
};

export function Breakdown({entries,hi}:{entries:Entry[];hi:boolean}){
  const [current,setCurrent]=useState(0);
  const [fallback,setFallback]=useState(false);
  const ref=useRef<HTMLCanvasElement>(null);
  const viewer=useRef<ReturnType<typeof import('./stack').mountStack> | null>(null);
  const names=entries.map(row=>labels[row.event_type]?.[hi?1:0] ?? label(row.event_type));
  const key=JSON.stringify(names);
  const index=Math.min(current,entries.length-1);
  useEffect(()=>{
    if(!ref.current || fallback)return;
    const canvas=ref.current;
    let alive=true;
    const failed=()=>{ if(alive)setFallback(true); };
    canvas.addEventListener('webglcontextlost',failed);
    import('./stack').then(({mountStack})=>{
      if(alive){
        viewer.current=mountStack(canvas,JSON.parse(key),setCurrent);
        viewer.current.update(Number(canvas.dataset.index));
      }
    }).catch(failed);
    return ()=>{
      alive=false;
      canvas.removeEventListener('webglcontextlost',failed);
      viewer.current?.dispose();
      viewer.current=null;
    };
  },[key,fallback]);
  useEffect(()=>viewer.current?.update(index),[index]);
  if(!entries.length)return null;
  const balance=entries.slice(0,index+1).reduce((sum,row)=>sum+BigInt(row.amount_minor),0n);
  return <section className="audit-stack" lang={hi?'hi-Latn':'en'}>
    {!fallback && <div className="model">
      <canvas data-index={index} ref={ref} aria-hidden="true"/>
      <div><span>{hi?'Ghumane ke liye drag kijiye':'Drag to rotate'}</span>
      <button className="dui-btn dui-btn-sm dui-btn-ghost" onClick={()=>viewer.current?.reset()}>{hi?'Seedha karein':'Reset view'}</button></div>
    </div>}
    <div className="steps">
      <h2>{hi?'Rakam kaise bani?':'How the payout adds up'}</h2>
      {entries.map((entry,i)=><button key={entry.event_type} aria-pressed={i===index} onClick={()=>setCurrent(i)}>
        <span>0{i+1}</span>{names[i]}<b>{amount(entry.amount_minor)}</b>
      </button>)}
      <div aria-live="polite">
        {entries[index].proof && <small>{entries[index].proof}</small>}
        <p>{hi?'Is step ke baad':'After this step'} <strong>{amount(balance)}</strong></p>
      </div>
    </div>
  </section>;
}
