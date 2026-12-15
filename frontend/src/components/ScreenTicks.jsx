import { screenGroups, screenNeeds } from "@/lib/screenLabels";
import { isRiding } from "@/lib/screens";

/**
 * Roles & Permissions → Screens (docs/ROLE_ACCESS.md "Screens on a Role"). `value` is the Role's or set's screens map
 * (id -> true / false; no key = not ticked). A Role can hide a screen that rides another module's row, and open or
 * close the screens people used to get one by one; a permission set can only add.
 */
export default function ScreenTicks({ value, onChange, isSet }) {
  const screens = value || {};
  const set = (id, v) => {
    const next = { ...screens };
    if (v === undefined) delete next[id]; else next[id] = v;
    onChange(next);
  };
  const ticked = Object.keys(screens).length;
  return (
    <div className="mb-5" data-testid="role-screens">
      <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-1">
        Screens{ticked ? ` (${ticked} ticked)` : ""}
      </div>
      <p className="text-xs text-[var(--ink-3)] mb-2">
        {isSet
          ? "Tick a screen to add it for everyone who has this set. A set never takes a screen away."
          : "Nothing here changes anyone's access until you tick it. \"As today\" keeps the screen as it opens now: through the module row, or through each person's own ticks on Users & access."}
        {" "}A screen still needs the module row named beside it: a tick here never opens data the row doesn't.
      </p>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-x-6">
        {screenGroups().map((g) => (
          <div key={g.app} className="mb-2">
            <div className="pt-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-[var(--brand)]">{g.label}</div>
            {g.items.map((item) => {
              const v = screens[item.id];
              const riding = isRiding(item.id);
              return (
                <div key={item.id} className="flex items-center gap-2 py-1 border-t border-[var(--border-light)] text-sm">
                  <div className="flex-1 min-w-0">
                    <div className="truncate">{item.label}</div>
                    <div className="text-[11px] text-[var(--ink-3)] truncate">
                      {screenNeeds(item.id) || (riding ? "" : "Opens with no module row")}
                    </div>
                  </div>
                  {isSet ? (
                    <label className="inline-flex items-center gap-1.5 text-xs shrink-0">
                      <input type="checkbox" className="accent-[var(--brand)]" checked={v === true}
                        onChange={(e) => set(item.id, e.target.checked ? true : undefined)} data-testid={`screen-${item.id}`} />
                      {riding ? "Show" : "Add"}
                    </label>
                  ) : (
                    <select value={v === true ? "on" : v === false ? "off" : "today"} data-testid={`screen-${item.id}`}
                      onChange={(e) => set(item.id, e.target.value === "on" ? true : e.target.value === "off" ? false : undefined)}
                      className="px-2 py-1 rounded-md border border-[var(--border)] bg-white text-xs shrink-0">
                      <option value="today">As today</option>
                      {!riding && <option value="on">On</option>}
                      <option value="off">{riding ? "Hide" : "Off"}</option>
                    </select>
                  )}
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}
