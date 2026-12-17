import { useEffect, useState, type FormEvent, type PointerEvent } from 'react';
import { amount, api, ApiError, date, label, merchantPath, post, runPath, type EntityId, type Merchant, type Overview, type Snapshot, type User } from './api';
import { CasesPage, CaseDetail, OverviewPage, PayoutPage, PayoutTable, StartRun } from './Ledger';
import { ImportsPage } from './Imports';
import { ConversationPanel, DocumentsPage } from './Documents';
import { Drawer, Icon, Logo, Notice, useAction, useResource } from './ui';
import { Walkthrough } from './Walkthrough';

const pages = ['overview', 'payouts', 'cases', 'imports', 'documents', 'investigate'] as const;

function moveGlassLight(event: PointerEvent<HTMLElement>) {
  if (event.pointerType !== 'mouse' || !(event.target instanceof Element)) return;
  const surface = event.target.closest<HTMLElement>('.metric, .login-form, .panel, .page-heading, .workspace-bar, .rail nav button');
  if (!surface) return;
  const bounds = surface.getBoundingClientRect();
  surface.style.setProperty('--light-x', `${event.clientX - bounds.left}px`);
  surface.style.setProperty('--light-y', `${event.clientY - bounds.top}px`);
}
type Page = typeof pages[number];
const titles: Record<Page, [string, string]> = {
  overview: ['Reconciliation overview', 'Follow the money from provider events to bank credits.'],
  payouts: ['Payouts', 'Open a payout to inspect the calculation and source records.'],
  cases: ['Investigation cases', 'Record decisions on exceptions in this reconciliation run.'],
  imports: ['Data imports', 'Validate source files before including them in a dataset snapshot.'],
  documents: ['Supporting documents', 'Index policies and reference material for evidence-backed investigations.'],
  investigate: ['Evidence investigation', 'Ask a question about the selected snapshot or compare it with another.'],
};

function readPage(): Page {
  const value = location.hash.replace(/^#\/?/, '').split('/')[0];
  return pages.find(page => page === value) ?? 'overview';
}

function SkipLink({children}: {children: string}) {
  return <a className="skip-link" href="#workspace-main" onClick={event => {
    event.preventDefault();
    document.getElementById('workspace-main')?.focus();
  }}>{children}</a>;
}

export function App() {
  const [user, setUser] = useState<User | null>();
  const action = useAction();

  useEffect(() => { void action.run(async () => {
    try { setUser(await api<User>('/auth/me')); }
    catch (error) {
      setUser(null);
      if (!(error instanceof ApiError) || error.status !== 401) throw error;
    }
  }); }, []);

  if (user === undefined) return <div className="splash"><Logo/><Notice>Checking your session…</Notice></div>;
  if (user) return <Workspace user={user} onLogout={() => setUser(null)}/>;
  return <Login startupError={action.error} onLogin={setUser}/>;
}

function Login({ startupError, onLogin }: {startupError?: string; onLogin: (user: User) => void}) {
  const action = useAction();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  function submit(event: FormEvent, demo = false) {
    event.preventDefault();
    void action.run(async () => {
      await post('/auth/login', { email: demo ? 'demo@tallyvro.local' : email.trim(), password: demo ? 'tallyvro-demo-local' : password });
      onLogin(await api<User>('/auth/me'));
    });
  }
  return <div className="login">
    <SkipLink>Skip to sign-in</SkipLink>
    <header className="login-header"><div className="wrap"><Logo/><span>Every number traceable.</span></div></header>
    <main id="workspace-main" tabIndex={-1}>
      <section className="login-stage" aria-labelledby="login-title" data-enter onPointerMove={moveGlassLight}>
        <div className="login-grid wrap">
          <div className="login-brand">
            <h1 id="login-title">Payment<br/>reconciliation<span>.</span></h1>
            <p>Trace payouts to signed provider events, bank credits and the records behind every difference.</p>
            <div className="ledger-map" aria-label="Reconciliation workflow" data-visual>
              <div><span>01</span> <strong>Stage</strong><small>Orders, movements, credits</small></div>
              <div><span>02</span> <strong>Reconcile</strong><small>Preserved snapshots</small></div>
              <div><span>03</span> <strong>Investigate</strong><small>Source rows and decisions</small></div>
            </div>
          </div>
          <div className="login-form">
            <h2>Sign in</h2>
            <form onSubmit={submit}>
              <label>Email<input required type="email" autoComplete="username" value={email} onChange={event => setEmail(event.target.value)}/></label>
              <label>Password<input required type="password" autoComplete="current-password" value={password} onChange={event => setPassword(event.target.value)}/></label>
              {(action.error ?? startupError) && <Notice error={action.error ?? startupError}/>}
              <button className="primary" disabled={action.busy}>{action.busy ? 'Signing in…' : 'Sign in'} <Icon name="arrow"/></button>
              <button type="button" className="demo-login" disabled={action.busy} onClick={event => submit(event, true)}>Sign in to synthetic demo <Icon name="arrow"/></button>
            </form>
          </div>
        </div>
      </section>
    </main>
  </div>;
}

function Workspace({ user, onLogout }: {user: User; onLogout: () => void}) {
  const [theme, setTheme] = useState(() => localStorage.getItem('tallyvro.theme') === 'light' ? 'light' : 'dark');
  const [accent, setAccent] = useState(() => localStorage.getItem('tallyvro.accent') === 'gold' ? 'gold' : 'mint');
  const [popup, setPopup] = useState<'appearance' | 'alerts'>();
  const [hinglish, setHinglish] = useState(() => localStorage.getItem('tallyvro.helpLanguage') === 'hinglish');
  const [showWalkthrough, setShowWalkthrough] = useState(false);
  const action = useAction();
  const merchants = useResource('merchants', () => api<Merchant[]>('/merchants'));
  const [merchantId, setMerchantId] = useState('');
  const [snapshotId, setSnapshotId] = useState('');
  const [page, setPage] = useState(readPage);
  const [payout, setPayout] = useState<string>();
  const [caseId, setCaseId] = useState<EntityId>();
  const [configuration, setConfiguration] = useState(false);
  const [demoFeedback, setDemoFeedback] = useState('');
  const merchant = merchants.data?.find(value => String(value.id) === merchantId) ?? merchants.data?.[0];
  const path = merchant && merchantPath(merchant.id);
  const snapshots = useResource(path ?? null, () => api<Snapshot[]>(path + '/snapshots?limit=100'), 2200);
  const orderedSnapshots = [...(snapshots.data ?? [])].sort((left, right) => right.created_at.localeCompare(left.created_at));
  const snapshot = orderedSnapshots.find(value => String(value.id) === snapshotId) ?? orderedSnapshots[0];
  const run = snapshot?.run_id;
  const summary = useResource(run ? String(run) : null, () => api<Overview>(runPath(run!) + '/overview'));
  const openCount = summary.data?.case_count;
  const isDemo = merchant?.source_label.toUpperCase().replaceAll(' ', '_') === 'SYNTHETIC_DEMO';

  useEffect(() => {
    document.documentElement.dataset.appearance = theme;
    document.documentElement.dataset.accent = accent;
    localStorage.setItem('tallyvro.theme', theme);
    localStorage.setItem('tallyvro.accent', accent);
    return () => {
      delete document.documentElement.dataset.appearance;
      delete document.documentElement.dataset.accent;
    };
  }, [theme, accent]);

  useEffect(() => {
    const change = () => { setPage(readPage()); setPayout(undefined); setCaseId(undefined); };
    window.addEventListener('hashchange', change);
    return () => window.removeEventListener('hashchange', change);
  }, []);
  function selectPage(value: Page) {
    setPage(value);
    setPayout(undefined);
    setCaseId(undefined);
    history.replaceState(null, '', '#/' + value);
  }
  function editScope(id: string | EntityId, type: 'merchant' | 'snapshot') {
    if (type === 'merchant') {
      setMerchantId(String(id)); setSnapshotId(''); setDemoFeedback('');
      setPayout(undefined); setCaseId(undefined);
    } else {
      setSnapshotId(String(id)); setCaseId(undefined);
    }
  }
  function openPayout(id: string) {
    setPage('payouts');
    history.replaceState(null, '', '#/payouts');
    setCaseId(undefined);
    setPayout(id);
    window.scrollTo({ top: 0 });
  }
  function loadDemo(stage: 'initial' | 'adjustment') {
    void action.run(async () => {
      const result = await post<{snapshot_id: EntityId; run_id: EntityId}>(path + '/demo', {stage});
      setSnapshotId(String(result.snapshot_id));
      setDemoFeedback(stage === 'initial' ? 'Initial demo snapshot loaded.' : 'Adjustment snapshot loaded. The original snapshot is still available.');
      snapshots.reload();
      selectPage('overview');
    });
  }

  const heading = payout ? 'Payout ' + payout : caseId ? 'Case investigation' : titles[page][0];
  return <div className="workspace" onPointerMove={moveGlassLight}>
    <SkipLink>Skip to workspace</SkipLink>
    <aside className="rail">
      <div className="rail-heading"><Logo/><span>Reconciliation desk</span></div>
      <nav aria-label="Workspace navigation">{pages.map(item => <button key={item} onClick={() => selectPage(item)}
        className={item === page ? 'active' : ''} aria-current={item === page ? 'page' : undefined}><Icon name={item}/><span>{item === 'investigate' ? 'Investigate' : label(item)}</span></button>)}</nav>
      <div className="rail-account"><span>{user.email}</span><button onClick={() => void action.run(async () => { await post('/auth/logout'); onLogout(); })}><Icon name="logout"/> Sign out</button></div>
    </aside>
    <div className="workspace-body">
      <header className="workspace-bar">
        <div className="workspace-scope">
          <label>Merchant<select value={merchant?.id ?? ''} disabled={!merchants.data?.length} onChange={event => editScope(event.target.value, 'merchant')}>
            {!merchants.data?.length && <option value="">No merchants</option>}{merchants.data?.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select></label>
          <button className="icon-button scope-control" onClick={() => setConfiguration(true)} aria-label="Manage merchants"><Icon name="plus"/></button>
          <label>Snapshot<select value={snapshot?.id ?? ''} disabled={!orderedSnapshots.length} onChange={event => editScope(event.target.value, 'snapshot')}>
            {!orderedSnapshots.length && <option value="">No snapshots</option>}{orderedSnapshots.map(item => <option key={item.id} value={item.id}>{item.label}{item.incomplete ? ' (incomplete)' : ''}</option>)}
          </select></label>
        </div>
        <div className="actions workspace-tools">
          {merchant && <span className="source-label">{(snapshot?.source_label ?? merchant.source_label).replace('USER_PROVIDED', 'USER-PROVIDED').replaceAll('_', ' ').toUpperCase()}</span>}
          <button className="dui-btn dui-btn-outline" onClick={() => { summary.reload(); setPopup('alerts'); }}>Alerts{openCount ? ` (${openCount})` : ''}</button>
          <button className="dui-btn dui-btn-outline" onClick={() => setPopup('appearance')}>Appearance</button>
        </div>
      </header>
      <main id="workspace-main" className="content" tabIndex={-1}>
        {(payout || caseId) && <button className="text-button back" onClick={() => selectPage(payout ? 'payouts' : 'cases')}>← Back to {payout ? 'payouts' : 'cases'}</button>}
        <div className="page-heading" key={page}>
          <div><h1>{heading}</h1><p>{payout ? `${snapshot?.label ?? ''} · INR · Asia/Kolkata` : caseId ? 'Reviewer notes and resolution' : titles[page][1]}</p></div>
          {isDemo && page === 'overview' && <div className="actions demo-actions"><button disabled={action.busy} onClick={() => loadDemo('initial')}>Load initial demo</button><button disabled={action.busy || !snapshot} onClick={() => loadDemo('adjustment')}>Load adjustment</button></div>}
        </div>
        {(page === 'overview' || payout) && <label className="inline-field help-language">Explanation language
          <select className="dui-select" value={hinglish ? 'hinglish' : 'english'} onChange={event => {
            setHinglish(event.target.value === 'hinglish');
            localStorage.setItem('tallyvro.helpLanguage', event.target.value);
          }}><option value="english">English</option><option value="hinglish">Hinglish</option></select>
        </label>}
        {page === 'overview' && <button className="dui-btn dui-btn-outline tutorial-launch" onClick={() => setShowWalkthrough(true)}>
          {hinglish ? 'Screenshots ke saath demo seekhiye' : 'Learn the demo with screenshots'}
        </button>}
        {showWalkthrough && <Walkthrough hinglish={hinglish} close={() => setShowWalkthrough(false)}/>}
        {page === 'overview' && <details className="panel beginner-guide" lang={hinglish ? 'hi-Latn' : 'en'}>
          <summary>{hinglish ? 'Pehli baar? Dekho app kaise kaam karti hai' : 'New here? See how this works'}</summary>
          <p>{hinglish ? 'Ye app check karti hai ki bank mein jitne paise aane the, utne aaye ya nahi.' : 'This app checks whether the money that should reach your bank actually arrived.'}</p>
          <ol className="guide-steps">
            <li><strong>{hinglish ? 'Records chuno' : 'Pick your records'}</strong><span>{hinglish ? 'Upar Snapshot se saved records ka set chuno.' : 'Choose a saved set of records under Snapshot at the top.'}</span></li>
            <li><strong>{hinglish ? 'Paise compare karo' : 'Check the money'}</strong><span>{hinglish ? 'Ek bank transfer kholo aur dekho kitna aana tha aur kitna aaya.' : 'Open a bank transfer to see how much should have arrived and how much did.'}</span></li>
            <li><strong>{hinglish ? 'Proof dekho' : 'Open the proof'}</strong><span>{hinglish ? 'Neeche original file ki rows kholo aur dekho numbers kahan se aaye.' : 'Open a row from the original files to see where the numbers came from.'}</span></li>
          </ol>
          <div className="actions guide-actions">
            {isDemo && run && <button className="primary" onClick={() => openPayout('S104')}>{hinglish ? 'Example S104 kholo' : 'Open sample payout S104'}</button>}
            {run && <button onClick={() => selectPage('payouts')}>{hinglish ? 'Bank transfers dekho' : 'See payouts'}</button>}
            {!isDemo && <button onClick={() => selectPage('imports')}>{hinglish ? 'Files upload karo' : 'Open imports'}</button>}
          </div>
        </details>}
        {action.error && <Notice error={action.error}/>}
        {demoFeedback && page === 'overview' && <Notice>{demoFeedback}</Notice>}
        {merchants.loading && <Notice>Loading merchants…</Notice>}
        {merchants.error && <Notice error={merchants.error} retry={merchants.reload}/>}
        {merchants.data?.length === 0 && <Notice>Create a merchant to stage a dataset. <button onClick={() => setConfiguration(true)}>Manage merchants</button></Notice>}
        {merchant && <>
          {snapshots.error && <Notice error={snapshots.error} retry={snapshots.reload}/>}
          {snapshot?.incomplete && <Notice>Incomplete dataset · this snapshot contains reviewed validation issues.</Notice>}
          {page === 'imports' && <ImportsPage key={merchant.id} merchant={merchant} refresh={id => { if (id) editScope(id, 'snapshot'); snapshots.reload(); }}/>}
          {page === 'documents' && <DocumentsPage key={merchant.id + snapshot?.id} merchant={merchant} snapshot={snapshot}/>}
          {page === 'investigate' && snapshot && run && <ConversationPanel key={snapshot.id} merchant={merchant} snapshot={snapshot} snapshots={orderedSnapshots}/>}
          {caseId && run && <CaseDetail key={caseId} caseId={caseId}/>}
          {page === 'overview' && run && <OverviewPage key={run} run={run} summary={summary} hinglish={hinglish} openPayout={openPayout} openCases={() => selectPage('cases')}/>}
          {page === 'payouts' && run && snapshot && (payout ?
            <PayoutPage key={run + ':' + payout} run={run} reference={payout} merchant={merchant} snapshot={snapshot} snapshots={orderedSnapshots} hinglish={hinglish}/> :
            <PayoutTable key={run} run={run} openPayout={openPayout}/>)}
          {page === 'cases' && run && !caseId && <CasesPage key={run} run={run} openPayout={openPayout} openCase={setCaseId}/>}
          {!['imports','documents'].includes(page) && !run && (snapshot ?
            <StartRun key={snapshot.id} merchant={merchant} snapshot={snapshot} refresh={snapshots.reload}/> :
            <Notice>{snapshots.loading ? 'Loading snapshots…' : 'Publish a dataset snapshot to start reconciliation.'} {!snapshots.loading && <button onClick={() => selectPage('imports')}>Open imports</button>}</Notice>)}
        </>}
      </main>
      <footer className="workspace-footer"><span>TALLYVRO</span><span>{snapshot ? `Snapshot published ${date(snapshot.created_at)} · Asia/Kolkata` : 'Every number traceable.'}</span></footer>
    </div>
    {popup === 'appearance' && <Drawer title="Appearance" close={() => setPopup(undefined)}>
      <div className="panel-form">
        <label>Theme<select className="dui-select" value={theme} onChange={event => setTheme(event.target.value === 'light' ? 'light' : 'dark')}>
          <option value="dark">Dark</option><option value="light">Light</option>
        </select></label>
        <label>Accent<select className="dui-select" value={accent} onChange={event => setAccent(event.target.value === 'gold' ? 'gold' : 'mint')}>
          <option value="mint">Mint</option><option value="gold">Gold</option>
        </select></label>
      </div>
    </Drawer>}
    {popup === 'alerts' && <Drawer title={hinglish ? 'Kya check karna hai' : 'What needs attention'} close={() => setPopup(undefined)}>
      {!run && <Notice>{hinglish ? 'Pehle records ka set chuniye aur check chalaiye.' : 'Choose a set of records and run the check to see alerts.'}</Notice>}
      {run && summary.loading && <Notice>Checking records…</Notice>}
      {run && summary.error && <Notice error={summary.error} retry={summary.reload}/>}
      {run && openCount !== undefined && <div className={`dui-alert ${openCount ? 'dui-alert-warning' : 'dui-alert-success'}`} role="status">
        {hinglish ? `${openCount} cheezein review ke liye baaki hain.` : `${openCount} open items to review.`}
      </div>}
      {snapshot?.incomplete && <p>{hinglish ? 'Kuch records adhure hain.' : 'Some source records are incomplete.'}</p>}
      {run && summary.data && BigInt(summary.data.difference_minor) !== 0n && <p>
        {hinglish ? 'Link kiye bank deposits ka kul farq' : 'Net difference for linked bank deposits'} · {amount(summary.data.difference_minor)}
      </p>}
      {!!openCount && <button className="dui-btn dui-btn-primary" onClick={() => { setPopup(undefined); selectPage('cases'); }}>
        {hinglish ? 'Review list kholiye' : 'Open review list'}
      </button>}
    </Drawer>}
    {configuration && <MerchantDrawer merchant={merchant} close={() => setConfiguration(false)} completed={id => {
      merchants.reload();
      if (id !== merchant?.id) editScope(id, 'merchant');
      setConfiguration(false);
    }}/>}
  </div>;
}

function MerchantDrawer({merchant, close, completed}: {merchant?: Merchant; close: () => void; completed: (id: EntityId) => void}) {
  const [reference, setReference] = useState('');
  const [name, setName] = useState('');
  const [source, setSource] = useState('USER_PROVIDED');
  const [newMerchant, setNewMerchant] = useState(!merchant);
  const [currentName, setCurrentName] = useState(merchant?.name ?? '');
  const action = useAction();
  function save(event: FormEvent) {
    event.preventDefault();
    void action.run(async () => {
      const value = newMerchant ? await post<Merchant>('/merchants', { ref: reference.trim(), name: name.trim(), source_label: source }) :
        await api<Merchant>(merchantPath(merchant!.id), { method: 'PATCH', body: JSON.stringify({name: currentName.trim()}) });
      completed(value?.id ?? merchant!.id);
    });
  }
  return <Drawer title="Manage merchants" close={close}>
    {merchant && <div className="actions"><button className={!newMerchant ? 'primary' : ''} onClick={() => setNewMerchant(false)}>Edit current merchant</button><button className={newMerchant ? 'primary' : ''} onClick={() => setNewMerchant(true)}>Add merchant</button></div>}
    <form className="panel-form" onSubmit={save}>
      {newMerchant ? <><label>Merchant reference<input value={reference} onChange={event => setReference(event.target.value)} required maxLength={64} pattern="[A-Za-z0-9_\\-]+"/></label>
      <label>Merchant name<input value={name} onChange={event => setName(event.target.value)} required maxLength={120}/></label>
      <label>Data classification<select value={source} onChange={event => setSource(event.target.value)}><option value="USER_PROVIDED">User-provided</option><option value="TEST_MODE">Test mode</option></select></label></> :
      <label>Merchant name<input value={currentName} onChange={event => setCurrentName(event.target.value)} required maxLength={120}/></label>}
      {action.error && <Notice error={action.error}/>}
      <button className="primary" disabled={action.busy} >{newMerchant ? 'Create merchant' : 'Save merchant name'}</button>
    </form>
  </Drawer>;
}
