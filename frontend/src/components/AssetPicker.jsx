import { useEffect, useState } from "react";
import api from "@/lib/api";

/** Pick one of a project's installed items (GET /projects/{id}/assets) for a service ticket; "" = none. Only the
 * ticket's own project's items are offered, as the server allows (docs/DATA_MODEL_FIXES.md "Assets"). */
export default function AssetPicker({ projectId, value, onChange, className = "", testId = "asset-picker" }) {
  const [rows, setRows] = useState([]);
  useEffect(() => {
    if (!projectId) { setRows([]); return; }
    api.get(`/projects/${encodeURIComponent(projectId)}/assets`, { skipCache: true })
      .then(({ data }) => setRows(Array.isArray(data) ? data : [])).catch(() => setRows([]));
  }, [projectId]);
  if (!projectId) return null;
  return (
    <select className={className} value={value || ""} onChange={(e) => onChange(e.target.value)} data-testid={testId}
      disabled={!rows.length}>
      <option value="">{rows.length ? "Not about one item" : "No installed items recorded"}</option>
      {rows.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
    </select>
  );
}
