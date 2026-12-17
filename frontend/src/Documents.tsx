import { useState, type FormEvent } from 'react';
import { api, date, exportPath, label, merchantPath, post, type Citation, type Conversation,
  type Document, type Merchant, type Message, type Snapshot, type Passage } from './api';
import { Drawer, Icon, Notice, PanelTitle, Status, useAction, useResource } from './ui';

interface DocumentList { items: Document[]; ai_available: boolean }

export function DocumentsPage({ merchant, snapshot }: {merchant: Merchant; snapshot?: Snapshot}) {
  const path = merchantPath(merchant.id);
  const list = useResource(path, () => api<DocumentList>(path + '/documents'), 2000);
  const [title, setTitle] = useState('');
  const [file, setFile] = useState<File>();
  const [fileInput, setFileInput] = useState(0);
  const [query, setQuery] = useState('');
  const [search, setSearch] = useState('');
  const [source, setSource] = useState<Citation>();
  const upload = useAction();
  const results = useResource(search || null, () => {
    const params = new URLSearchParams({q: search});
    if (snapshot) params.set('snapshot_id', String(snapshot.id));
    return api<{items: Citation[]}>(path + '/documents/search?' + params);
  });
  function send(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    void upload.run(async () => {
      const multipart = new FormData();
      multipart.set('file', file);
      if (title.trim()) multipart.set('title', title.trim());
      await post(path + '/documents', multipart);
      setFile(undefined);
      setTitle('');
      setFileInput(counter => counter + 1);
      list.reload();
    });
  }
  function searchPassages(event: FormEvent) {
    event.preventDefault();
    setSearch(query.trim());
    if (query.trim() === search) results.reload();
  }
  return <div className="section-stack">
    {list.data && !list.data.ai_available && <Notice>AI generation is unavailable. Full-text document search remains available.</Notice>}
    <div className="form-grid">
      <section className="panel"><PanelTitle title="Add a document" detail="Upload plain text, Markdown or a PDF with selectable text."/>
      <form className="panel-form" onSubmit={send}>
        <label>Title <small>(optional)</small><input value={title} maxLength={200} onChange={event => setTitle(event.target.value)}/></label>
        <label>Document file<input key={fileInput} type="file" onChange={event => setFile(event.target.files?.[0])} accept=".txt,.md,.pdf,text/plain,text/markdown,application/pdf" required/></label>
        {upload.error && <Notice error={upload.error}/>}
        <button className="primary" disabled={!file || upload.busy}><Icon name="imports"/> {upload.busy ? 'Uploading…' : 'Upload document'}</button>
      </form></section>
      <section className="panel"><PanelTitle title="Find a passage" detail="Search indexed documents in this merchant’s workspace."/>
      <form className="panel-form" onSubmit={searchPassages}>
        <label>Search terms<input minLength={2} maxLength={160} value={query} onChange={event => setQuery(event.target.value)} required/></label>
        <button disabled={query.trim().length < 2 || results.loading}>{results.loading ? 'Searching…' : 'Search documents'}</button>
        {results.error && <Notice error={results.error} retry={results.reload}/>}
      </form>
      {results.data && (results.data.items.length ? <ul className="citation-list">{results.data.items.map(item => <li key={item.chunk_id}><button className="text-button" onClick={() => setSource(item)}>{item.title} · {item.locator}<Icon name="link"/></button></li>)}</ul> : <Notice>No passages match those terms.</Notice>)}
      </section>
    </div>
    <section className="panel">
      <PanelTitle title="Document index" detail="Version and indexing status for the files in this workspace."/>
      {list.loading && <Notice>Loading documents…</Notice>}{list.error && <Notice error={list.error} retry={list.reload}/>}
      {list.data && (list.data.items.length ? <div className="table-scroll" tabIndex={0} aria-label="Scrollable document index"><table><thead><tr><th>Document</th><th>Version</th><th>Source</th><th>Index</th><th>Embeddings</th><th>Uploaded</th></tr></thead>
        <tbody>{list.data.items.map(item => <tr key={item.id}><th scope="row">{item.title}{item.error && <small className="field-error">{item.error}</small>}</th><td>{item.version}</td><td>{label(item.source_type)}</td><td><Status value={item.status}/></td><td>{label(item.embedding_status)}</td><td>{date(item.created_at)}</td></tr>)}</tbody></table></div> : <Notice>No documents have been uploaded.</Notice>)}
    </section>
    {source && <PassageDrawer merchant={merchant} source={source} close={() => setSource(undefined)}/>}
  </div>;
}

function PassageDrawer({ merchant, source, close }: {merchant: Merchant; source: Citation; close: () => void}) {
  const path = merchantPath(merchant.id) + '/documents/' + encodeURIComponent(source.document_version_id) + '/passages/' + encodeURIComponent(source.chunk_id);
  const passage = useResource(path, () => api<Passage>(path));
  return <Drawer title={source.title} close={close}>
    {passage.loading && <Notice>Loading the source passage…</Notice>}
    {passage.error && <Notice error={passage.error} retry={passage.reload}/>}
    {passage.data && <>
      <p>{label(passage.data.source_type)} · Version {passage.data.version} · {passage.data.locator}</p>
      <blockquote>{passage.data.text}</blockquote>
      <dl className="details"><div><dt>SHA-256</dt><dd className="mono">{passage.data.sha256}</dd></div></dl>
    </>}
  </Drawer>;
}

export function ConversationPanel({ merchant, snapshot, snapshots, payout }: {
  merchant: Merchant; snapshot: Snapshot; snapshots: Snapshot[]; payout?: string;
}) {
  const path = merchantPath(merchant.id);
  const documents = useResource(path + '/documents', () => api<DocumentList>(path + '/documents'));
  const [conversation, setConversation] = useState<Conversation>();
  const [question, setQuestion] = useState('');
  const [compare, setCompare] = useState('');
  const [messages, setMessages] = useState<Message[]>([]);
  const [source, setSource] = useState<Citation>();
  const action = useAction();
  const hasModel = conversation?.ai_available ?? documents.data?.ai_available;

  function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!question.trim()) return;
    void action.run(async () => {
      const active = conversation ?? await post<Conversation>(path + '/conversations', {
        snapshot_id: snapshot.id, payout_id: payout ?? null, compare_snapshot_id: compare ? Number(compare) : null,
      });
      setConversation(active);
      const message = await post<Message>(path + '/conversations/' + active.id + '/messages', { question: question.trim() });
      setMessages(history => [...history, message]);
      setQuestion('');
    });
  }

  return <section className="panel conversation">
    <PanelTitle title="Ask the evidence" detail={payout ? `Payout ${payout} · ${snapshot.label}` : snapshot.label}/>
    <div className="conversation-mode"><span aria-live="polite">{hasModel === false ? 'AI generation unavailable · deterministic evidence mode' : hasModel ? 'AI generation available · scope enforced by the server' : 'Checking available investigation modes…'}</span></div>
    {documents.error && !conversation && <Notice error={documents.error} retry={documents.reload}/>}
    {messages.length ? <ol className="messages" aria-live="polite">{messages.map(message => {
      const answer = message.response;
      return <li key={message.id}>
        <p className="question">{message.question}</p>
        <small>{label(answer.mode)}{answer.model && ' · ' + answer.model}</small>
        <p className="answer">{answer.answer}</p>
        {Array.isArray(answer.unresolved_items) && answer.unresolved_items.length > 0 && <ul>{answer.unresolved_items.map((item, index) => <li key={index}>{String(item)}</li>)}</ul>}
        {answer.citations.length > 0 && <ul className="citation-list">{answer.citations.map(item => <li key={item.chunk_id}><button className="text-button" onClick={() => setSource(item)}>{item.title} · {item.locator}<Icon name="link"/></button></li>)}</ul>}
        {answer.evidence_bundle_id && <a className="text-button" href={exportPath(answer.evidence_bundle_id)} download><Icon name="down"/> Export answer evidence</a>}
        {Object.keys(answer.applied_filters).length > 0 && <details className="answer-filters"><summary>Applied filters</summary><dl className="details">{Object.entries(answer.applied_filters).map(([key, value]) => <div key={key}><dt>{key.replaceAll('_', ' ')}</dt><dd>{typeof value === 'string' ? value : JSON.stringify(value)}</dd></div>)}</dl></details>}
      </li>;
    })}</ol> : <div className="conversation-empty">
      <p>{payout ? 'Ask what contributes to this payout or where the difference comes from.' : 'Ask about unmatched payouts, case counts or a payout by ID.'}</p>
      <button type="button" className="suggestion" onClick={() => setQuestion(payout ? `Why does ${payout} show a difference?` : 'How many unmatched payouts are in this snapshot?')}>
        {payout ? `Why does ${payout} show a difference?` : 'How many unmatched payouts are in this snapshot?'} <Icon name="arrow"/>
      </button>
    </div>}
    <form className="panel-form" onSubmit={send}>
      {snapshots.length > 1 && !conversation && <label>Compare with<select value={compare} onChange={event => setCompare(event.target.value)}><option value="">No comparison</option>{snapshots.filter(item => item.id !== snapshot.id).map(item => <option value={item.id} key={item.id}>{item.label}</option>)}</select></label>}
      <label>Your question<textarea rows={3} value={question} onChange={event => setQuestion(event.target.value)} required maxLength={600} /></label>
      {action.error && <Notice error={action.error}/>}
      <div className="actions"><button className="primary" disabled={!question.trim() || action.busy}>{action.busy ? 'Checking evidence…' : 'Ask question'} <Icon name="arrow"/></button>{conversation && <button type="button" disabled={action.busy} onClick={() => {setConversation(undefined); setMessages([]); setQuestion('');}}>New conversation</button>}</div>
    </form>
    {source && <PassageDrawer merchant={merchant} source={source} close={() => setSource(undefined)}/>}
  </section>;
}
