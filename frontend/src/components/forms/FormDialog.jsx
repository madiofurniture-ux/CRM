import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import Dialog from "@/components/ui/Dialog";
import Button from "@/components/ui/Button";
import Alert from "@/components/ui/Alert";
import DynamicForm from "@/components/forms/DynamicForm";
import { useOpenLeadCheck } from "@/components/OpenLeadDialog";
import useFormConfig from "@/hooks/useFormConfig";
import api, { formatApiError } from "@/lib/api";
import { blank, buildPayload, norm, initialValues, problems, resolveDefault, REFERENCE_LINK } from "@/lib/forms";

/** Quick Add (no `record`) or Detailed Edit (with `record`) for one module, drawn from the published form. Both save to the module's
 * own API: Quick Add POSTs a new record; Detailed Edit PUTs only the fields that changed, so everything else keeps its stored value. */
export default function FormDialog({ module, endpoint, record = null, division = "", title, onClose, onSaved, fullFormLabel, onOpenFullForm }) {
  const editing = !!record;
  const [expanded, setExpanded] = useState(editing);
  const mode = expanded ? "detail" : "quick";
  const { loading, error, config } = useFormConfig(module, mode, record?.division || division);
  const fields = useMemo(() => config?.fields || [], [config]);
  const [values, setValues] = useState({});
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);
  const [failure, setFailure] = useState("");
  const [withOpenLeadCheck, openLeadDialog] = useOpenLeadCheck();   // a lead on a number with an open lead asks first

  const shownFor = useRef(record?.id ?? null);
  useEffect(() => {
    if (!config) return;
    // A different record opened in the same drawer starts from that record (never the last one's values); the same one
    // keeps what the person already typed when the form widens from Quick to Detailed.
    const sameRecord = shownFor.current === (record?.id ?? null);
    shownFor.current = record?.id ?? null;
    if (!sameRecord) { setErrors({}); setFailure(""); }
    setValues((prev) => ({ ...initialValues(fields, record),
      ...(sameRecord ? Object.fromEntries(Object.entries(prev).filter(([k]) => fields.some((f) => f.key === k) || REFERENCE_LINK.includes(k))) : {}) }));
  }, [config, fields, record]);

  // Closing with typed-in changes asks first, so a stray Escape or backdrop click cannot throw them away.
  const dirty = useMemo(() => {
    if (!config) return false;
    if (editing) return Object.keys(buildPayload(fields, values, record)).length > 0;
    return fields.some((f) => !f.hidden && !blank(values[f.key]) && norm(values[f.key]) !== norm(initialValues([f], null)[f.key]));
  }, [config, fields, values, record, editing]);
  const close = () => { if (!dirty || saving || window.confirm("Discard your changes?")) onClose(); };

  const set = (key, v) => { setValues((p) => ({ ...p, [key]: v })); setErrors((p) => ({ ...p, [key]: undefined })); };

  const save = async () => {
    if (saving) return;
    const withAuto = { ...values };
    fields.filter((f) => f.auto && blank(withAuto[f.key])).forEach((f) => { withAuto[f.key] = resolveDefault(f, withAuto); });
    const found = problems(fields, withAuto, record);
    if (Object.keys(found).length) { setErrors(found); setFailure("Please fix the highlighted fields."); return; }
    const payload = buildPayload(fields, withAuto, record);
    if (editing && !Object.keys(payload).length) { onClose(); return; }
    setSaving(true); setFailure("");
    try {
      const res = await withOpenLeadCheck((extra) => (editing ? api.put(`/${endpoint}/${record.id}`, { ...payload, ...extra })
                                                              : api.post(`/${endpoint}`, { ...payload, ...extra })));
      if (!res) return;                 // kept the customer's existing lead: nothing saved, the form stays open
      const { data } = res;
      toast.success(editing ? "Saved" : "Added");
      onSaved?.(data);
      onClose();
    } catch (e) {
      setFailure(formatApiError(e.response?.data?.detail) || "Save failed");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog title={title || (editing ? "Edit details" : "Quick add")} onClose={close} size="lg" drawer={editing}
            footer={
              <>
                {!editing && !expanded && <Button variant="ghost" onClick={() => setExpanded(true)} data-testid="form-expand">More fields</Button>}
                {!editing && onOpenFullForm && <Button variant="ghost" onClick={() => onOpenFullForm(values)} data-testid="form-full">{fullFormLabel || "Open full form"}</Button>}
                <Button variant="secondary" onClick={close}>Cancel</Button>
                <Button onClick={save} loading={saving} disabled={loading || !!error} data-testid="form-save">{editing ? "Save changes" : "Add"}</Button>
              </>
            }>
      {loading && <p className="text-sm text-[var(--color-text-muted)]" role="status">Loading form…</p>}
      {error && <Alert tone="danger">Could not load this form. {formatApiError(error.response?.data?.detail)}</Alert>}
      {failure && <div className="mb-3"><Alert tone="danger">{failure}</Alert></div>}
      {config && <DynamicForm fields={fields} sections={config.sections} values={values} onChange={set} errors={errors} />}
      {openLeadDialog}
    </Dialog>
  );
}
