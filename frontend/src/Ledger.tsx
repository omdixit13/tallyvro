import { useState, type FormEvent } from 'react';
import { amount, api, date, exportPath, merchantPath, payoutPath, post, runPath, label, type Case, type EvidenceRow,
  type EntityId, type Job, type Merchant, type Overview, type Payout, type PayoutDetail, type Snapshot } from './api';
import { ConversationPanel } from './Documents';
import { Breakdown } from './Breakdown';
import { Drawer, Icon, Notice, PanelTitle, Status, useAction, useResource } from './ui';

type OpenPayout = (reference: string) => void;

export function OverviewPage({ run, summary, hinglish, openPayout, openCases }: {
  run: EntityId; summary: ReturnType<typeof useResource<Overview>>; hinglish: boolean;
  openPayout: OpenPayout; openCases: () => void;
}) {
  const data = summary.data;
  const total = data?.payout_count ?? 0;
  const matched = data?.matched_count ?? 0;
  return <>
    {summary.loading && <Notice>Calculating snapshot totals…</Notice>}
    {summary.error && <Notice error={summary.error} retry={summary.reload}/>}
    {data && <section className="panel match-story" aria-labelledby="match-story-title" lang={hinglish ? 'hi-Latn' : 'en'}>
      <div className="match-ring" aria-hidden="true" style={{background: total
        ? `conic-gradient(var(--accent-dark) ${matched / total * 100}%, var(--line) 0)`
        : 'var(--line)'}}><span>{total ? `${matched}/${total}` : '—'}</span></div>
      <div>
        <h2 id="match-story-title">{hinglish ? 'Kitne transfers theek mile?' : 'How many transfers matched?'}</h2>
        <p>{total ? (hinglish ? `${total} mein se ${matched} transfers ka amount bank se match hua.` :
          `${matched} of ${total} transfers arrived with the expected amount.`) :
          (hinglish ? 'Is set mein abhi koi transfer nahi hai.' : 'There are no transfers in this set of records.')}</p>
        {matched < total && <p>{hinglish ? 'Baaki transfers mein amount alag ho sakta hai, ya bank entry confirm nahi hui.' :
          'For the rest, the amount may differ or the bank deposit may still need checking.'}</p>}
        <details>
          <summary>{hinglish ? 'Technical details dekhiye' : 'See the technical details'}</summary>
          <p>Exact payout matches ÷ all payouts in the selected snapshot. Review cases may also cover orders and bank entries.</p>
        </details>
      </div>
    </section>}
    {data && <div className="metrics" aria-label="Snapshot totals">
      <Metric title="Expected payouts" value={amount(data.expected_minor)} detail={`${data.payout_count} payouts in this run`}/>
      <Metric title="Linked bank credits" value={amount(data.bank_minor)} detail={`${data.matched_count} exact ${data.matched_count === 1 ? 'match' : 'matches'}`}/>
      <Metric title="Recorded difference" value={amount(data.difference_minor)} detail="Explicit matches with recorded amounts" highlight={data.difference_minor !== 0}/>
      <Metric title="Open cases" value={String(data.case_count)} detail={<button className="text-button" onClick={openCases}>Review cases <Icon name="arrow"/></button>}/>
    </div>}
    <PayoutTable run={run} openPayout={openPayout}/>
  </>;
}

function Metric({ title, value, detail, highlight }: {title: string; value: string; detail: React.ReactNode; highlight?: boolean}) {
  return <div className={'metric' + (highlight ? ' alert' : '')}><span>{title}</span><strong>{value}</strong><small>{detail}</small></div>;
}

export function PayoutTable({ run, openPayout }: {run: EntityId; openPayout: OpenPayout}) {
  const [page, setPage] = useState(0);
  const [filter, setFilter] = useState('');
  const query = new URLSearchParams({ limit: '25', offset: String(page * 25) });
  if (filter) query.set('status', filter);
  const rows = useResource(run + query.toString(), () => api<Payout[]>(runPath(run) + '/payouts?' + query));
  return <section className="panel">
    <PanelTitle title="Payout ledger" detail="Compare movements assigned by the provider with the credits in this snapshot." action={
      <label className="inline-field">Status<select value={filter} onChange={event => { setFilter(event.target.value); setPage(0); }}>
        <option value="">All statuses</option>{['MATCHED', 'DIFFERENCE', 'UNMATCHED', 'AMBIGUOUS', 'INCOMPLETE_DATA', 'REVIEW_REQUIRED'].map(status => <option key={status} value={status}>{label(status)}</option>)}
      </select></label>
    }/>
    {rows.loading && <Notice>Loading payout ledger…</Notice>}
    {rows.error && <Notice error={rows.error} retry={rows.reload}/>}
    {rows.data && (rows.data.length ? <div className="table-scroll" tabIndex={0} aria-label="Scrollable payout ledger"><table>
      <thead><tr><th scope="col">Payout</th><th scope="col">Status</th><th scope="col" className="number">Expected</th><th scope="col" className="number">Bank credit</th><th scope="col" className="number">Difference</th><th scope="col">Event date</th></tr></thead>
      <tbody>{rows.data.map(row => <tr key={row.payout_id}><th scope="row"><button className="record-link" onClick={() => openPayout(row.payout_id)}>{row.payout_id}<Icon name="chevron"/></button></th>
        <td><Status value={row.status}/></td><td className="number">{amount(row.expected_minor)}</td><td className="number">{amount(row.bank_minor)}</td><td className={'number' + (row.difference_minor ? ' discrepancy' : '')}>{amount(row.difference_minor)}</td><td>{date(row.event_at)}</td>
      </tr>)}</tbody>
    </table></div> : <Notice>No payouts in this view.</Notice>)}
    <div className="pagination"><button disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page + 1}</span><button disabled={(rows.data?.length ?? 0) < 25} onClick={() => setPage(page + 1)}>Next</button></div>
  </section>;
}

export function CasesPage({ run, openPayout, openCase }: {run: EntityId; openPayout: OpenPayout; openCase: (id: EntityId) => void}) {
  const [page, setPage] = useState(0);
  const rows = useResource(run + ':' + page, () => api<Case[]>(runPath(run) + '/cases?limit=25&offset=' + page * 25));
  return <section className="panel">
    <PanelTitle title="Case queue" detail="Review exceptions and record your decision."/>
    {rows.loading && <Notice>Loading investigation cases…</Notice>}
    {rows.error && <Notice error={rows.error} retry={rows.reload}/>}
    {rows.data && (rows.data.length ? <div className="table-scroll" tabIndex={0} aria-label="Scrollable case queue"><table><thead><tr><th>Subject</th><th>Type</th><th>Status</th><th>Summary</th><th>Action</th></tr></thead>
    <tbody>{rows.data.map(row => <tr key={row.id}><th scope="row" className="mono">{row.subject_ref}</th><td>{label(row.kind)}</td>
      <td><Status value={row.status}/></td><td>{row.summary}</td><td><button className="text-button" onClick={() => {
        if (row.kind === 'PAYOUT') openPayout(row.subject_ref);
        else openCase(row.id);
      }}>Open case <Icon name="arrow"/></button></td></tr>)}</tbody></table></div> : <Notice>No investigation cases in this run.</Notice>)}
    <div className="pagination"><button disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page + 1}</span><button disabled={(rows.data?.length ?? 0) < 25} onClick={() => setPage(page + 1)}>Next</button></div>
  </section>;
}

export function PayoutPage({ run, reference, merchant, snapshot, snapshots, hinglish }: {
  run: EntityId; reference: string; merchant: Merchant; snapshot: Snapshot; snapshots: Snapshot[];
  hinglish: boolean;
}) {
  const [row, setRow] = useState<EvidenceRow>();
  const detailPath = payoutPath(run, reference);
  const data = useResource(detailPath, () => api<PayoutDetail>(detailPath));
  const [sourcePage, setSourcePage] = useState(0);
  const sourcePath = sourcePage > 0 ? payoutPath(run, reference) + '?limit=100&offset=' + sourcePage * 100 : null;
  const paged = useResource(sourcePath, () => api<PayoutDetail>(sourcePath!));
  if (data.loading) return <Notice>Loading payout evidence…</Notice>;
  if (data.error) return <Notice error={data.error} retry={data.reload}/>;
  const payout = data.data;
  if (!payout) return null;
  const sources = sourcePage > 0 ? paged.data : payout;
  const ordered = [...payout.groups].sort((left, right) => {
    const order = ['CAPTURE', 'REFUND', 'FEE', 'ADJUSTMENT'];
    return order.indexOf(left.event_type.toUpperCase()) - order.indexOf(right.event_type.toUpperCase());
  });
  const expression = ordered.map((entry, index) => {
    const value = BigInt(entry.amount_minor);
    const absolute = amount(value < 0n ? -value : value, '');
    if (!index) return value < 0n ? '−' + absolute : absolute;
    return (value < 0n ? ' − ' : ' + ') + absolute;
  }).join('');
  const difference = payout.difference_minor == null ? null : BigInt(payout.difference_minor);
  const expected = BigInt(payout.expected_minor);
  const received = payout.bank_minor == null ? null : BigInt(payout.bank_minor);
  const low = expected < 0n ? expected : 0n;
  const high = [expected, received ?? 0n, 0n].reduce((max, item) => item > max ? item : max);
  const span = high - low || 1n;
  const position = (value: bigint) => Number((value - low) * 10000n / span) / 100;
  const gap = difference === null ? null : amount(difference < 0n ? -difference : difference);
  return <>
    <section className="panel plain-result" aria-labelledby="plain-result-title" lang={hinglish ? 'hi-Latn' : 'en'}>
      <div>
        <h2 id="plain-result-title">{hinglish ? 'Bank mein kitne paise aaye?' : 'How much reached the bank?'}</h2>
        <div className="money-chart">
          {[{ title: hinglish ? 'Kitna aana tha' : 'Should have arrived', value: expected },
            { title: hinglish ? 'Bank mein kitna aaya' : 'Actually arrived', value: received }].map(({title, value}) => (
            <div className="money-row" key={title}>
              <span>{title}</span><strong>{value === null ? (hinglish ? 'Pata nahi' : 'Unknown') : amount(value)}</strong>
              {value !== null && <div className="money-track" aria-hidden="true">
                <i style={{left: `${Math.min(position(0n), position(value))}%`, width: `${Math.abs(position(value) - position(0n))}%`}}/>
              </div>}
            </div>
          ))}
        </div>
        <p>{difference === null
          ? (hinglish ? 'Bank ke records mein ek pakka match nahi mila.' : 'We could not confirm which bank deposit to compare.')
          : difference === 0n
            ? (hinglish ? 'Jitna aana tha, utna hi aaya.' : 'The bank received the full expected amount.')
            : (hinglish
              ? `Bank mein ${gap} ${difference > 0n ? 'kam' : 'zyada'} aaye. Abhi ke records se wajah pata nahi chali.`
              : `The bank received ${gap} ${difference > 0n ? 'less' : 'more'} than expected. The records do not explain why.`)}</p>
        {payout.status === 'INCOMPLETE_DATA' && <p>{hinglish ? 'Kuch records adhure hain, toh ye result badal sakta hai.' : 'Some records are incomplete, so this result may change.'}</p>}
      </div>
      <details>
        <summary>{hinglish ? 'Kaise pata chala kitna aana tha?' : 'How do we know what should have arrived?'}</summary>
        <p>{hinglish ? 'Customer payments jodo. Wapas kiye paise aur fees ghatao. File mein koi correction hai toh use bhi count karo.' : 'Add the money customers paid. Subtract money returned to customers and fees. Include any corrections recorded in the file.'}</p>
      </details>
    </section>
    {ordered.length > 0 && <Breakdown key={detailPath} entries={ordered} hi={hinglish}/>}
    <div className="metrics payout-metrics">
      <Metric title="Expected payout" value={amount(payout.expected_minor)} detail="Sum of signed provider events"/>
      <Metric title="Bank credit" value={amount(payout.bank_minor)} detail={payout.bank_minor == null ? 'No uniquely matched credit' : 'Credit matched by payout reference'}/>
      <Metric title="Difference" value={amount(payout.difference_minor)} detail="Expected less matched bank credit" highlight={Boolean(payout.difference_minor)}/>
      <div className="metric"><span>Match status</span><Status value={payout.status}/><small>{payout.rationale}</small></div>
    </div>
    <div className="investigation-grid">
      <div className="section-stack">
        <section className="panel ledger-proof">
          <PanelTitle title="Payout calculation" detail={`INR · Rule ${payout.rule_version}`} action={payout.evidence_bundle_id && <a className="button" href={exportPath(payout.evidence_bundle_id)} download><Icon name="down"/> Export evidence</a>}/>
          <div className="calculation" aria-label="Exact payout calculation">
            {expression && <p>{expression} = {amount(payout.expected_minor, '')}</p>}
            {payout.bank_minor != null && <p className={payout.difference_minor ? 'discrepancy' : ''}>{amount(payout.expected_minor, '')} − {amount(payout.bank_minor, '')} = {amount(payout.difference_minor, '')}</p>}
            {!expression && payout.bank_minor == null && <p>There are no contributing amounts in this view.</p>}
          </div>
          <div className="breakdown">{ordered.map(group => <div key={group.event_type}><span>{label(group.event_type)}</span><strong className="mono">{amount(group.amount_minor)}</strong></div>)}</div>
        </section>
        <section className="panel">
          <PanelTitle title="Source records" detail="Open a record to see its original CSV fields."/>
          {paged.loading && <Notice>Loading source rows…</Notice>}
          {paged.error && <Notice error={paged.error} retry={paged.reload}/>}
          {sources && (sources.events.length || sources.bank.length ? <div className="table-scroll source-table" tabIndex={0} aria-label="Scrollable payout source records"><table><thead><tr><th>Record</th><th>Source</th><th className="number">Amount</th><th>CSV record</th></tr></thead>
            <tbody>{[...sources.events, ...sources.bank].map(source => <tr key={source.id}><th scope="row"><button className="record-link" onClick={() => setRow(source)}>{source.business_id}<Icon name="link"/></button></th><td>{source.event_type ? label(source.event_type) : 'Bank credit'}</td><td className="number">{amount(source.amount_minor)}</td><td>{source.filename} · {source.row_number}</td></tr>)}</tbody>
          </table></div> : <Notice>No source records were included in this result.</Notice>)}
          {(sourcePage > 0 || (sources?.events.length ?? 0) >= 100 || (sources?.bank.length ?? 0) >= 100) && <div className="pagination"><button disabled={!sourcePage} onClick={() => setSourcePage(sourcePage - 1)}>Previous</button><span>Page {sourcePage + 1}</span><button disabled={(sources?.events.length ?? 0) < 100 && (sources?.bank.length ?? 0) < 100} onClick={() => setSourcePage(sourcePage + 1)}>Next</button></div>}
        </section>
        {payout.case_id && <CaseDetail caseId={payout.case_id}/>}
      </div>
      <ConversationPanel merchant={merchant} snapshot={snapshot} snapshots={snapshots} payout={reference}/>
    </div>
    {row && <Drawer title={row.business_id} close={() => setRow(undefined)}>
      <p>{label(payout.source_label)} · {row.currency} · {date(row.occurred_at)} (Asia/Kolkata)</p>
      <dl className="details"><dt>Source file</dt><dd>{row.filename}</dd><dt>SHA-256</dt><dd className="mono">{row.sha256}</dd><dt>Logical CSV record</dt><dd>{row.row_number}</dd><dt>Physical lines</dt><dd>{row.line_start}–{row.line_end}</dd><dt>Normalized record</dt><dd className="mono">{row.id}</dd><dt>Snapshot</dt><dd className="mono">{payout.snapshot_id}</dd></dl>
      <h3>Original CSV fields</h3><dl className="details">{Object.entries(row.raw).map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value ?? '—'}</dd></div>)}</dl>
    </Drawer>}
  </>;
}

export function CaseDetail({ caseId }: {caseId: EntityId}) {
  const query = useResource(String(caseId), () => api<Case>('/cases/' + caseId));
  const action = useAction();
  const [body, setBody] = useState('');
  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const submit = (event.nativeEvent as SubmitEvent).submitter;
    const resolution = submit?.getAttribute('name') === 'resolve';
    if (!body.trim()) return;
    if (resolution && !window.confirm('Resolve this investigation with the decision you entered?')) return;
    void action.run(async () => {
      await post('/cases/' + caseId + (resolution ? '/resolve' : '/notes'), {body: body.trim()});
      setBody('');
      query.reload();
    });
  }
  const data = query.data;
  return <section className="panel">
    <PanelTitle title="Investigation timeline" detail={data?.summary} action={data && <Status value={data.status}/>}/>
    {query.loading && <Notice>Loading case history…</Notice>}
    {query.error && <Notice error={query.error} retry={query.reload}/>}
    {data && <>
      {data.notes?.length ? <ol className="timeline">{data.notes.map(note => <li key={note.id}><small>{note.kind ? label(note.kind) + ' · ' : ''}{date(note.created_at)}{note.author && ' · ' + note.author}</small><p>{note.body}</p></li>)}</ol> : <Notice>No reviewer notes recorded.</Notice>}
      <form className="panel-form" onSubmit={save}>
        <label>Reviewer note or decision<textarea rows={3} maxLength={2000} required value={body} onChange={event => setBody(event.target.value)}/></label>
        {action.error && <Notice error={action.error}/>}
        <div className="actions"><button disabled={action.busy || !body.trim()}>Add note</button>{data.status !== 'RESOLVED' && <button name="resolve" className="primary" disabled={action.busy || !body.trim()}>Resolve case</button>}</div>
      </form>
    </>}
  </section>;
}

export function StartRun({ merchant, snapshot, refresh }: { merchant: Merchant; snapshot: Snapshot; refresh: () => void }) {
  const action = useAction();
  const [jobId, setJobId] = useState<EntityId>();
  const path = jobId == null ? null : '/jobs/' + jobId;
  const job = useResource(path, () => api<Job>(path!), 1200);
  const failed = job.data?.state === 'FAILED';
  return <Notice>
    <p>{job.data ? `Reconciliation ${label(job.data.state).toLowerCase()} · ${job.data.processed} processed${job.data.total == null ? '' : ' of ' + job.data.total}` : jobId ? 'Reconciliation queued.' : 'This snapshot is ready for reconciliation.'}</p>
    {action.error && <p role="alert">{action.error}</p>}
    {job.data?.error_message && <p role="alert">{job.data.error_message}</p>}
    {(!jobId || failed) && <button className="primary" disabled={action.busy} onClick={() => void action.run(async () => {
      const runPath = merchantPath(merchant.id) + '/snapshots/' + snapshot.id + '/runs';
      const request = await api<Job>(runPath, {method: 'POST', headers: failed ? {'Idempotency-Key': 'retry:' + jobId} : {}});
      setJobId(request.id); refresh();
    })}>{failed ? 'Retry reconciliation' : 'Run reconciliation'}</button>}
  </Notice>;
}
