export type Classification = "public" | "internal" | "confidential" | "restricted";
export type Role = "reader" | "contributor" | "steward";
export type RunStatus = "running" | "completed" | "failed" | "timed_out" | "unknown_outcome";
export type StageStatus = "pending" | "running" | "completed" | "skipped" | "failed";

export interface Session {
  tenant_id: string;
  caller_id: string;
  role: Role;
  clearance: Classification;
  provider: "fixture" | "azure";
  extractor: string;
  embedding_model: string;
  embedding_dimension: number;
  fault_injection: boolean;
}

export interface Stage {
  name: string;
  status: StageStatus;
  duration_ms: number | null;
  detail: string;
}

export interface Run {
  id: string;
  tenant_id: string;
  caller_id: string;
  purpose: string;
  filename: string;
  classification: Classification;
  status: RunStatus;
  outcome: "created" | "unchanged" | null;
  document_id: string | null;
  content_hash: string | null;
  node_count: number;
  edge_count: number;
  rejected_count: number;
  extractor: string;
  embedding_model: string;
  error_code: string | null;
  simulate: string;
  stages: Stage[];
  trace_id: string;
  created_at: string;
  updated_at: string;
}

export interface DocumentSummary {
  id: string;
  filename: string;
  version: number;
  classification: Classification;
  content_hash: string;
  chunk_count: number;
  node_count: number;
  edge_count: number;
  created_at: string;
}

export interface ChunkPreview {
  chunk_index: number;
  char_start: number;
  char_end: number;
  pii_kinds: string[];
  preview: string;
}

export interface DocumentDetail extends DocumentSummary {
  chunks: ChunkPreview[];
}

export interface GraphNode {
  id: string;
  name: string;
  entity_type: string;
  description: string;
  classification: Classification;
  mention_count: number;
  degree: number;
}

export interface GraphEdge {
  id: string;
  source_id: string;
  target_id: string;
  source_name: string;
  target_name: string;
  predicate: string;
  classification: Classification;
  support_count: number;
}

export interface GraphView {
  clearance: Classification;
  nodes: GraphNode[];
  edges: GraphEdge[];
  truncated: boolean;
}

export interface Provenance {
  document_id: string;
  filename: string;
  chunk_index: number;
  evidence: string;
  extractor: string;
  run_id: string | null;
  classification: Classification;
  created_at: string;
}

export interface NodeDetail extends GraphNode {
  provenance: Provenance[];
}

export interface EdgeDetail extends GraphEdge {
  provenance: Provenance[];
}

export interface SearchHit {
  node: GraphNode;
  score: number;
}

export interface SearchResponse {
  clearance: Classification;
  hits: SearchHit[];
}

export interface ApiOperation {
  path: string;
  method: string;
  summary: string;
}

export type Selection = { kind: "node"; id: string } | { kind: "edge"; id: string };

export const isActive = (run: Run) => run.status === "running";
