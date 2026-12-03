import { useEffect, useMemo, useState } from "react";
import { entityClass, nodeRadius, predicateLabel } from "../logic";
import type { GraphEdge, GraphNode, Selection } from "../types";
import { energy, seededNodes, settle, step } from "./layout";
import type { LayoutEdge, LayoutNode } from "./layout";

export const CANVAS_WIDTH = 880;
export const CANVAS_HEIGHT = 520;
const FRAMES = 240;

export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches === true;
}

interface Props {
  nodes: GraphNode[];
  edges: GraphEdge[];
  selection: Selection | null;
  onSelect: (selection: Selection) => void;
  reducedMotion?: boolean;
}

/**
 * Inline SVG force-directed graph. The layout animates frame by frame (requestAnimationFrame) until it settles.
 * With reduced motion the layout is computed up front and drawn once. Every node and edge is keyboard-operable.
 */
export function GraphCanvas({ nodes, edges, selection, onSelect, reducedMotion = prefersReducedMotion() }: Props) {
  const layoutEdges: LayoutEdge[] = useMemo(
    () => edges.map((edge) => ({ source: edge.source_id, target: edge.target_id })),
    [edges],
  );
  const initial = useMemo(
    () =>
      seededNodes(nodes.map((n) => n.id), nodes.map((n) => nodeRadius(n.mention_count)), CANVAS_WIDTH, CANVAS_HEIGHT),
    [nodes],
  );
  const [positions, setPositions] = useState<LayoutNode[] | null>(null);

  useEffect(() => {
    const options = { width: CANVAS_WIDTH, height: CANVAS_HEIGHT };
    if (reducedMotion) {
      setPositions(settle(initial, layoutEdges, options, 320));
      return undefined;
    }
    let current = initial;
    let remaining = FRAMES;
    let frame = 0;
    const tick = () => {
      current = step(current, layoutEdges, options);
      setPositions(current);
      remaining -= 1;
      if (remaining > 0 && energy(current) > 0.02) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [initial, layoutEdges, reducedMotion]);

  const shown = positions && positions.length === nodes.length ? positions : initial;
  const at = new Map(shown.map((p) => [p.id, p]));
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const select = (selection: Selection) => onSelect(selection);

  if (nodes.length === 0) {
    return <p className="muted">No readable nodes yet. Ingest a document in Ingest Lab.</p>;
  }

  return (
    <svg className="graph-svg" viewBox={`0 0 ${CANVAS_WIDTH} ${CANVAS_HEIGHT}`} role="img"
      aria-label={`Knowledge graph with ${nodes.length} nodes and ${edges.length} relations`}>
      <g className="graph-edges">
        {edges.map((edge) => {
          const a = at.get(edge.source_id);
          const b = at.get(edge.target_id);
          if (!a || !b) return null;
          const active = selection?.kind === "edge" && selection.id === edge.id;
          const label = `${edge.source_name} ${predicateLabel(edge.predicate)} ${edge.target_name}`;
          return (
            <g key={edge.id} className={`graph-edge ${active ? "active" : ""}`}>
              <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} className="edge-line" />
              <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} className="edge-hit" role="button" tabIndex={0}
                aria-label={`Relation: ${label}`} data-edge-id={edge.id}
                onClick={() => select({ kind: "edge", id: edge.id })}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") select({ kind: "edge", id: edge.id });
                }}>
                <title>{label}</title>
              </line>
              <text x={(a.x + b.x) / 2} y={(a.y + b.y) / 2 - 4} className="edge-label" textAnchor="middle">
                {predicateLabel(edge.predicate)}
              </text>
            </g>
          );
        })}
      </g>
      <g className="graph-nodes">
        {shown.map((point) => {
          const node = byId.get(point.id);
          if (!node) return null;
          const active = selection?.kind === "node" && selection.id === node.id;
          return (
            <g key={node.id} transform={`translate(${point.x.toFixed(1)} ${point.y.toFixed(1)})`}
              className={`graph-node ${entityClass(node.entity_type)} ${active ? "active" : ""}`}
              role="button" tabIndex={0} data-node-id={node.id}
              aria-label={`${node.name}, ${node.entity_type}, ${node.mention_count} mention${node.mention_count === 1 ? "" : "s"}`}
              onClick={() => select({ kind: "node", id: node.id })}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") select({ kind: "node", id: node.id });
              }}>
              <circle r={point.radius} />
              <text className="node-label" y={point.radius + 14} textAnchor="middle">{node.name}</text>
            </g>
          );
        })}
      </g>
    </svg>
  );
}
