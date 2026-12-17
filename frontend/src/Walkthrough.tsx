import { useEffect, useRef, useState } from 'react';

const steps = [
  {
    image: 'overview',
    en: ['Find the demo transfer', 'On Overview, click Load initial demo. In the table, click S104.'],
    hi: ['Demo transfer kholiye', 'Overview par Load initial demo dabaiye. Phir table mein S104 kholiye.'],
  },
  {
    image: 'compare',
    en: ['Compare the two amounts', 'Read the two bars at the top. ₹93,000 should have arrived and ₹92,500 did. The bank received ₹500 less, and the records do not explain why.'],
    hi: ['Dono amounts dekhiye', 'Upar do bars dekhiye. ₹93,000 aane the aur ₹92,500 aaye. ₹500 kam aaye aur abhi ke records se wajah pata nahi chali.'],
  },
  {
    image: 'proof',
    en: ['Check where the number came from', 'Under Source records, click F001. The side panel shows the original row for the ₹2,000 fee. Press Esc to close it.'],
    hi: ['Number ka proof dekhiye', 'Source records mein F001 dabaiye. Side panel mein ₹2,000 fee ki original row dikhegi. Band karne ke liye Esc dabaiye.'],
  },
  {
    image: 'adjusted',
    en: ['See what changes', 'Go to Overview and click Load adjustment. Open S104 again. Both bars now show ₹92,500. Use Snapshot at the top to return to Initial settlement and see the earlier ₹500 gap.'],
    hi: ['Dekhiye kya badla', 'Overview par Load adjustment dabaiye. S104 dobara kholiye. Ab dono bars ₹92,500 dikhayengi. Purana ₹500 gap dekhne ke liye upar Snapshot se Initial settlement chuniye.'],
  },
];

export function Walkthrough({hinglish, close}: {hinglish: boolean; close: () => void}) {
  const [index, setIndex] = useState(0);
  const ref = useRef<HTMLDialogElement>(null);
  const step = steps[index];
  const [title, instruction] = hinglish ? step.hi : step.en;
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return <dialog ref={ref} className="walkthrough" lang={hinglish ? 'hi-Latn' : 'en'}
    aria-labelledby="walkthrough-title" onCancel={event => { event.preventDefault(); close(); }}>
    <header>
      <h2 id="walkthrough-title">{hinglish ? 'Demo kaise chalayein' : 'Learn the demo controls'}</h2>
      <button className="dui-btn dui-btn-ghost" onClick={close}>{hinglish ? 'Band karein' : 'Close tutorial'}</button>
    </header>
    <div className="walkthrough-step" aria-live="polite">
      <small className="dui-badge dui-badge-outline">Step {index + 1} / {steps.length}</small>
      <progress className="dui-progress dui-progress-primary" value={index + 1} max={steps.length} aria-label={hinglish ? 'Demo progress' : 'Tutorial progress'}/>
      <h3>{title}</h3>
      <p>{instruction}</p>
      <a className="dui-hover-3d tutorial-preview" href={`/walkthrough/${step.image}.png`} target="_blank" rel="noopener noreferrer">
        <figure key={step.image}><img src={`/walkthrough/${step.image}.png`} alt={hinglish ? `${title} ka asli demo screenshot` : `Actual demo screen for: ${title}`}/></figure>
        {Array.from({length: 8}, (_, zone) => <span key={zone} aria-hidden="true"/>)}
      </a>
    </div>
    <footer>
      <button className="dui-btn dui-btn-outline" disabled={!index} onClick={() => setIndex(index - 1)}>{hinglish ? 'Pichhla' : 'Back'}</button>
      <button className="dui-btn dui-btn-primary" onClick={() => index === steps.length - 1 ? close() : setIndex(index + 1)}>
        {index === steps.length - 1 ? (hinglish ? 'Demo samajh aa gaya' : 'Finish tutorial') : (hinglish ? 'Agla step' : 'Next step')}
      </button>
    </footer>
  </dialog>;
}
