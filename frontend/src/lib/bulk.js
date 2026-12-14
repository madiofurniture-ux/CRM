// Bulk actions on a list (docs/BULK_ACTIONS.md): the server takes up to 200 records a call, so a bigger selection is
// sent in turns, one after the other, as one batch (the first answer's batch id goes with the rest). Each answer says
// what changed, what was skipped and why, and which customer messages were held back.

export const BULK_CHUNK = 200;

/** Splits ids into turns of at most `size`. */
export function chunks(ids, size = BULK_CHUNK) {
  const out = [];
  for (let i = 0; i < ids.length; i += size) out.push(ids.slice(i, i + size));
  return out;
}

const emptyResult = () => ({ batch_id: "", done: [], skipped: [], held_messages: [], done_count: 0, skipped_count: 0 });

/** Folds one turn's answer into the running result. */
export function mergeResult(acc, part) {
  const done = [...acc.done, ...(part?.done || [])];
  const skipped = [...acc.skipped, ...(part?.skipped || [])];
  return {
    batch_id: acc.batch_id || part?.batch_id || "",
    action: part?.action || acc.action,
    done, skipped,
    held_messages: [...acc.held_messages, ...(part?.held_messages || [])],
    done_count: done.length, skipped_count: skipped.length,
  };
}

/**
 * Sends the change in turns. `post(body)` is the API call (returns the answer's data); `onProgress(doneSoFar, all)`
 * after each turn. A turn that fails stops the run: the result so far comes back with `error` set, and the ids that
 * weren't sent are listed as skipped so nothing is silently dropped.
 */
export async function runBulk(post, ids, action, value, onProgress) {
  let acc = emptyResult();
  const turns = chunks(ids);
  for (let i = 0; i < turns.length; i += 1) {
    try {
      const part = await post({ ids: turns[i], action, value, ...(acc.batch_id ? { batch_id: acc.batch_id } : {}) });
      acc = mergeResult(acc, part);
    } catch (e) {
      const rest = turns.slice(i).flat().map((id) => ({ id, name: "", reason: "Not sent: the change stopped" }));
      return { ...mergeResult(acc, { skipped: rest }), error: e };
    }
    onProgress?.(Math.min((i + 1) * BULK_CHUNK, ids.length), ids.length);
  }
  return acc;
}

/** "47 changed, 3 skipped" — the one line the result opens with. */
export function resultLine(result, noun = "records") {
  const n = (x) => x.toLocaleString("en-IN");
  const parts = [`${n(result.done_count || 0)} changed`];
  if (result.skipped_count) parts.push(`${n(result.skipped_count)} skipped`);
  const held = (result.held_messages || []).length;
  if (held) parts.push(`${n(held)} customer message${held === 1 ? "" : "s"} held back`);
  return result.done_count || result.skipped_count ? parts.join(", ") : `No ${noun} changed`;
}

/** The ticked ids that are still among `rows` (by id). The same Set comes back when nothing dropped, so a page can
 * call this on every new list without re-rendering for nothing. */
export function keepVisible(selected, rows) {
  if (!selected.size) return selected;
  const shown = new Set((rows || []).map((r) => r.id));
  const kept = [...selected].filter((id) => shown.has(id));
  return kept.length === selected.size ? selected : new Set(kept);
}
