import { ArrowRight, BookOpen, CheckCircle2, Code2, GitBranch, Layers, ShieldCheck } from "lucide-react";
import { glossary, tools } from "./knowledge-data";

export const CODE_TABS: [string, string][] = [
  ["pipeline", "Run orchestration: deadline, budget, retries, stage log"],
  ["load", "Stage 1: file type, size, encoding and HTML text"],
  ["redact", "Stage 2: personal data removed before any model call"],
  ["chunk", "Stage 3: paragraph chunks with character offsets"],
  ["base", "The extractor contract: proposals, never state"],
  ["fixture", "Deterministic lexicon extractor for offline runs"],
  ["azure_chat", "LLM extractor: delimited input, JSON mode, bounded retries"],
  ["validate", "The gate: vocabularies, grounding, referential integrity"],
  ["writer", "The only graph writer: one transaction, derived counts"],
  ["reader", "Tenant and clearance filtered reads and vector search"],
  ["runs", "Idempotency claims, terminal state, audit events"],
  ["embed", "Node vectors: fixture hash and Azure embeddings"],
  ["api", "HTTP routes, roles, status mapping and OpenAPI metadata"],
];

/** Inline SVG: seven stages, with a dot that travels the path (static under reduced motion). */
export function PipelineInfographic() {
  const stages = ["Load", "Redact", "Chunk", "Extract", "Validate", "Embed", "Store"];
  const captions = ["size, UTF-8", "PII removed", "offsets", "proposals", "grounded only", "node vectors", "one transaction"];
  const width = 124;
  return <figure className="infographic" aria-label="Graph pipeline: load, redact, chunk, extract, validate, embed, store">
    <svg viewBox="0 0 900 170" role="img" aria-labelledby="pipeline-title">
      <title id="pipeline-title">Seven-stage graph ingestion pipeline</title>
      {stages.map((label, index) => {
        const x = 8 + index * 128;
        return <g key={label} className="infographic-node" style={{ animationDelay: `${index * 0.1}s` }}>
          <rect x={x} y={50} width={width} height={64} rx={12} />
          <text x={x + width / 2} y={80} textAnchor="middle">{label}</text>
          <text x={x + width / 2} y={100} textAnchor="middle" className="infographic-caption">{captions[index]}</text>
          {index < stages.length - 1 && <line x1={x + width} y1={82} x2={x + 128} y2={82} className="infographic-link" />}
        </g>;
      })}
      <line x1={8} y1={130} x2={892} y2={130} className="infographic-rail" />
      <circle r={6} className="infographic-dot"><animateMotion dur="6s" repeatCount="indefinite" path="M 8 130 L 892 130" /></circle>
      <text x={450} y={150} textAnchor="middle" className="infographic-caption">
        Only the store stage writes. A timeout, budget or validation failure before it leaves nothing behind.</text>
    </svg>
  </figure>;
}

/** Inline SVG: the three things stored and how provenance ties them to a source. */
export function GraphModelInfographic() {
  return <figure className="infographic" aria-label="Nodes and edges point to provenance rows that point to chunks">
    <svg viewBox="0 0 900 230" role="img" aria-labelledby="model-title">
      <title id="model-title">Nodes, edges and provenance</title>
      <circle cx={120} cy={70} r={30} className="node-disc" /><text x={120} y={75} textAnchor="middle">Northwind</text>
      <circle cx={330} cy={70} r={30} className="node-disc" /><text x={330} y={75} textAnchor="middle">PostgreSQL</text>
      <line x1={150} y1={70} x2={300} y2={70} className="infographic-link" />
      <text x={225} y={58} textAnchor="middle" className="infographic-caption">uses</text>
      <rect x={480} y={30} width={180} height={80} rx={10} className="chunk-box" />
      <text x={570} y={58} textAnchor="middle">Provenance row</text>
      <text x={570} y={80} textAnchor="middle" className="infographic-caption">document + chunk + quote</text>
      <line x1={360} y1={70} x2={478} y2={70} className="infographic-link dashed" />
      <rect x={720} y={30} width={160} height={80} rx={10} className="overlap-box" />
      <text x={800} y={58} textAnchor="middle">Source chunk</text>
      <text x={800} y={80} textAnchor="middle" className="infographic-caption">verbatim text</text>
      <line x1={660} y1={70} x2={718} y2={70} className="infographic-link dashed" />
      <text x={450} y={170} textAnchor="middle" className="infographic-caption">Every edge is supported by at least one provenance row.</text>
      <text x={450} y={194} textAnchor="middle" className="infographic-caption">Counts are recomputed from those rows, never incremented.</text>
    </svg>
  </figure>;
}

/** Inline SVG: force-directed layout, the same springs and repulsion the UI runs. */
export function ForceInfographic() {
  return <figure className="infographic" aria-label="Force layout: nodes repel, edges act as springs, a weak pull keeps the graph centred">
    <svg viewBox="0 0 900 220" role="img" aria-labelledby="force-title">
      <title id="force-title">Force-directed layout</title>
      <g className="force-group">
        <line x1={300} y1={110} x2={450} y2={60} className="infographic-link" />
        <line x1={450} y1={60} x2={600} y2={150} className="infographic-link" />
        <line x1={300} y1={110} x2={380} y2={180} className="infographic-link" />
        <circle cx={300} cy={110} r={16} className="node-disc" />
        <circle cx={450} cy={60} r={20} className="node-disc" />
        <circle cx={600} cy={150} r={14} className="node-disc" />
        <circle cx={380} cy={180} r={12} className="node-disc" />
      </g>
      <text x={120} y={70} className="infographic-caption">Repulsion pushes unrelated nodes apart.</text>
      <text x={120} y={92} className="infographic-caption">Springs pull connected nodes to a rest length.</text>
      <text x={120} y={114} className="infographic-caption">A weak pull keeps the graph centred.</text>
      <text x={120} y={136} className="infographic-caption">Damping lets the layout settle.</text>
    </svg>
  </figure>;
}

export function Architecture() {
  return <div className="architecture" aria-label="Authenticate, validate, extract, store with provenance">
    {[["01", "Authenticate", "Tenant and role from the key"], ["02", "Validate", "Type, size, clearance"],
      ["03", "Extract", "Proposals, then grounding"], ["04", "Store & query", "Provenance, pgvector, clearance"]].map(
      ([number, title, caption], index) => <div className="arch-pair" key={number}>
        <div className={`arch-node node-${index}`}><span>{number}</span><strong>{title}</strong><small>{caption}</small></div>
        {index < 3 && <ArrowRight className="flow-arrow" size={18} />}
      </div>)}
  </div>;
}

export default function Knowledge({ page, module, setModule, source }: {
  page: string; module: string; setModule: (module: string) => void; source: string;
}) {
  return <section className="fade-in">
    <div className="section-heading"><span className="eyebrow">KNOWLEDGE BASE / P14</span>
      <h1>{page}</h1><p>Graph construction, the controls that keep it honest, and what is deliberately out of scope.</p></div>
    {page === "About this Project" && <>
      <article className="hero knowledge-hero"><div><span className="pill">THEME / KNOWLEDGE GRAPH</span>
        <h2>Entities and relations, every one with a source.</h2>
        <p>Documents become a tenant-scoped graph. Model proposals are checked against the text before anything is stored, and each node and edge keeps the quotation that supports it.</p></div>
        <GitBranch size={100} strokeWidth={1} /></article>
      <PipelineInfographic />
      <div className="knowledge-grid">
        <article className="card"><BookOpen className="teal" /><h2>Graph model</h2>
          <p>Nodes are unique per tenant by canonical key. Edges are unique per source, predicate and target. Provenance rows tie both to a document and chunk.</p></article>
        <article className="card"><ShieldCheck className="teal" /><h2>Grounded or dropped</h2>
          <p>An entity mention and a relation's evidence must appear in the chunk. Closed vocabularies reject unknown types and predicates.</p></article>
        <article className="card"><Layers className="teal" /><h2>Clearance on every read</h2>
          <p>An edge is visible only when it and both endpoints are within the reader's clearance. Sensitivity only rises as more documents mention an item.</p></article>
        <article className="card"><CheckCircle2 className="teal" /><h2>Honest limits</h2>
          <p>The fixture extractor is a lexicon, not a language model. Azure calls were not verified here. Single replica, no async queue, no entity resolution beyond names.</p></article>
      </div>
      <GraphModelInfographic />
      <ForceInfographic />
      <Architecture />
    </>}
    {page === "Term Glossary" && <div className="glossary-grid">{glossary.map(([term, definition], index) =>
      <article className="card" key={term}><span className="term-number">{String(index + 1).padStart(2, "0")}</span>
        <h2>{term}</h2><p>{definition}</p></article>)}</div>}
    {page === "Tools & Frameworks" && <div className="tools-grid">{tools.map(([name, description, tag]) =>
      <article className="card tool-card" key={name}><span className="tag">{tag}</span><Layers size={24} className="teal" />
        <h2>{name}</h2><p>{description}</p></article>)}</div>}
    {page === "Code Explained" && <>
      <div className="card code-intro"><Code2 className="teal" /><div><h2>Read the code that is actually running</h2>
        <p>These are allowlisted backend source files, read from the API. Configuration and secrets are never exposed.</p></div></div>
      <div className="tabs" role="tablist">{CODE_TABS.map(([name]) =>
        <button key={name} className={module === name ? "selected" : ""} onClick={() => setModule(name)}>{name}.py</button>)}</div>
      <div className="code-caption">{CODE_TABS.find(([name]) => name === module)?.[1]}</div>
      <pre className="source-code"><code>{source || "Connect to the API to load source."}</code></pre>
    </>}
  </section>;
}
