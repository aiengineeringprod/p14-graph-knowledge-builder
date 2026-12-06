import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  Activity, BookOpen, Braces, ChevronRight, CircleHelp, Code2, Database, ExternalLink, FileText, GitBranch,
  Layers, LogOut, Network, Search, ShieldCheck, Trash2, Upload, X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import Knowledge from "./Knowledge";
import { GraphCanvas } from "./graph/GraphCanvas";
import { Pipeline } from "./Pipeline";
import Quiz from "./Quiz";
import BookLink from "./BookLink";
import {
  allowedClassifications, describeOutcome, ENTITY_TYPES, formatStatus, predicateLabel, validateFile, validatePaste,
} from "./logic";
import type {
  ApiOperation, Classification, DocumentDetail, DocumentSummary, EdgeDetail, GraphView, NodeDetail, Run,
  SearchResponse, Selection, Session,
} from "./types";

const KNOWLEDGE_PAGES: { label: string; icon: LucideIcon }[] = [
  { label: "About this Project", icon: FileText },
  { label: "From the Book", icon: BookOpen },
  { label: "Code Explained", icon: Code2 },
  { label: "Tools & Frameworks", icon: Layers },
  { label: "Term Glossary", icon: BookOpen },
  { label: "API Explorer", icon: Braces },
];
const WRITER_ROLES = ["contributor", "steward"];
const SIMULATIONS = ["none", "extractor_transient", "extractor_timeout", "commit_unknown"];

const message = (failure: unknown, fallback: string) => (failure instanceof Error ? failure.message : fallback);

function Badge({ status }: { status: string }) {
  return <span className={`status status-${status}`}><span />{formatStatus(status)}</span>;
}

function ClassBadge({ value }: { value: Classification }) {
  return <span className={`classification cls-${value}`}>{value}</span>;
}

export default function App() {
  const [page, setPage] = useState("Ingest Lab");
  const [key, setKey] = useState("");
  const [keyDraft, setKeyDraft] = useState("");
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [runs, setRuns] = useState<Run[]>([]);
  const [selectedRunId, setSelectedRunId] = useState("");
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [selectedDocId, setSelectedDocId] = useState("");
  const [docDetail, setDocDetail] = useState<DocumentDetail | null>(null);
  const [mode, setMode] = useState<"paste" | "upload">("paste");
  const [filename, setFilename] = useState("vendor-register.md");
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [classification, setClassification] = useState<Classification>("internal");
  const [purpose, setPurpose] = useState("Build the vendor relationship graph");
  const [simulate, setSimulate] = useState("none");
  const [graph, setGraph] = useState<GraphView | null>(null);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [detail, setDetail] = useState<NodeDetail | EdgeDetail | null>(null);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SearchResponse["hits"] | null>(null);
  const [module, setModule] = useState("pipeline");
  const [source, setSource] = useState("");
  const [operations, setOperations] = useState<ApiOperation[]>([]);
  const [swagger, setSwagger] = useState(false);

  const api = useCallback(async <T,>(path: string, init?: RequestInit): Promise<T> => {
    const isForm = init?.body instanceof FormData;
    const response = await fetch(path, {
      ...init,
      headers: { ...(isForm ? {} : { "Content-Type": "application/json" }), "X-API-Key": key, ...init?.headers },
    });
    const data = response.status === 204 ? null : await response.json();
    if (!response.ok && response.status !== 202) {
      throw new Error(`${data?.error?.code || response.status}: ${data?.error?.message || "Request failed"}`);
    }
    return data as T;
  }, [key]);

  const refreshRuns = useCallback(async () => {
    try { setRuns(await api<Run[]>("/api/v1/ingestions")); } catch (failure) { setError(message(failure, "Run list failed")); }
  }, [api]);

  const refreshDocuments = useCallback(async () => {
    try { setDocuments(await api<DocumentSummary[]>("/api/v1/documents")); } catch (failure) {
      setError(message(failure, "Document refresh failed"));
    }
  }, [api]);

  const refreshGraph = useCallback(async () => {
    try { setGraph(await api<GraphView>("/api/v1/graph?limit=60")); } catch (failure) {
      setError(message(failure, "Graph load failed"));
    }
  }, [api]);

  useEffect(() => {
    if (session) { void refreshRuns(); void refreshDocuments(); }
  }, [session, refreshRuns, refreshDocuments]);

  useEffect(() => {
    if (session && page === "Graph View") void refreshGraph();
  }, [session, page, refreshGraph]);

  useEffect(() => {
    if (!selectedDocId || !session) { setDocDetail(null); return; }
    let disposed = false;
    api<DocumentDetail>(`/api/v1/documents/${selectedDocId}`).then((result) => {
      if (!disposed) setDocDetail(result);
    }).catch((failure: unknown) => { if (!disposed) setError(message(failure, "Document detail failed")); });
    return () => { disposed = true; };
  }, [api, selectedDocId, session]);

  useEffect(() => {
    if (!selection || !session) { setDetail(null); return; }
    let disposed = false;
    const path = selection.kind === "node" ? `/api/v1/graph/nodes/${selection.id}` : `/api/v1/graph/edges/${selection.id}`;
    api<NodeDetail | EdgeDetail>(path).then((result) => {
      if (!disposed) setDetail(result);
    }).catch((failure: unknown) => { if (!disposed) setError(message(failure, "Provenance load failed")); });
    return () => { disposed = true; };
  }, [api, selection, session]);

  useEffect(() => {
    if (page !== "Code Explained" || !session) return;
    let disposed = false;
    setSource("");
    api<{ source: string }>(`/api/v1/code/${module}`).then((result) => {
      if (!disposed) setSource(result.source);
    }).catch((failure: unknown) => { if (!disposed) setError(message(failure, "Source loading failed")); });
    return () => { disposed = true; };
  }, [api, module, page, session]);

  useEffect(() => {
    if (page !== "API Explorer") return;
    let disposed = false;
    api<{ paths: Record<string, Record<string, { summary?: string }>> }>("/openapi.json").then((schema) => {
      if (!disposed) setOperations(Object.entries(schema.paths).flatMap(([path, methods]) =>
        Object.entries(methods).filter(([method]) => ["get", "post", "delete"].includes(method))
          .map(([method, operation]) => ({ path, method, summary: operation.summary || path }))));
    }).catch((failure: unknown) => { if (!disposed) setError(message(failure, "OpenAPI loading failed")); });
    return () => { disposed = true; };
  }, [api, page]);

  const connect = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError("");
    try {
      const response = await fetch("/api/v1/session", { headers: { "X-API-Key": keyDraft } });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error?.message || "Connection failed");
      setKey(keyDraft); setKeyDraft(""); setSession(result as Session); setClassification("internal");
    } catch (failure) { setError(message(failure, "Connection failed")); } finally { setBusy(false); }
  };

  const disconnect = () => {
    setKey(""); setSession(null); setRuns([]); setDocuments([]); setSelectedRunId(""); setSelectedDocId("");
    setDocDetail(null); setGraph(null); setSelection(null); setDetail(null); setHits(null);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!session) return;
    const problem = mode === "paste" ? validatePaste(text, filename) : file ? validateFile(file) : "Choose a file first.";
    if (problem) { setError(problem); return; }
    setBusy(true); setError("");
    try {
      const common = { tenant_id: session.tenant_id, caller_id: session.caller_id, purpose, classification, simulate };
      const headers = { "Idempotency-Key": crypto.randomUUID() };
      const run = mode === "paste"
        ? await api<Run>("/api/v1/documents", { method: "POST", headers, body: JSON.stringify({ ...common, filename, text }) })
        : await (async () => {
          const form = new FormData();
          Object.entries(common).forEach(([field, value]) => form.append(field, value));
          form.append("file", file as File, (file as File).name);
          return api<Run>("/api/v1/documents/upload", { method: "POST", body: form, headers });
        })();
      setSelectedRunId(run.id);
      await refreshRuns();
      await refreshDocuments();
      setGraph(null);
    } catch (failure) { setError(message(failure, "Submission failed")); } finally { setBusy(false); }
  };

  const remove = async (id: string) => {
    try {
      await api<unknown>(`/api/v1/documents/${id}`, { method: "DELETE" });
      setSelectedDocId(""); await refreshDocuments(); setGraph(null);
    } catch (failure) { setError(message(failure, "Retraction failed")); }
  };

  const search = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError("");
    try {
      const result = await api<SearchResponse>("/api/v1/graph/search", {
        method: "POST", body: JSON.stringify({ query, top_k: 5 }),
      });
      setHits(result.hits);
    } catch (failure) { setError(message(failure, "Search failed")); } finally { setBusy(false); }
  };

  const selectedRun = runs.find((run) => run.id === selectedRunId) ?? runs[0];
  const storedNodes = documents.reduce((total, doc) => total + doc.node_count, 0);
  const writer = session ? WRITER_ROLES.includes(session.role) : false;
  const allowed = session ? allowedClassifications(session.clearance) : ["public"];
  const nav = (label: string, Icon: LucideIcon, sub = false) => <button key={label}
    className={`nav-item ${page === label ? "active" : ""} ${sub ? "sub" : ""}`}
    aria-current={page === label ? "page" : undefined} onClick={() => setPage(label)}>
    <Icon size={17} /><span>{label}</span>{page === label && <span className="nav-indicator" />}</button>;

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-icon"><GitBranch size={23} /></div><div>AGENT<span>ENGINEERING LABS</span></div></div>
      <div className="project-switch"><span className="project-icon">14</span><div>Graph Knowledge Builder<small>Volume 05 / Project 14</small></div><ChevronRight size={15} /></div>
      <nav aria-label="Main navigation">
        <span className="nav-label">WORKSPACE</span>
        {nav("Ingest Lab", Upload)}{nav("Documents", FileText)}{nav("Graph View", Network)}{nav("Node Search", Search)}
        <span className="nav-label knowledge-label"><BookOpen size={13} /> KNOWLEDGE BASE</span>
        {KNOWLEDGE_PAGES.map(({ label, icon }) => nav(label, icon, true))}
        <span className="nav-label">LEARNING CHECK</span>
        {nav("Check My Understanding", CircleHelp)}
      </nav>
      <div className="sidebar-bottom">
        <div className="environment"><span className={`connection-dot ${session ? "online" : ""}`} />
          <div>{session ? "Connected workspace" : "Workspace disconnected"}<small>{session ? `${session.tenant_id} / ${session.role}` : "Connect with your API key"}</small></div>
          {session && <button className="icon-button" aria-label="Disconnect" onClick={disconnect}><LogOut size={15} /></button>}</div>
      </div>
    </aside>
    <div className="main-shell">
      <header className="topbar"><div>Projects <ChevronRight size={13} /> <span>P14</span><ChevronRight size={13} /><strong>{page}</strong></div>
        <span className="top-label"><ShieldCheck size={14} /> Tenant-scoped by design</span></header>
      <main>
        {error && <div className="error-banner" role="alert">{error}<button aria-label="Dismiss error" onClick={() => setError("")}><X size={16} /></button></div>}
        {!session && <form className="connection-card card" onSubmit={(event) => { void connect(event); }}>
          <div><strong>Connect to your learning workspace</strong><p>Use P14_API_KEY from your local .env. The key stays in memory and is cleared on refresh.</p></div>
          <label className="sr-only" htmlFor="api-key">API key</label>
          <input id="api-key" type="password" autoComplete="off" placeholder="Enter your API key" value={keyDraft} onChange={(event) => setKeyDraft(event.target.value)} required />
          <button className="primary" disabled={busy}>{busy ? "Connecting..." : "Connect"}</button>
        </form>}

        {page === "Ingest Lab" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">PROJECT 14 / KNOWLEDGE GRAPH</span><h1>Ingest a document. Watch the graph form.</h1>
            <p>Each run loads, redacts, chunks, extracts, validates, embeds and stores. Only validated facts reach the graph, and each keeps its source quotation.</p></div>
            <span className="chapter-tag"><Database size={14} /> pgvector</span></div>
          <div className="stat-grid">
            {[["DOCUMENTS", String(documents.length).padStart(2, "0"), "Visible at your clearance", FileText],
              ["NODES STORED", String(storedNodes), "Across visible documents", Network],
              ["CLEARANCE", session?.clearance ?? "-", `Role ${session?.role ?? "-"}`, ShieldCheck],
              ["EMBEDDINGS", session ? `${session.embedding_dimension}-d` : "-", session?.provider === "azure" ? "Azure OpenAI" : "Fixture, deterministic", GitBranch]].map(
              ([label, value, caption, Icon]) => {
                const MetricIcon = Icon as LucideIcon;
                return <article className="stat-card" key={String(label)}><span>{String(label)}<MetricIcon size={16} /></span><strong>{String(value)}</strong><small>{String(caption)}</small></article>;
              })}
          </div>
          <div className="lab-grid">
            <article className="card configuration">
              <div className="card-heading"><div><span className="eyebrow">01 / ADD CONTENT</span><h2>Paste or upload</h2></div><Upload size={20} className="teal" /></div>
              {!writer && session && <div className="notice">Your role ({session.role}) can search but not ingest. Use a contributor or steward key.</div>}
              <div className="tabs" role="tablist" aria-label="Input mode">
                <button className={mode === "paste" ? "selected" : ""} onClick={() => setMode("paste")}>Paste text</button>
                <button className={mode === "upload" ? "selected" : ""} onClick={() => setMode("upload")}>Upload file</button>
              </div>
              <form onSubmit={(event) => { void submit(event); }} className="ingest-form">
                {mode === "paste" ? <>
                  <label>Filename<input aria-label="Filename" value={filename} maxLength={255} onChange={(event) => setFilename(event.target.value)} /></label>
                  <label>Content<textarea aria-label="Document text" rows={8} value={text} onChange={(event) => setText(event.target.value)}
                    placeholder="Paste vendor notes, architecture text or policy prose. Plain text or Markdown." /></label>
                </> : <label className="dropzone">Document file
                  <input aria-label="Document file" type="file" accept=".txt,.md,.markdown,.html,.htm"
                    onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
                  <small>{file ? `${file.name} (${Math.ceil(file.size / 1024)} KB)` : "Accepts .txt, .md, .markdown, .html, .htm up to 512 KB"}</small>
                </label>}
                <div className="form-grid">
                  <label>Classification<select aria-label="Classification" value={classification}
                    onChange={(event) => setClassification(event.target.value as Classification)}>
                    {(["public", "internal", "confidential", "restricted"] as Classification[]).map((value) =>
                      <option key={value} value={value} disabled={!allowed.includes(value)}>{value}{allowed.includes(value) ? "" : " (above clearance)"}</option>)}
                  </select></label>
                  <label>Purpose<input aria-label="Purpose" value={purpose} minLength={5} maxLength={200} onChange={(event) => setPurpose(event.target.value)} /></label>
                </div>
                {session?.fault_injection && <label>Simulate a fault (learning)<select aria-label="Simulate fault" value={simulate}
                  onChange={(event) => setSimulate(event.target.value)}>
                  {SIMULATIONS.map((value) => <option key={value} value={value}>{value}</option>)}</select></label>}
                <button className="primary" disabled={!session || busy || !writer}><Upload size={14} /> {busy ? "Running..." : "Start ingestion"}</button>
              </form>
              <div className="boundary-note"><ShieldCheck size={15} /><p>PII is redacted before any model call. Identical content is a no-op. A failed run stores nothing.</p></div>
            </article>
            <article className="card evidence-panel">
              <div className="card-heading"><div><span className="eyebrow">PIPELINE</span><h2>{selectedRun ? selectedRun.filename : "No run yet"}</h2></div>
                {selectedRun ? <Badge status={selectedRun.status} /> : <span className="tag">Idle</span>}</div>
              <Pipeline run={selectedRun} />
              {selectedRun && <>
                <p className="outcome-line" role="status">{describeOutcome(selectedRun)}</p>
                <div className="mini-metrics">
                  <div><strong>{selectedRun.node_count}</strong><span>nodes</span></div>
                  <div><strong>{selectedRun.edge_count}</strong><span>relations</span></div>
                  <div><strong>{selectedRun.rejected_count}</strong><span>proposals rejected</span></div>
                </div>
                <div className="receipt-footer"><span>Trace / {selectedRun.trace_id.slice(0, 16)} / {selectedRun.extractor}</span></div>
              </>}
            </article>
          </div>
          <div className="section-subheading"><div><span className="eyebrow">RECENT RUNS</span><h2>Ingestion history</h2></div></div>
          <div className="card history-table">{runs.length === 0 ? <div className="empty"><Activity /><h3>No runs yet</h3><p>Add a document to see the pipeline run.</p></div> :
            <table><thead><tr><th>Filename</th><th>Status</th><th>Nodes</th><th>Started</th></tr></thead><tbody>
              {runs.map((run) => <tr key={run.id} className={run.id === selectedRun?.id ? "selected-row" : ""}>
                <td><button className="text-button" onClick={() => setSelectedRunId(run.id)}>{run.filename}</button><small>{run.id.slice(0, 8)}</small></td>
                <td><Badge status={run.status} />{run.outcome && <small>{run.outcome}</small>}</td>
                <td>{run.node_count}</td><td>{new Date(run.created_at).toLocaleTimeString()}</td>
              </tr>)}</tbody></table>}</div>
        </section>}

        {page === "Documents" && <section className="fade-in">
          <div className="section-heading"><span className="eyebrow">STORED / TENANT-SCOPED / CLEARANCE-FILTERED</span><h1>Documents</h1>
            <p>Every stored document with its graph contribution. Chunk previews show the redacted text that was kept.</p></div>
          <div className="history-layout">
            <div className="card history-table">{documents.length === 0 ? <div className="empty"><FileText /><h3>No documents</h3><p>Ingest one in Ingest Lab.</p></div> :
              <table><thead><tr><th>Document</th><th>Class</th><th>Nodes</th><th>Relations</th></tr></thead><tbody>
                {documents.map((doc) => <tr key={doc.id} className={doc.id === selectedDocId ? "selected-row" : ""}>
                  <td><button className="text-button" onClick={() => setSelectedDocId(doc.id)}>{doc.filename}</button><small>v{doc.version} / {doc.content_hash.slice(0, 12)}</small></td>
                  <td><ClassBadge value={doc.classification} /></td>
                  <td>{doc.node_count}</td><td>{doc.edge_count}</td>
                </tr>)}</tbody></table>}</div>
            <article className="card evidence-panel">
              {!docDetail ? <div className="empty"><Layers size={36} strokeWidth={1.2} /><h3>Select a document</h3><p>Chunk previews show the redacted text and offsets that provenance points to.</p></div> : <>
                <div className="card-heading"><div><span className="eyebrow">v{docDetail.version} / {docDetail.node_count} nodes / {docDetail.edge_count} relations</span><h2>{docDetail.filename}</h2></div><ClassBadge value={docDetail.classification} /></div>
                <p className="muted">{docDetail.chunk_count} chunks / hash {docDetail.content_hash.slice(0, 16)}</p>
                <ol className="chunk-list">{docDetail.chunks.map((chunk) => <li key={chunk.chunk_index}>
                  <span className="chunk-index">#{chunk.chunk_index}</span><div><small>chars {chunk.char_start}-{chunk.char_end}{chunk.pii_kinds.length ? ` / ${chunk.pii_kinds.join(", ")} redacted` : ""}</small><p>{chunk.preview}</p></div>
                </li>)}</ol>
                {writer && <button className="danger small" onClick={() => { void remove(docDetail.id); }}><Trash2 size={12} /> Retract document and orphaned graph items</button>}
              </>}
            </article>
          </div>
        </section>}

        {page === "Graph View" && <section className="fade-in">
          <div className="section-heading"><span className="eyebrow">PROPERTY GRAPH / PROVENANCE ON CLICK</span><h1>Graph View</h1>
            <p>The most-mentioned entities you can read, with the relations between them. Click a node or a relation to see the quotations behind it.</p></div>
          <div className="graph-layout">
            <article className="card graph-stage">
              <div className="graph-toolbar">
                <div className="legend" aria-label="Entity legend">{ENTITY_TYPES.map((type) =>
                  <span key={type} className={`legend-item type-${type.toLowerCase()}`}><span className="legend-dot" />{type}</span>)}</div>
                <span className="tag">{graph ? `${graph.nodes.length} nodes / ${graph.edges.length} relations` : "Loading"}</span>
              </div>
              {graph ? <GraphCanvas nodes={graph.nodes} edges={graph.edges} selection={selection} onSelect={setSelection} />
                : <p className="muted">Loading graph...</p>}
              {graph?.truncated && <p className="muted">Only the most-mentioned nodes are shown. Use Node Search for the rest.</p>}
            </article>
            <article className="card provenance-panel" aria-live="polite">
              {!selection || !detail ? <div className="empty"><Network /><h3>Select a node or relation</h3><p>Its provenance rows list the document, chunk and grounded quotation for each supporting mention.</p></div> : <>
                <span className="eyebrow">{selection.kind === "node" ? "NODE" : "RELATION"}</span>
                {"source_name" in detail
                  ? <h2>{detail.source_name} <span className="predicate">{predicateLabel(detail.predicate)}</span> {detail.target_name}</h2>
                  : <h2>{detail.name}</h2>}
                <p className="muted">{"entity_type" in detail ? `${detail.entity_type} / ${detail.mention_count} mentions / degree ${detail.degree}` : `${detail.support_count} supporting mentions`}</p>
                <ClassBadge value={detail.classification} />
                {"description" in detail && detail.description && <p className="description">{detail.description}</p>}
                <h3>Provenance</h3>
                <ol className="provenance-list">{detail.provenance.map((item) => <li key={`${item.document_id}-${item.chunk_index}`}>
                  <small>{item.filename} / chunk {item.chunk_index} / {item.extractor}</small>
                  <blockquote>{item.evidence}</blockquote>
                </li>)}</ol>
              </>}
            </article>
          </div>
        </section>}

        {page === "Node Search" && <section className="fade-in">
          <div className="section-heading"><span className="eyebrow">PGVECTOR / HNSW / COSINE</span><h1>Node Search</h1>
            <p>Your question is embedded with the same adapter and compared with node vectors inside your tenant and clearance.</p></div>
          <form className="card search-form" onSubmit={(event) => { void search(event); }}>
            <label>Question<input aria-label="Search query" value={query} minLength={3} maxLength={500} onChange={(event) => setQuery(event.target.value)} placeholder="Which systems depend on the ledger?" /></label>
            <button className="primary" disabled={!session || busy || query.trim().length < 3}><Search size={14} /> Search</button>
          </form>
          {hits && (hits.length === 0 ? <div className="empty card"><Search /><h3>No readable matches</h3><p>Nothing at or below your clearance matched in this tenant.</p></div> :
            <div className="hit-list">{hits.map((hit) => <article className="card hit-card" key={hit.node.id}>
              <div className="card-heading"><div><span className="eyebrow">{hit.node.entity_type}</span><h2>{hit.node.name}</h2></div><ClassBadge value={hit.node.classification} /></div>
              <div className="score-row"><span className="score-bar"><span style={{ width: `${Math.max(0, hit.score) * 100}%` }} /></span><strong>{hit.score.toFixed(3)}</strong></div>
              <p>{hit.node.description}</p>
              <button className="secondary small" onClick={() => { setSelection({ kind: "node", id: hit.node.id }); setPage("Graph View"); }}>Show provenance</button>
            </article>)}</div>)}
        </section>}

        {page === "API Explorer" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">VERSIONED CONTRACTS / OPENAPI 3.1</span><h1>API Explorer</h1><p>Every operation below is loaded from the running backend's OpenAPI schema.</p></div>
            <a className="secondary" href="/docs" target="_blank" rel="noreferrer">Open Swagger <ExternalLink size={14} /></a></div>
          <div className="notice">Send X-API-Key on protected routes. Uploads need multipart form data. Swagger authorization is separate and is not persisted.</div>
          <div className="api-list">{operations.map((operation) => <article className="card api-row" key={`${operation.method}${operation.path}`}>
            <span className={`http-method ${operation.method}`}>{operation.method.toUpperCase()}</span><div><code>{operation.path}</code><p>{operation.summary}</p></div><Braces size={18} className="muted" />
          </article>)}</div>
          <button className="primary" onClick={() => setSwagger(!swagger)}>{swagger ? "Hide" : "Show"} interactive Swagger</button>
          {swagger && <iframe className="swagger-frame" title="Interactive Swagger API documentation" src="/docs" />}
          <div className="knowledge-grid api-examples"><article className="card"><h2>Ingest pasted text</h2><pre>{JSON.stringify({
            tenant_id: session?.tenant_id || "learning-lab", caller_id: session?.caller_id || "local-engineer",
            purpose: "Build the vendor relationship graph", classification: "internal", filename: "vendor-register.md",
            text: "Northwind Logistics uses PostgreSQL for the Order Ledger.",
          }, null, 2)}</pre></article><article className="card"><h2>Actionable failure codes</h2>
            <p><b>401</b> AUTHENTICATION_REQUIRED</p><p><b>403</b> ROLE_REQUIRED / CLASSIFICATION_NOT_PERMITTED / IDENTITY_MISMATCH</p>
            <p><b>404</b> RUN_NOT_FOUND / DOCUMENT_NOT_FOUND / GRAPH_ITEM_NOT_FOUND</p><p><b>409</b> IDEMPOTENCY_CONFLICT</p>
            <p><b>413</b> DOCUMENT_TOO_LARGE</p><p><b>422</b> VALIDATION_FAILED / UNSUPPORTED_FILE_TYPE / BUDGET_EXCEEDED</p>
            <p><b>429</b> CAPACITY_EXHAUSTED</p><p><b>502</b> EXTRACTION_INVALID_OUTPUT / DEPENDENCY_UNAVAILABLE</p>
            <p><b>504</b> DEPENDENCY_TIMEOUT / DEADLINE_EXCEEDED</p><p><b>202</b> unknown_outcome: reconcile by re-submitting</p></article></div>
        </section>}

        {KNOWLEDGE_PAGES.some(({ label }) => label === page) && page !== "API Explorer" && <Knowledge page={page} module={module} setModule={setModule} source={source} />}
        {page === "From the Book" && <BookLink />}
        {page === "Check My Understanding" && <Quiz />}
        <footer><span>P14 / Graph Knowledge Builder</span><span>Learning project. Fixture extraction by default. No production certification.</span></footer>
      </main>
    </div>
  </div>;
}
