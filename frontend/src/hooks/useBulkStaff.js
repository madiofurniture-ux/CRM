import { useEffect, useState } from "react";
import api from "@/lib/api";

/**
 * The people a bulk "Change owner" can pick from (docs/BULK_ACTIONS.md): the page's own staff list when it has one,
 * otherwise /staff, read once the first time rows are ticked. Each option is {id, name, label}.
 */
export default function useBulkStaff(given, active) {
  const [list, setList] = useState(null);
  useEffect(() => {
    if (given || !active || list) return;
    api.get("/staff")
      .then(({ data }) => setList((data || []).filter((s) => s.active !== false)
        .map((s) => ({ id: s.id, name: s.name || s.username, label: s.name || s.username }))))
      .catch(() => setList([]));
  }, [given, active, list]);
  return given || list || [];
}
