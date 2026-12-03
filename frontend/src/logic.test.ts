import { describe, expect, test } from "vitest";
import {
  allowedClassifications, describeOutcome, entityClass, extensionAllowed, nodeRadius, predicateLabel,
  progressFraction, validateFile, validatePaste,
} from "./logic";
import type { Run, Stage } from "./types";

const base: Run = {
  id: "r", tenant_id: "t", caller_id: "c", purpose: "Load", filename: "a.md", classification: "internal",
  status: "completed", outcome: "created", document_id: "d", content_hash: "h", node_count: 3, edge_count: 2,
  rejected_count: 0, extractor: "fixture-lexicon-v1", embedding_model: "fixture", error_code: null, simulate: "none",
  stages: [], trace_id: "trace", created_at: "", updated_at: "",
};

describe("ingestion validation", () => {
  test("pasted text must be non-blank, within the limit and have an allowed extension", () => {
    expect(validatePaste("   ", "a.md")).toMatch(/Paste some text/);
    expect(validatePaste("ok", "a.exe")).toMatch(/Filename must end in/);
    expect(validatePaste("x".repeat(524289), "a.md")).toMatch(/524288 characters/);
    expect(validatePaste("ok", "a.md")).toBeNull();
  });

  test("uploads must be allowed types and at most 512 KB, with the boundary accepted", () => {
    expect(validateFile(new File(["x"], "a.pdf"))).toMatch(/Choose a file/);
    expect(validateFile(new File(["x".repeat(524288)], "a.txt"))).toBeNull();
    expect(validateFile(new File(["x".repeat(524289)], "a.txt"))).toMatch(/512 KB/);
  });

  test("extensions are matched case-insensitively and must exist", () => {
    expect(extensionAllowed("NOTES.MD")).toBe(true);
    expect(extensionAllowed("notes")).toBe(false);
  });
});

describe("outcome wording", () => {
  test("unchanged, created, unknown and timed-out runs each say what happened to storage", () => {
    expect(describeOutcome({ ...base, outcome: "unchanged" })).toMatch(/no graph writes/);
    expect(describeOutcome(base)).toMatch(/3 nodes and 2 relations/);
    expect(describeOutcome({ ...base, status: "unknown_outcome", outcome: null })).toMatch(/re-submit/i);
    expect(describeOutcome({ ...base, status: "timed_out", error_code: "DEADLINE_EXCEEDED" })).toMatch(/Nothing was stored/);
  });

  test("failures name the error code and still say nothing was stored", () => {
    expect(describeOutcome({ ...base, status: "failed", error_code: "BUDGET_EXCEEDED" })).toBe(
      "failed: BUDGET_EXCEEDED. Nothing was stored.",
    );
  });
});

describe("pipeline and graph helpers", () => {
  const stage = (name: string, status: Stage["status"]): Stage => ({ name, status, duration_ms: null, detail: "" });

  test("progress counts completed and skipped stages only", () => {
    expect(progressFraction([])).toBe(0);
    expect(progressFraction([stage("a", "completed"), stage("b", "skipped"), stage("c", "running"), stage("d", "pending")]))
      .toBe(0.5);
  });

  test("clearance lists every class at or below the caller's level", () => {
    expect(allowedClassifications("internal")).toEqual(["public", "internal"]);
    expect(allowedClassifications("restricted")).toHaveLength(4);
  });

  test("node radius is bounded so hubs stay readable", () => {
    expect(nodeRadius(0)).toBe(9);
    expect(nodeRadius(100)).toBe(21);
    expect(nodeRadius(-3)).toBe(9);
  });

  test("predicates are shown in plain words and entity types become CSS classes", () => {
    expect(predicateLabel("depends_on")).toBe("depends on");
    expect(predicateLabel("unknown_thing")).toBe("unknown thing");
    expect(entityClass("Technology")).toBe("type-technology");
  });
});
