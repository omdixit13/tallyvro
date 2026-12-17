import { useEffect, useRef, useState, type ReactNode } from 'react';
import { errorText, label } from './api';

export function useResource<T>(key: string | null, load: () => Promise<T>, poll?: number) {
  const loader = useRef(load);
  loader.current = load;
  const [version, setVersion] = useState(0);
  const [state, setState] = useState<{key: string; data?: T; error?: string} | null>(null);
  useEffect(() => {
    if (key === null) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function fetchData() {
      try {
        const data = await loader.current();
        if (!cancelled) setState({ key: key!, data });
      } catch (error) {
        if (!cancelled) setState({ key: key!, error: errorText(error) });
      } finally {
        if (!cancelled && poll) timer = setTimeout(fetchData, poll);
      }
    }
    void fetchData();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [key, poll, version]);
  const current = state?.key === key ? state : null;
  return { ...current, loading: key !== null && !current, reload: () => setVersion(v => v + 1) };
}

export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  async function run(callback: () => Promise<void>) {
    setBusy(true);
    setError(undefined);
    try { await callback(); }
    catch (failure) { setError(errorText(failure)); }
    finally { setBusy(false); }
  }
  return { busy, error, run };
}

const glyphs: Record<string, ReactNode> = {
  overview: <><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></>,
  payouts: <><path d="M4 7h16M4 12h16M4 17h16"/><path d="M9 4v16M16 4v16"/></>,
  cases: <><path d="M5 7h14v13H5zM8 7V4h8v3M9 13h6"/></>,
  imports: <><path d="M12 15V3M7 8l5-5 5 5M4 14v6h16v-6"/></>,
  documents: <><path d="M6 3h8l4 4v14H6zM14 3v5h5M9 12h6M9 16h6"/></>,
  investigate: <><path d="M3 5h18v12H11l-5 4v-4H3zM7 10h10M7 13h6"/></>,
  arrow: <path d="M5 12h14m-5-5 5 5-5 5"/>,
  chevron: <path d="m9 6 6 6-6 6"/>,
  close: <path d="m6 6 12 12M18 6 6 18"/>,
  down: <><path d="M12 3v12m-5-5 5 5 5-5M4 18v3h16v-3"/></>,
  link: <><path d="M13 5h6v6M19 5l-8 8M10 5H5v14h14v-5"/></>,
  plus: <path d="M12 5v14M5 12h14"/>,
  logout: <><path d="M12 5H5v14h7m0-7h8m-3-3 3 3-3 3"/></>,
};

export function Icon({ name }: { name: string }) {
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">{glyphs[name]}</svg>;
}

export function Logo() {
  return <span className="logo"><span className="logo-mark" aria-hidden="true"><i/><i/><i/></span>TALLYVRO</span>;
}

export function Status({ value }: { value: string }) {
  return <span className={'status ' + value.toLowerCase().replaceAll('_', '-')}><i aria-hidden="true"/>{label(value)}</span>;
}

export function Notice({ children, error, retry }: {children?: ReactNode; error?: string; retry?: () => void}) {
  return <div className={error ? 'notice error' : 'notice'} role={error ? 'alert' : 'status'}>
    <div>{error ?? children}</div>{error && retry && <button onClick={retry}>Retry</button>}
  </div>;
}

export function Drawer({ title, close, children }: {title: string; close: () => void; children: ReactNode}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => { dialog.close(); };
  }, []);
  return <dialog className="drawer" ref={ref} onCancel={event => { event.preventDefault(); close(); }} onClick={event => { if (event.target === ref.current) close(); }} aria-labelledby="drawer-title">
    <div className="drawer-body">
      <header><h2 id="drawer-title">{title}</h2><button className="icon-button" type="button" aria-label="Close source drawer" onClick={close}><Icon name="close"/></button></header>
      <div className="drawer-content">{children}</div>
    </div>
  </dialog>;
}

export function PanelTitle({ title, detail, action }: {title: string; detail?: string; action?: ReactNode}) {
  return <div className="panel-title"><div><h2>{title}</h2>{detail && <p>{detail}</p>}</div>{action}</div>;
}
