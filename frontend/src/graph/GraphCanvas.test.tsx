// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import type { GraphEdge, GraphNode } from "../types";
import { GraphCanvas } from "./GraphCanvas";

afterEach(cleanup);

const node = (id: string, name: string, mentions = 1): GraphNode => ({
  id, name, entity_type: "Organization", description: "", classification: "internal",
  mention_count: mentions, degree: 1,
});
const nodes = [node("1", "Northwind Logistics", 2), node("2", "PostgreSQL")];
const edges: GraphEdge[] = [{
  id: "10", source_id: "1", target_id: "2", source_name: "Northwind Logistics", target_name: "PostgreSQL",
  predicate: "uses", classification: "internal", support_count: 1,
}];

test("renders an accessible inline SVG with one button per node and per relation", () => {
  render(<GraphCanvas nodes={nodes} edges={edges} selection={null} onSelect={() => {}} reducedMotion />);
  expect(screen.getByRole("img", { name: /2 nodes and 1 relations/ })).toBeTruthy();
  expect(screen.getByRole("button", { name: /Northwind Logistics, Organization, 2 mentions/ })).toBeTruthy();
  expect(screen.getByRole("button", { name: /Relation: Northwind Logistics uses PostgreSQL/ })).toBeTruthy();
});

test("clicking a node or pressing Enter on it selects that node", () => {
  const onSelect = vi.fn();
  render(<GraphCanvas nodes={nodes} edges={edges} selection={null} onSelect={onSelect} reducedMotion />);
  fireEvent.click(screen.getByRole("button", { name: /^PostgreSQL,/ }));
  expect(onSelect).toHaveBeenLastCalledWith({ kind: "node", id: "2" });
  fireEvent.keyDown(screen.getByRole("button", { name: /Northwind Logistics, Organization/ }), { key: "Enter" });
  expect(onSelect).toHaveBeenLastCalledWith({ kind: "node", id: "1" });
});

test("clicking a relation selects the edge so its provenance can be shown", () => {
  const onSelect = vi.fn();
  render(<GraphCanvas nodes={nodes} edges={edges} selection={null} onSelect={onSelect} reducedMotion />);
  fireEvent.click(screen.getByRole("button", { name: /Relation:/ }));
  expect(onSelect).toHaveBeenLastCalledWith({ kind: "edge", id: "10" });
});

test("an empty graph shows guidance instead of an empty canvas", () => {
  render(<GraphCanvas nodes={[]} edges={[]} selection={null} onSelect={() => {}} reducedMotion />);
  expect(screen.getByText(/No readable nodes yet/)).toBeTruthy();
});
