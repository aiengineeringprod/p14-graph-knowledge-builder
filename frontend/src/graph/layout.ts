/**
 * Force-directed layout, pure and deterministic. Repulsion between all node pairs, springs along edges,
 * a weak pull to the centre and velocity damping. The same seed always gives the same picture, which keeps
 * screenshots and tests stable. Positions are always clamped inside the box.
 */

export interface LayoutNode {
  id: string;
  x: number;
  y: number;
  vx: number;
  vy: number;
  radius: number;
}

export interface LayoutEdge {
  source: string;
  target: string;
}

export interface LayoutOptions {
  width: number;
  height: number;
  repulsion?: number;
  spring?: number;
  springLength?: number;
  gravity?: number;
  damping?: number;
}

const DEFAULTS = { repulsion: 9000, spring: 0.03, springLength: 150, gravity: 0.004, damping: 0.82 };

/** Small deterministic PRNG (mulberry32), so layouts do not depend on Math.random(). */
export function prng(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Starting positions on a circle with a small seeded jitter, so nothing starts on top of anything else. */
export function seededNodes(ids: string[], radii: number[], width: number, height: number, seed = 7): LayoutNode[] {
  const random = prng(seed);
  const cx = width / 2;
  const cy = height / 2;
  const ring = Math.min(width, height) * 0.36;
  return ids.map((id, index) => {
    const angle = (index / Math.max(1, ids.length)) * Math.PI * 2 + random() * 0.2;
    return {
      id,
      x: cx + Math.cos(angle) * ring * (0.85 + random() * 0.3),
      y: cy + Math.sin(angle) * ring * (0.85 + random() * 0.3),
      vx: 0,
      vy: 0,
      radius: radii[index] ?? 10,
    };
  });
}

/** One integration step. Returns new node objects; the input is not mutated. */
export function step(nodes: LayoutNode[], edges: LayoutEdge[], options: LayoutOptions): LayoutNode[] {
  const o = { ...DEFAULTS, ...options };
  const next = nodes.map((node) => ({ ...node }));
  const index = new Map(next.map((node, i) => [node.id, i]));
  const forces = next.map(() => ({ fx: 0, fy: 0 }));

  for (let i = 0; i < next.length; i += 1) {
    for (let j = i + 1; j < next.length; j += 1) {
      const dx = next[i].x - next[j].x || 0.01;
      const dy = next[i].y - next[j].y || 0.01;
      const distance = Math.max(Math.hypot(dx, dy), 1);
      const force = o.repulsion / (distance * distance);
      const fx = (dx / distance) * force;
      const fy = (dy / distance) * force;
      forces[i].fx += fx;
      forces[i].fy += fy;
      forces[j].fx -= fx;
      forces[j].fy -= fy;
    }
  }

  for (const edge of edges) {
    const a = index.get(edge.source);
    const b = index.get(edge.target);
    if (a === undefined || b === undefined || a === b) continue;
    const dx = next[b].x - next[a].x;
    const dy = next[b].y - next[a].y;
    const distance = Math.max(Math.hypot(dx, dy), 1);
    const force = (distance - o.springLength) * o.spring;
    const fx = (dx / distance) * force;
    const fy = (dy / distance) * force;
    forces[a].fx += fx;
    forces[a].fy += fy;
    forces[b].fx -= fx;
    forces[b].fy -= fy;
  }

  const cx = o.width / 2;
  const cy = o.height / 2;
  for (let i = 0; i < next.length; i += 1) {
    const node = next[i];
    forces[i].fx += (cx - node.x) * o.gravity;
    forces[i].fy += (cy - node.y) * o.gravity;
    node.vx = (node.vx + forces[i].fx) * o.damping;
    node.vy = (node.vy + forces[i].fy) * o.damping;
    node.x = clamp(node.x + node.vx, node.radius + 4, o.width - node.radius - 4);
    // Keep room below each node for its label.
    node.y = clamp(node.y + node.vy, node.radius + 14, o.height - node.radius - 26);
  }
  return next;
}

/** Kinetic energy: falls towards zero as the layout settles. */
export function energy(nodes: LayoutNode[]): number {
  return nodes.reduce((total, node) => total + node.vx * node.vx + node.vy * node.vy, 0);
}

export function settle(nodes: LayoutNode[], edges: LayoutEdge[], options: LayoutOptions, steps: number): LayoutNode[] {
  let current = nodes;
  for (let i = 0; i < steps; i += 1) current = step(current, edges, options);
  return current;
}

function clamp(value: number, low: number, high: number): number {
  if (!Number.isFinite(value)) return (low + high) / 2;
  return Math.min(high, Math.max(low, value));
}
