import { Plus, Trash2 } from "lucide-react";

// A chat menu sent with a WhatsApp message (docs/WHATSAPP.md "Chat menus, links and reports"): up to 3 reply
// buttons, or a list of up to 10 choices behind one button. The server checks the same limits (wa_menu.py).
// value: {} (no menu) | {kind: "buttons", buttons: [{title}], footer} | {kind: "list", button, rows: [{title, description}], footer}

const input = "w-full min-h-[34px] px-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)] text-sm";
const LIMIT = { buttons: 3, list: 10 };

export default function WhatsAppMenuEditor({ value, onChange, disabled = false, compact = false }) {
  const menu = value && value.kind ? value : { kind: "" };
  const items = menu.kind === "buttons" ? (menu.buttons || []) : menu.kind === "list" ? (menu.rows || []) : [];
  const key = menu.kind === "buttons" ? "buttons" : "rows";
  const setKind = (kind) => {
    if (!kind) return onChange({});
    const titles = items.map((x) => x.title).filter(Boolean);
    onChange(kind === "buttons"
      ? { kind, buttons: (titles.length ? titles : [""]).slice(0, 3).map((title) => ({ title })), footer: menu.footer || "" }
      : { kind, button: menu.button || "See options", rows: (titles.length ? titles : [""]).map((title) => ({ title, description: "" })), footer: menu.footer || "" });
  };
  const setItem = (i, patch) => onChange({ ...menu, [key]: items.map((x, j) => (j === i ? { ...x, ...patch } : x)) });
  const max = menu.kind === "buttons" ? 20 : 24;
  return (
    <div className="space-y-2" data-testid="wa-menu-editor">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="font-semibold text-[var(--color-text-muted)]">Menu</span>
        {[["", "None"], ["buttons", "Buttons (up to 3)"], ["list", "List (up to 10)"]].map(([k, l]) => (
          <label key={k || "none"} className="inline-flex items-center gap-1">
            <input type="radio" disabled={disabled} checked={menu.kind === k} onChange={() => setKind(k)} /> {l}
          </label>
        ))}
      </div>
      {menu.kind && (
        <div className={`rounded border border-dashed border-[var(--color-border)] p-2 space-y-1.5 ${compact ? "" : "max-w-xl"}`}>
          {menu.kind === "list" && (
            <input className={input} disabled={disabled} aria-label="List button" maxLength={20} placeholder="See options"
                   value={menu.button || ""} onChange={(e) => onChange({ ...menu, button: e.target.value })} />
          )}
          {items.map((x, i) => (
            <div key={i} className="flex gap-1.5">
              <input className={input} disabled={disabled} aria-label={`Choice ${i + 1}`} maxLength={max}
                     placeholder={menu.kind === "buttons" ? `Button ${i + 1}` : `Choice ${i + 1}`}
                     value={x.title || ""} onChange={(e) => setItem(i, { title: e.target.value })} />
              {menu.kind === "list" && !compact && (
                <input className={input} disabled={disabled} aria-label={`Choice ${i + 1} detail`} maxLength={72} placeholder="Short detail (optional)"
                       value={x.description || ""} onChange={(e) => setItem(i, { description: e.target.value })} />
              )}
              {!disabled && items.length > 1 && (
                <button type="button" aria-label="Remove choice" className="p-1 text-[var(--color-danger)]"
                        onClick={() => onChange({ ...menu, [key]: items.filter((_, j) => j !== i) })}><Trash2 size={14} /></button>
              )}
            </div>
          ))}
          <div className="flex items-center gap-2">
            {!disabled && items.length < LIMIT[menu.kind] && (
              <button type="button" className="inline-flex items-center gap-1 text-xs text-[var(--color-primary)]"
                      onClick={() => onChange({ ...menu, [key]: [...items, menu.kind === "list" ? { title: "", description: "" } : { title: "" }] })}>
                <Plus size={13} /> Add a choice
              </button>
            )}
            {!compact && (
              <input className={`${input} ml-auto max-w-[14rem]`} disabled={disabled} aria-label="Footer" maxLength={60} placeholder="Small text under it (optional)"
                     value={menu.footer || ""} onChange={(e) => onChange({ ...menu, footer: e.target.value })} />
            )}
          </div>
          <p className="text-[11px] text-[var(--color-text-muted)]">
            The customer taps a choice and it comes back as a message with that name, so a keyword reply set to that word answers it.
            Menus go only to people who wrote in the last 24 hours.
          </p>
        </div>
      )}
    </div>
  );
}
