import { describe, expect, test } from "vitest";
import { energy, prng, seededNodes, settle, step } from "./layout";
import type { LayoutEdge, LayoutOptions } from "./layout";

const options: LayoutOptions = { width: 800, height: 500 };

describe("force layout", () => {
  test("the seeded generator is deterministic and stays within [0, 1)", () => {
    const a = prng(42);
    const b = prng(42);
    const first = [a(), a(), a()];
    expect(first).toEqual([b(), b(), b()]);
    for (const value of first) {
      expect(value).toBeGreaterThanOrEqual(0);
      expect(value).toBeLessThan(1);
    }
  });

  test("starting positions are reproducible and do not coincide", () => {
    const ids = ["a", "b", "c", "d", "e"];
    const first = seededNodes(ids, [10, 10, 10, 10, 10], 800, 500, 3);
    const again = seededNodes(ids, [10, 10, 10, 10, 10], 800, 500, 3);
    expect(first.map((n) => [n.x, n.y])).toEqual(again.map((n) => [n.x, n.y]));
    const distinct = new Set(first.map((n) => `${Math.round(n.x)},${Math.round(n.y)}`));
    expect(distinct.size).toBe(ids.length);
  });

  test("a connected pair pulled from far apart settles near the spring rest length", () => {
    const ids = ["a", "b", "c"];
    const seeds = seededNodes(ids, [10, 10, 10], 800, 500, 1);
    const a0 = seeds.find((n) => n.id === "a")!;
    const b0 = seeds.find((n) => n.id === "b")!;
    const start = Math.hypot(a0.x - b0.x, a0.y - b0.y);
    const nodes = settle(seeds, [{ source: "a", target: "b" }], options, 400);
    const a = nodes.find((n) => n.id === "a")!;
    const b = nodes.find((n) => n.id === "b")!;
    const end = Math.hypot(a.x - b.x, a.y - b.y);
    expect(end).toBeLessThan(start);
    expect(Math.abs(end - 150)).toBeLessThan(40);
  });

  test("positions always stay inside the drawing box, even for an extreme repulsion", () => {
    const ids = Array.from({ length: 30 }, (_, i) => `n${i}`);
    const nodes = settle(seededNodes(ids, ids.map(() => 12), 800, 500, 9), [], { ...options, repulsion: 1e9 }, 50);
    for (const node of nodes) {
      expect(node.x).toBeGreaterThanOrEqual(0);
      expect(node.x).toBeLessThanOrEqual(800);
      expect(node.y).toBeGreaterThanOrEqual(0);
      expect(node.y).toBeLessThanOrEqual(500);
      expect(Number.isFinite(node.x) && Number.isFinite(node.y)).toBe(true);
    }
  });

  test("the input nodes are not mutated by a step", () => {
    const nodes = seededNodes(["a", "b"], [10, 10], 800, 500, 2);
    const before = JSON.stringify(nodes);
    step(nodes, [{ source: "a", target: "b" }], options);
    expect(JSON.stringify(nodes)).toBe(before);
  });

  test("kinetic energy falls as the layout settles", () => {
    const ids = ["a", "b", "c", "d"];
    const edges: LayoutEdge[] = [{ source: "a", target: "b" }, { source: "c", target: "d" }];
    const early = step(seededNodes(ids, [10, 10, 10, 10], 800, 500, 4), edges, options);
    const late = settle(early, edges, options, 300);
    expect(energy(late)).toBeLessThan(energy(early) + 1e-9);
    expect(energy(late)).toBeLessThan(1);
  });

  test("edges to unknown nodes are ignored instead of crashing", () => {
    const nodes = seededNodes(["a"], [10], 800, 500, 1);
    expect(() => step(nodes, [{ source: "a", target: "ghost" }], options)).not.toThrow();
  });
});
