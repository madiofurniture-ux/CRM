import { ArrowDown, ArrowUp, ChevronsUpDown } from "lucide-react";

/** A table heading that sorts its column when clicked (see useTableSort). `className` is the heading's own classes. */
export default function SortTh({ sorter, k, children, className = "", right = false }) {
  const on = sorter.sort.key === k;
  const dir = on ? sorter.sort.dir : "";
  return (
    <th scope="col" aria-sort={on ? (dir === "asc" ? "ascending" : "descending") : "none"} className={className}>
      <button type="button" onClick={() => sorter.toggle(k)} data-testid={`sort-${k}`}
        className={`inline-flex items-center gap-1 uppercase tracking-[inherit] font-[inherit] hover:text-[var(--ink,var(--color-text))] ${right ? "flex-row-reverse" : ""}`}
        title="Click to sort">
        {children}
        {on ? (dir === "asc" ? <ArrowUp size={11} aria-hidden="true" /> : <ArrowDown size={11} aria-hidden="true" />)
          : <ChevronsUpDown size={11} className="opacity-40" aria-hidden="true" />}
      </button>
    </th>
  );
}
