import { Check, Circle, Database, FileText, GitBranch, Loader2, Scissors, SearchCheck, ShieldCheck, SkipForward, Upload, Wand2, X } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { STAGE_ORDER, formatStatus, progressFraction } from "./logic";
import type { Run, Stage } from "./types";

const STAGE_ICON: Record<string, LucideIcon> = {
  load: Upload, redact: ShieldCheck, chunk: Scissors, extract: Wand2, validate: SearchCheck, embed: GitBranch, store: Database,
};
const STATUS_ICON: Record<string, LucideIcon> = {
  pending: Circle, running: Loader2, completed: Check, skipped: SkipForward, failed: X,
};

/** Seven stages from the persisted run record. Each shows its own status, timing and detail. */
export function Pipeline({ run }: { run?: Run }) {
  const stages: Stage[] = STAGE_ORDER.map((name) =>
    run?.stages.find((stage) => stage.name === name) ?? { name, status: "pending", duration_ms: null, detail: "" });
  const fraction = progressFraction(stages);
  return <div className="pipeline" aria-label="Ingestion pipeline progress">
    <div className="pipeline-bar" role="progressbar" aria-label="Pipeline progress" aria-valuemin={0}
      aria-valuemax={100} aria-valuenow={Math.round(fraction * 100)}><span style={{ width: `${fraction * 100}%` }} /></div>
    <ol className="pipeline-track">{stages.map((stage, index) => {
      const Icon = STAGE_ICON[stage.name] ?? FileText;
      const StatusIcon = STATUS_ICON[stage.status];
      const timing = stage.duration_ms === null ? "" : ` / ${stage.duration_ms} ms`;
      const linkDone = stage.status === "completed" || stage.status === "skipped";
      return <li key={stage.name} data-stage={stage.name} data-status={stage.status}
        className={`stage-node ${stage.status}`} aria-label={`${stage.name} ${formatStatus(stage.status)}`}>
        <span className="stage-orb"><Icon size={18} /></span>
        <div className="stage-copy">
          <strong>{stage.name}</strong>
          <span className="stage-state"><StatusIcon size={12} className={stage.status === "running" ? "spin" : undefined} />
            {formatStatus(stage.status)}{timing}</span>
          <small>{stage.detail || "Waiting"}</small>
        </div>
        {index < STAGE_ORDER.length - 1 && <span aria-hidden="true"
          className={`stage-link ${linkDone ? "done" : ""} ${stage.status === "running" ? "flowing" : ""}`} />}
      </li>;
    })}</ol>
  </div>;
}
