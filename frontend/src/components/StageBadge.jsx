import { memo } from "react";
import { toneOf, safeTone, toneDotClass } from "@/lib/statusColors";

/**
 * Pill for any stage or status, coloured by what it means (lib/statusColors.js):
 * New light blue, being worked blue, waiting amber, closing purple, on the way
 * teal, done green, lost red, parked grey. Pass `wf` (a useWorkflow result) so
 * a tenant's own closed stages read as won / lost, or `tone` to force one.
 */
function StageBadge({ stage, wf = null, tone = null, title }) {
  const t = safeTone(tone || toneOf(stage, wf?.stageOf ? wf.stageOf(stage) : null));
  return (
    <span className={`tone-pill tone-pill--${t}`} data-tone={t} title={title}>
      <span className={toneDotClass(t)} aria-hidden="true" />
      {stage || "—"}
    </span>
  );
}

export default memo(StageBadge);
