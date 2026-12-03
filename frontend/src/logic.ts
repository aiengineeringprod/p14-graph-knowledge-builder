import type { Classification, Run, Stage } from "./types";

export const STAGE_ORDER = ["load", "redact", "chunk", "extract", "validate", "embed", "store"] as const;
export const CLASSIFICATIONS: Classification[] = ["public", "internal", "confidential", "restricted"];
export const ALLOWED_EXTENSIONS = [".txt", ".md", ".markdown", ".html", ".htm"];
export const MAX_TEXT_CHARS = 524288;
export const MAX_FILE_BYTES = 524288;
export const ENTITY_TYPES = ["Person", "Organization", "Product", "Technology", "Policy", "Location", "Concept"];
export const PREDICATE_LABELS: Record<string, string> = {
  uses: "uses",
  depends_on: "depends on",
  owns: "owns",
  part_of: "is part of",
  works_for: "works for",
  located_in: "located in",
  governs: "governs",
  related_to: "related to",
};

export const formatStatus = (status: string) => status.replaceAll("_", " ");

/** Share of stages that finished (completed, or skipped because the content was already stored). */
export function progressFraction(stages: Stage[]): number {
  if (stages.length === 0) return 0;
  const finished = stages.filter((stage) => stage.status === "completed" || stage.status === "skipped").length;
  return finished / stages.length;
}

export function allowedClassifications(clearance: Classification): Classification[] {
  return CLASSIFICATIONS.slice(0, CLASSIFICATIONS.indexOf(clearance) + 1);
}

export function predicateLabel(predicate: string): string {
  return PREDICATE_LABELS[predicate] ?? predicate.replaceAll("_", " ");
}

export function describeOutcome(run: Run): string {
  if (run.status === "completed" && run.outcome === "unchanged") {
    return "Unchanged: identical content is already stored. No model calls and no graph writes were made.";
  }
  if (run.status === "completed") {
    return `Created: ${run.node_count} nodes and ${run.edge_count} relations committed in one transaction.`;
  }
  if (run.status === "unknown_outcome") {
    return "Unknown outcome: the commit may have succeeded. Re-submit the same content to reconcile.";
  }
  if (run.status === "timed_out") {
    return `Timed out (${run.error_code ?? "deadline"}). Nothing was stored. Retry after the dependency recovers.`;
  }
  if (run.status === "running") return "In progress.";
  return `${formatStatus(run.status)}${run.error_code ? `: ${run.error_code}` : ""}. Nothing was stored.`;
}

export function validatePaste(text: string, filename: string): string | null {
  if (!text.trim()) return "Paste some text before starting the run.";
  if (text.length > MAX_TEXT_CHARS) return `Text must be ${MAX_TEXT_CHARS} characters or fewer.`;
  if (!extensionAllowed(filename)) return `Filename must end in ${ALLOWED_EXTENSIONS.join(", ")}.`;
  return null;
}

export function validateFile(file: File): string | null {
  if (!extensionAllowed(file.name)) return `Choose a file ending in ${ALLOWED_EXTENSIONS.join(", ")}.`;
  if (file.size > MAX_FILE_BYTES) return "Files must be 512 KB or smaller.";
  return null;
}

export function extensionAllowed(name: string): boolean {
  const dot = name.lastIndexOf(".");
  return dot >= 0 && ALLOWED_EXTENSIONS.includes(name.slice(dot).toLowerCase());
}

/** Node radius grows with the number of supporting mentions, capped so hubs stay readable. */
export function nodeRadius(mentions: number): number {
  return 9 + Math.min(12, Math.max(0, mentions) * 2);
}

export function entityClass(entityType: string): string {
  return `type-${entityType.toLowerCase()}`;
}
