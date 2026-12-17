import { useState, type FormEvent } from 'react';
import { api, date, label, merchantPath, post, type EntityId, type Merchant, type Import, type ImportRow, type Job } from './api';
import { Drawer, Icon, Notice, PanelTitle, Status, useAction, useResource } from './ui';

export function ImportsPage({ merchant, refresh }: {merchant: Merchant; refresh: (snapshotId?: EntityId) => void}) {
  const path = merchantPath(merchant.id);
  const imports = useResource(path, () => api<Import[]>(path + '/imports?limit=100'), 1800);
  const [selected, setSelected] = useState<EntityId[]>([]);
  const [source, setSource] = useState('orders');
  const [file, setFile] = useState<File>();
  const [fileInput, setFileInput] = useState(0);
  const [snapshotLabel, setSnapshotLabel] = useState('');
  const [approveIncomplete, setApproveIncomplete] = useState(false);
  const [reviewNote, setReviewNote] = useState('');
  const [activeImport, setActiveImport] = useState<Import>();
  const [feedback, setFeedback] = useState('');
  const synthetic = merchant.source_label === 'SYNTHETIC_DEMO';
  const upload = useAction();
  const publish = useAction();
  const chosen = (imports.data ?? []).filter(item => selected.includes(item.id));
  const incomplete = chosen.some(row => row.invalid_rows || row.conflict_rows);
  const canPublish = chosen.length > 0 && (!incomplete || (approveIncomplete && reviewNote.trim().length > 0));

  function uploadFile(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    void upload.run(async () => {
      const form = new FormData();
      form.append('file', file);
      form.append('source', source);
      form.append('schema_version', '1');
      const result = await post<Import>(path + '/imports', form);
      setFeedback(result.status === 'QUEUED' || result.status === 'RUNNING'
        ? `Upload accepted. Validation queued for ${result.filename ?? file.name}.`
        : `Upload recorded for ${result.filename ?? file.name}. See its validation status below.`);
      setFile(undefined);
      setFileInput(value => value + 1);
      imports.reload();
    });
  }

  function publishSnapshot(event: FormEvent) {
    event.preventDefault();
    if (!canPublish) return;
    void publish.run(async () => {
      const snapshot = await post<{id: EntityId}>(path + '/snapshots', {
        label: snapshotLabel.trim(), import_ids: chosen.map(item => item.id),
        accept_incomplete: Boolean(incomplete && approveIncomplete), review_note: reviewNote.trim() || null,
      });
      setFeedback('Snapshot published. Open the overview to run reconciliation.');
      setSelected([]);
      setSnapshotLabel('');
      setApproveIncomplete(false);
      setReviewNote('');
      refresh(snapshot.id);
    });
  }

  return <div className="section-stack">
    <div className="form-grid">
      <section className="panel">
        <PanelTitle title="Stage a CSV" detail="Use the canonical schema version 1 for orders, provider events or bank credits."/>
        {synthetic ? <Notice>Choose a user-provided or test-mode merchant to stage external files. Synthetic source rows are available in the import history.</Notice> : <form className="panel-form" onSubmit={uploadFile}>
          <label>Source type<select value={source} onChange={event => setSource(event.target.value)}><option value="orders">Orders</option><option value="events">Provider events</option><option value="bank">Bank credits</option></select></label>
          <label>CSV file<input key={fileInput} type="file" accept=".csv,text/csv" required onChange={event => setFile(event.target.files?.[0])}/></label>
          {upload.error && <Notice error={upload.error}/>}
          <button className="primary" disabled={!file || upload.busy}><Icon name="imports"/> {upload.busy ? 'Uploading…' : 'Stage CSV'}</button>
        </form>}
      </section>
      <section className="panel">
        <PanelTitle title="Publish snapshot" detail="Select validated files below. A published snapshot keeps its original membership."/>
        <form className="panel-form" onSubmit={publishSnapshot}>
          <label>Snapshot name<input value={snapshotLabel} onChange={event => setSnapshotLabel(event.target.value)} required maxLength={100} placeholder="e.g. November settlement batch"/></label>
          {incomplete && <>
            <label className="checkbox"><input type="checkbox" checked={approveIncomplete} onChange={event => setApproveIncomplete(event.target.checked)}/> Publish with an incomplete-data warning</label>
            <label>Review note<textarea required value={reviewNote} onChange={event => setReviewNote(event.target.value)} maxLength={2000} rows={2}/></label>
          </>}
          {publish.error && <Notice error={publish.error}/>}
          <button className="primary" disabled={publish.busy || !canPublish || !snapshotLabel.trim()}>{publish.busy ? 'Publishing…' : `Publish snapshot (${chosen.length} files)`}</button>
        </form>
      </section>
    </div>
    {feedback && <Notice>{feedback}</Notice>}
    <section className="panel">
      <PanelTitle title="Import history" detail="Open a file to review its original rows and validation outcomes."/>
      {imports.loading && <Notice>Loading import history…</Notice>}
      {imports.error && <Notice error={imports.error} retry={imports.reload}/>}
      {imports.data && (imports.data.length ? <div className="table-scroll" tabIndex={0} aria-label="Scrollable import history"><table>
        <thead><tr><th>Select</th><th>File</th><th>Source</th><th>Status</th><th className="number">Rows</th><th className="number">Invalid</th><th className="number">Repeated</th><th className="number">Conflicts</th><th>Uploaded</th></tr></thead>
        <tbody>{imports.data.map(item => <tr key={item.id}>
          <td><input type="checkbox" aria-label={`Select ${item.filename}`} checked={selected.includes(item.id)} disabled={item.status !== 'STAGED'} onChange={event => setSelected(previous => event.target.checked ? [...previous, item.id] : previous.filter(id => id !== item.id))}/></td>
          <th scope="row"><button className="record-link" onClick={() => setActiveImport(item)}>{item.filename}<Icon name="link"/></button>{item.file_error && <small className="field-error">{item.file_error}</small>}</th><td>{label(item.source)}</td><td><Status value={item.status}/></td>
          <td className="number">{item.total_rows}</td><td className="number">{item.invalid_rows}</td><td className="number">{item.duplicate_rows}</td><td className="number">{item.conflict_rows}</td><td>{date(item.created_at)}</td>
        </tr>)}</tbody>
      </table></div> : <Notice>No files have been staged for this merchant.</Notice>)}
    </section>
    {activeImport && <ImportDrawer merchant={merchant} item={imports.data?.find(entry => entry.id === activeImport.id) ?? activeImport} close={() => setActiveImport(undefined)}/>}
  </div>;
}

function ImportDrawer({ merchant, item, close }: {merchant: Merchant; item: Import; close: () => void}) {
  const [page, setPage] = useState(0);
  const path = merchantPath(merchant.id) + '/imports/' + item.id + '/rows';
  const busy = ['QUEUED', 'RUNNING', 'VALIDATING'].includes(item.status);
  const [errorsOnly, setErrorsOnly] = useState(false);
  const jobPath = '/jobs/' + item.job_id;
  const job = useResource(jobPath, () => api<Job>(jobPath), busy ? 1800 : undefined);
  const data = useResource(path + ':' + page + ':' + errorsOnly, () => api<ImportRow[]>(path + '?limit=25&offset=' + page * 25 + '&errors_only=' + errorsOnly), busy ? 1800 : undefined);
  return <Drawer title={item.filename} close={close}>
    <div className="inline"><Status value={item.status}/><span>{item.total_rows} logical records</span></div>
    {job.data && <p>Worker {label(job.data.state).toLowerCase()} · {job.data.processed} processed{job.data.total != null ? ' of ' + job.data.total : ''}</p>}
    {item.file_error && <Notice error={item.file_error}/>}
    <label className="checkbox"><input type="checkbox" checked={errorsOnly} onChange={event => { setErrorsOnly(event.target.checked); setPage(0); }}/> Show validation issues only</label>
    {data.loading && <Notice>Loading CSV records…</Notice>}
    {data.error && <Notice error={data.error} retry={data.reload}/>}
    {data.data?.length === 0 && <Notice>No row records available yet.</Notice>}
    {data.data?.map(row => <details className="raw-record" key={row.row_number}>
      <summary>Record {row.row_number} <Status value={row.outcome}/></summary>
      <p>Physical lines {row.line_start}{row.line_end !== row.line_start ? '–' + row.line_end : ''}</p>
      {row.error && <p className="discrepancy">{row.error}</p>}
      <dl className="details">{Object.entries(row.raw).map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value ?? '—'}</dd></div>)}</dl>
    </details>)}
    <div className="pagination"><button disabled={!page} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page + 1}</span><button disabled={(data.data?.length ?? 0) < 25} onClick={() => setPage(page + 1)}>Next</button></div>
  </Drawer>;
}
