import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { ArrowLeft, Eraser, Eye, FileText, Loader2, Palette, Save, Square, Trash2, Upload, Wand2 } from "lucide-react";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import PicklistSelect from "@/components/PicklistSelect";
import { useTenantConfig } from "@/context/TenantConfigContext";
import api from "@/lib/api";
import { loadPdfJs } from "@/lib/pdfjs";
import { healPatch, blurPatch, edgeColour } from "@/lib/patches";
import { MAX_BROCHURE_BYTES, brochureProblem, rebrandError, resultOrder } from "@/lib/rebrandPages";

const field = "w-full px-3 py-2 rounded-lg bg-[var(--color-surface)] border border-[var(--color-border)] text-sm";
const WHY = { contact: "Contact", name: "Partner name", jurisdiction: "Jurisdiction", logo: "Logo", remembered: "Seen before" };

/** Catalogues → Rebrand a partner brochure (docs/BROCHURE_REBRAND.md).
 * Upload a partner's finished brochure PDF; every page is shown with what will
 * change (their name rewritten, contacts and logos out, the division's logo
 * in). Staff adjust it, cover anything printed inside a photo, make the PDF,
 * check it and save it as a catalogue. */
export default function BrochureRebrand() {
  const navigate = useNavigate();
  const { divisions } = useTenantConfig();
  const [form, setForm] = useState({ division: "MAP", terms: "", replacement: "MAP", file: null });
  const [company, setCompany] = useState(null);
  const [reading, setReading] = useState(false);
  const [job, setJob] = useState(null);
  const [runs, setRuns] = useState({});          // id -> {action, text}
  const [images, setImages] = useState({});      // id -> remove?
  const [blocks, setBlocks] = useState([]);      // logo / contact blocks, with page
  const [boxes, setBoxes] = useState([]);        // covers drawn by staff
  const [drop, setDrop] = useState([]);
  const [links, setLinks] = useState(true);
  const [page, setPage] = useState(0);
  const [view, setView] = useState("original");
  const [built, setBuilt] = useState(null);      // {report, size_bytes, nonce}
  const [building, setBuilding] = useState(false);
  const [save, setSave] = useState({ title: "", kind: "Brochure", audience: "external", notes: "" });
  const [saving, setSaving] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const [look, setLook] = useState(null);        // our cover, back cover and page marks (see LookPanel)

  useEffect(() => {
    let live = true;
    api.get(`/catalogues/rebrand/defaults?division=${encodeURIComponent(form.division)}`, { skipCache: true })
      .then(({ data }) => {
        if (!live) return;
        setCompany(data);
        setForm((f) => ({ ...f, terms: f.terms || data.terms || "", replacement: data.replacement || f.replacement }));
      }).catch(() => {});
    return () => { live = false; };
  }, [form.division]);

  const read = async () => {
    if (!form.file) { toast.error("Choose the partner's brochure PDF"); return; }
    if (!form.terms.trim()) { toast.error("Type the partner's names to take out"); return; }
    setReading(true);
    const problem = brochureProblem({ name: form.file.name, size: form.file.size, ...(await countPages(form.file)) });
    if (problem) { setReading(false); toast.error(problem, { duration: 12000 }); return; }
    const fd = new FormData();
    fd.append("file", form.file);
    fd.append("division", form.division);
    fd.append("terms", form.terms);
    fd.append("replacement", form.replacement);
    try {
      const { data } = await api.post("/catalogues/rebrand", fd, { timeout: 180000 });
      setJob(data);
      const r = {};
      const im = {};
      const bl = [];
      data.pages.forEach((p) => {
        p.runs.forEach((x) => { if (x.action !== "keep") r[x.id] = { action: x.action, text: x.new_text }; });
        p.images.forEach((x) => { im[x.id] = !!x.remove; });
        p.blocks.forEach((b) => bl.push({ ...b, page: p.n }));
      });
      const seen = (data.boxes || []).map((b, i) => ({ ...b, id: `r${i}`, mode: b.mode === "flat" ? "fill" : b.mode }));
      const lk = { ...(data.look || {}) };
      delete lk.pictures;
      delete lk.palette;
      setRuns(r); setImages(im); setBlocks(bl); setBoxes(seen); setDrop([]); setPage(0); setView("original"); setBuilt(null);
      setLook(data.look ? lk : null);
      setSave((s) => ({ ...s, title: s.title || form.file.name.replace(/\.pdf$/i, "").replace(/[_-]+/g, " ") }));
      const s = data.summary;
      toast.success(`${s.text_changes} text changes and ${s.pictures_out} pictures found across ${s.pages} pages`);
      const f = data.finder || {};
      if (f.error) toast.error(f.error);
      else if (f.on && f.found) toast.success(`Their logo or name found ${f.found} times inside the photos: covered with ours (check each one)`);
      if (f.on && f.buckets) toast.success(`${f.buckets} paint bucket${f.buckets > 1 ? "s" : ""} found: made black when you make the brochure`);
    } catch (e) {
      toast.error(rebrandError(e, "Couldn't read the brochure"), { duration: 12000 });
    } finally {
      setReading(false);
    }
  };

  const decisions = () => ({
    title: save.title,
    runs, images, links, drop_pages: drop,
    blocks: blocks.map((b) => ({ ...b, lines: b.kind === "contact" ? (b.lines || []) : undefined })),
    boxes: boxes.map(({ page: p, box, fill, patch, logo, mode, picture, angle, opacity }) => (
      { page: p, box, fill, patch, logo, mode: mode === "fill" ? "flat" : mode, picture, angle, opacity })),
    look: look || undefined,
  });

  const build = async () => {
    setBuilding(true);
    try {
      const { data } = await api.post(`/catalogues/rebrand/${job.id}/build`, decisions(), { timeout: 180000 });
      setBuilt({ ...data, nonce: Date.now() });
      setView("result");
      const left = data.report.remaining || [];
      if (left.length) toast.warning(`Made. ${left.length} line${left.length > 1 ? "s" : ""} still look like the partner's — check them.`);
      else toast.success("Rebranded PDF made. Check each page, then save it.");
    } catch (e) {
      toast.error(rebrandError(e, "Couldn't make the PDF"));
    } finally {
      setBuilding(false);
    }
  };

  const saveIt = async () => {
    setSaving(true);
    try {
      await api.post(`/catalogues/rebrand/${job.id}/save`, { ...save, division: form.division });
      toast.success("Saved to Catalogues");
      navigate("/catalogues");
    } catch (e) {
      toast.error(rebrandError(e, "Couldn't save it"));
    } finally {
      setSaving(false);
    }
  };

  const changed = () => setBuilt((b) => (b ? { ...b, stale: true } : b));
  const p = job?.pages?.[page];
  const order = useMemo(() => resultOrder(job?.pages?.length || 0, drop, look), [job, drop, look]);

  return (
    <>
      <Topbar title="Rebrand a partner brochure"
              subtitle={job ? `${job.file_name} · ${job.pages.length} pages` : "Their brochure, with your name and logo"} />
      <SectionTabs group="catalogues" />
      <div className="p-4 sm:p-6 space-y-4" data-testid="brochure-rebrand-page">
        <button type="button" className="lx-btn inline-flex items-center gap-1" onClick={() => navigate("/catalogues")}>
          <ArrowLeft size={14} /> Catalogues</button>
        {!job ? (
          <div className="max-w-2xl rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-5 space-y-4">
            <p className="text-sm text-[var(--color-text-muted)]">
              Upload the brochure a partner sent. Their name is rewritten in the brochure's own font, their addresses,
              phone numbers, e-mails, websites, social handles and logos come out, and your division's logo and contact
              details go in. You check every page before anything is saved.
            </p>
            <label className="block text-sm font-medium">Brochure (PDF)
              <input type="file" accept="application/pdf,.pdf" className={`${field} mt-1`} data-testid="rebrand-file"
                     onChange={(e) => setForm({ ...form, file: e.target.files?.[0] || null })} />
            </label>
            <div className="grid sm:grid-cols-2 gap-3">
              <label className="block text-sm font-medium">Division
                <select className={`${field} mt-1`} value={form.division} data-testid="rebrand-division"
                        onChange={(e) => setForm({ ...form, division: e.target.value, terms: "" })}>
                  {(divisions?.length ? divisions.map((d) => d.slug) : ["MAP"]).map((d) => <option key={d} value={d}>{d}</option>)}
                </select>
              </label>
              <label className="block text-sm font-medium">Their name becomes
                <input className={`${field} mt-1`} value={form.replacement} maxLength={60} data-testid="rebrand-replacement"
                       onChange={(e) => setForm({ ...form, replacement: e.target.value })} placeholder="MAP" />
              </label>
            </div>
            <label className="block text-sm font-medium">Partner's names to take out
              <input className={`${field} mt-1`} value={form.terms} data-testid="rebrand-terms"
                     onChange={(e) => setForm({ ...form, terms: e.target.value })}
                     placeholder="Aarka Paints, Aarka, Heuristic Formulations" />
              <span className="block text-xs text-[var(--color-text-muted)] mt-1">
                Brand and company names, separated by commas. Remembered for this division's next brochure.</span>
            </label>
            {company && !company.has_logo && (
              <p className="text-xs text-[var(--color-warning,#b45309)]">This division has no logo file yet, so the partner's logo is taken out without one in its place.</p>
            )}
            <button type="button" className="lx-btn lx-btn--brand inline-flex items-center gap-1" onClick={read} disabled={reading}
                    data-testid="rebrand-read">
              {reading ? <Loader2 size={14} className="animate-spin" /> : <Upload size={14} />} {reading ? "Reading the brochure…" : "Read brochure"}
            </button>
          </div>
        ) : (
          <div className="grid lg:grid-cols-[minmax(0,1fr)_22rem] gap-4">
            <div className="space-y-2 min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <div className="inline-flex rounded-lg border border-[var(--color-border)] overflow-hidden text-sm" role="tablist">
                  <button type="button" role="tab" aria-selected={view === "original"} onClick={() => setView("original")}
                          className={`px-3 py-1.5 ${view === "original" ? "bg-[var(--color-primary)] text-white" : "bg-[var(--color-surface)]"}`}>Review</button>
                  <button type="button" role="tab" aria-selected={view === "result"} disabled={!built} onClick={() => setView("result")}
                          data-testid="rebrand-view-result"
                          className={`px-3 py-1.5 ${view === "result" ? "bg-[var(--color-primary)] text-white" : "bg-[var(--color-surface)]"} disabled:opacity-50`}>
                    Rebranded{built?.stale ? " (old)" : ""}</button>
                </div>
                <button type="button" className="lx-btn lx-btn--brand inline-flex items-center gap-1" onClick={build} disabled={building}
                        data-testid="rebrand-build">
                  {building ? <Loader2 size={14} className="animate-spin" /> : <Wand2 size={14} />} {built ? "Make it again" : "Make rebranded PDF"}
                </button>
                <button type="button" className="lx-btn inline-flex items-center gap-1" onClick={() => { setJob(null); setBuilt(null); }}>
                  <Upload size={14} /> Another brochure</button>
              </div>
              <PageStrip count={job.pages.length} page={page} setPage={setPage} drop={drop} />
              {view === "original" && look && ((page === 0 && look.cover?.on && look.cover?.replace) ||
                (page === job.pages.length - 1 && look.back?.on && look.back?.replace)) && (
                <p className="text-xs rounded-lg bg-[var(--color-surface-2,#f4f4f5)] px-3 py-2" data-testid="rebrand-replaced-note">
                  Our {page === 0 ? "cover" : "back cover"} takes this page's place (see "Our look"). Make the PDF to see it.</p>
              )}
              {view === "original" ? (
                <PageEditor key={`o-${job.id}`} job={job} page={p} runs={runs} setRuns={(f) => { setRuns(f); changed(); }}
                            images={images} setImages={(f) => { setImages(f); changed(); }} blocks={blocks}
                            boxes={boxes} setBoxes={(f) => { setBoxes(f); changed(); }} showAll={showAll} look={look} />
              ) : (
                <ResultView key={`r-${built?.nonce}`} jobId={job.id} page={page} order={order} />
              )}
            </div>
            <aside className="space-y-3 text-sm">
              {view === "result" && built && <Report built={built} order={order} setPage={setPage} jobId={job.id} />}
              {view === "original" && look && (
                <LookPanel look={look} setLook={(f) => { setLook(f); changed(); }} pictures={job.look?.pictures || []}
                           palette={job.look?.palette || {}} page={page} last={job.pages.length - 1} />
              )}
              {view === "original" && p && (
                <PagePanel page={p} runs={runs} setRuns={(f) => { setRuns(f); changed(); }} images={images}
                           setImages={(f) => { setImages(f); changed(); }} blocks={blocks}
                           setBlocks={(f) => { setBlocks(f); changed(); }} boxes={boxes}
                           setBoxes={(f) => { setBoxes(f); changed(); }} drop={drop}
                           setDrop={(f) => { setDrop(f); changed(); }} showAll={showAll} setShowAll={setShowAll} />
              )}
              {view === "original" && job.links?.length > 0 && (
                <label className="flex items-start gap-2 rounded-lg border border-[var(--color-border)] p-3">
                  <input type="checkbox" checked={links} onChange={(e) => { setLinks(e.target.checked); changed(); }} className="mt-0.5" />
                  <span>Take out the {job.links.length} link{job.links.length > 1 ? "s" : ""} to websites and e-mail</span>
                </label>
              )}
              {built && (
                <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 space-y-2" data-testid="rebrand-save">
                  <div className="font-semibold">Save to Catalogues</div>
                  {built.stale && <p className="text-xs text-[var(--color-warning,#b45309)]">You changed something since it was made: make it again before saving.</p>}
                  <input className={field} value={save.title} onChange={(e) => setSave({ ...save, title: e.target.value })} placeholder="Title" aria-label="Title" data-testid="rebrand-title" />
                  <PicklistSelect list="catalogue_types" value={save.kind} onChange={(v) => setSave({ ...save, kind: v })} placeholder="Type" className={field} ariaLabel="Type" />
                  <select className={field} value={save.audience} onChange={(e) => setSave({ ...save, audience: e.target.value })} aria-label="Who it's for">
                    <option value="external">Customers &amp; architects</option>
                    <option value="internal">Staff only</option>
                  </select>
                  <button type="button" className="lx-btn lx-btn--brand inline-flex items-center gap-1 w-full justify-center"
                          disabled={saving || built.stale || !save.title.trim()} onClick={saveIt} data-testid="rebrand-save-btn">
                    {saving ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />} Save catalogue
                  </button>
                </div>
              )}
            </aside>
          </div>
        )}
      </div>
    </>
  );
}

function PageStrip({ count, page, setPage, drop }) {
  return (
    <div className="flex gap-1 overflow-x-auto pb-1" role="tablist" aria-label="Pages">
      {Array.from({ length: count }, (_, i) => (
        <button key={i} type="button" role="tab" aria-selected={i === page} onClick={() => setPage(i)}
                className={`min-w-[2.25rem] px-2 py-1 rounded-md border text-xs ${i === page ? "bg-[var(--color-primary)] text-white border-[var(--color-primary)]" : "border-[var(--color-border)] bg-[var(--color-surface)]"} ${drop.includes(i) ? "line-through opacity-60" : ""}`}>
          {i + 1}
        </button>
      ))}
    </div>
  );
}

/** The brochure's page count and whether it is password-locked, read in the browser before it is uploaded
 * ({pages: null} when PDF.js can't tell: the server then decides). Too big a file isn't opened here. */
async function countPages(file) {
  if (!file || file.size > MAX_BROCHURE_BYTES) return { pages: null };
  let d = null;
  try {
    const lib = await loadPdfJs();
    d = await lib.getDocument({ data: new Uint8Array(await file.arrayBuffer()) }).promise;
    return { pages: d.numPages };
  } catch (e) {
    return { pages: null, locked: e?.name === "PasswordException" };
  } finally {
    d?.destroy?.();
  }
}

/** Opens a PDF (as bytes from the server) with PDF.js. */
function usePdf(path) {
  const [doc, setDoc] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    let d = null;
    setDoc(null);
    (async () => {
      try {
        const lib = await loadPdfJs();
        const { data } = await api.get(path, { responseType: "arraybuffer", skipCache: true, timeout: 180000 });
        d = await lib.getDocument({ data: new Uint8Array(data) }).promise;
        if (live) setDoc(d); else d.destroy();
      } catch (e) {
        if (live) setError(e?.message || "Couldn't open the PDF");
      }
    })();
    return () => { live = false; d?.destroy?.(); };
  }, [path]);
  return { doc, error };
}

/** Renders one page to a canvas that fits its box; returns the canvas and the CSS scale (pixels per point). */
function PageCanvas({ doc, n, onDraw, children, onPointer }) {
  const wrap = useRef(null);
  const canvas = useRef(null);
  const [width, setWidth] = useState(0);
  const [scale, setScale] = useState(0);
  useEffect(() => {
    const el = wrap.current;
    if (!el) return undefined;
    const ro = new ResizeObserver(() => setWidth(Math.min(el.clientWidth, 900)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  useEffect(() => {
    if (!doc || !width || !canvas.current) return undefined;
    let live = true;
    let task = null;
    (async () => {
      const pg = await doc.getPage(n + 1);
      const base = pg.getViewport({ scale: 1 });
      const s = width / base.width;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const vp = pg.getViewport({ scale: s * dpr });
      const c = canvas.current;
      if (!live || !c) return;
      c.width = vp.width; c.height = vp.height;
      c.style.width = `${width}px`; c.style.height = `${vp.height / dpr}px`;
      task = pg.render({ canvasContext: c.getContext("2d"), viewport: vp });
      await task.promise.catch(() => {});
      if (live) { setScale(s); onDraw?.(c, s * dpr); }
    })();
    return () => { live = false; task?.cancel?.(); };
  }, [doc, n, width, onDraw]);
  return (
    <div ref={wrap} className="w-full">
      <div className="relative inline-block touch-none select-none" onPointerDown={onPointer?.down}
           onPointerMove={onPointer?.move} onPointerUp={onPointer?.up}>
        <canvas ref={canvas} className="block rounded-md shadow-sm border border-[var(--color-border)]" />
        {scale > 0 && children?.(scale)}
      </div>
    </div>
  );
}

const PATCH_MODES = [["heal", "Fill from around it"], ["blur", "Blur"], ["fill", "Flat colour"], ["black", "Make the bucket black"]];

function PageEditor({ job, page, runs, setRuns, images, setImages, blocks, boxes, setBoxes, showAll, look }) {
  const { doc, error } = usePdf(`/catalogues/rebrand/${job.id}/file?which=original`);
  const drawn = useRef({ canvas: null, px: 1 });
  const drag = useRef(null);
  const [draft, setDraft] = useState(null);
  const [cover, setCover] = useState(false);
  const [tick, setTick] = useState(0);
  const onDraw = useCallback((c, px) => { drawn.current = { canvas: c, px }; setTick((t) => t + 1); }, []);
  // Covers remembered from the partner's earlier brochures come without a picture: make it from this page.
  useEffect(() => {
    if (!tick || !page) return;
    const missing = boxes.filter((b) => b.page === page.n && !b.patch && (b.mode === "heal" || b.mode === "blur"));
    if (!missing.length || !drawn.current.canvas) return;
    setBoxes((list) => list.map((b) => (missing.includes(b) ? { ...b, ...makePatch(drawn.current, b.box, page.height, b.mode) } : b)));
  }, [tick]); // eslint-disable-line react-hooks/exhaustive-deps
  if (error) return <p className="text-sm text-[var(--color-danger)]">{error}</p>;
  if (!doc || !page) return <div className="py-16 text-center text-[var(--color-text-muted)]"><Loader2 className="animate-spin inline" size={18} /> Opening the brochure…</div>;
  const H = page.height;
  const toBox = (b, s) => ({ left: b[0] * s, top: (H - b[3]) * s, width: Math.max(2, (b[2] - b[0]) * s), height: Math.max(2, (b[3] - b[1]) * s) });
  const point = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  };
  const pointer = cover ? {
    down: (e) => { drag.current = point(e); setDraft(null); e.currentTarget.setPointerCapture?.(e.pointerId); },
    move: (e) => { if (drag.current) { const q = point(e); setDraft([drag.current, q]); } },
    up: () => {
      const d = draft;
      drag.current = null;
      setDraft(null);
      if (!d) return;
      const s = drawn.current.px / Math.min(window.devicePixelRatio || 1, 2);
      const [a, b] = d;
      const x0 = Math.min(a[0], b[0]) / s; const x1 = Math.max(a[0], b[0]) / s;
      const yTop = Math.min(a[1], b[1]) / s; const yBot = Math.max(a[1], b[1]) / s;
      if (x1 - x0 < 4 || yBot - yTop < 4) return;
      const box = [x0, H - yBot, x1, H - yTop].map((v) => Math.round(v * 100) / 100);
      const made = makePatch(drawn.current, box, H, "heal");
      setBoxes((list) => [...list, { id: `b${Date.now()}`, page: page.n, box, mode: "heal", ...made, logo: "" }]);
      setCover(false);
    },
  } : undefined;

  const pageBoxes = boxes.filter((b) => b.page === page.n);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--color-text-muted)]">
        <button type="button" className={`lx-btn inline-flex items-center gap-1 ${cover ? "lx-btn--brand" : ""}`} onClick={() => setCover(!cover)}
                data-testid="rebrand-cover">
          <Square size={14} /> {cover ? "Drag over it on the page…" : "Cover something in a photo"}</button>
        <span><b className="text-[#b91c1c]">Red</b> comes out · <b className="text-[#b45309]">amber</b> is reworded · <b className="text-[#15803d]">green</b> gets the logo · <b className="text-[#1d4ed8]">blue</b> is your cover · <b className="text-[#111827]">dashed black</b> is a bucket made black (draw a box round a white bucket and pick “Make the bucket black”)</span>
      </div>
      <PageCanvas doc={doc} n={page.n} onDraw={onDraw} onPointer={pointer}>
        {(s) => (
          <>
            {page.runs.map((r) => {
              const want = runs[r.id];
              const act = want?.action || "keep";
              if (act === "keep" && !showAll) return null;
              const tone = act === "remove" ? "#dc2626" : act === "replace" ? "#d97706" : "#9ca3af";
              return (
                <button key={r.id} type="button" title={`${r.text}${act === "replace" ? ` → ${want.text}` : ""}`}
                        className="absolute rounded-sm" style={{ ...toBox(r.bbox, s), border: `1.5px solid ${tone}`, background: `${tone}22`, pointerEvents: cover ? "none" : "auto" }}
                        onClick={() => setRuns((m) => {
                          const cur = m[r.id]?.action || "keep";
                          const next = cur === "remove" ? "keep" : "remove";
                          return { ...m, [r.id]: { action: next, text: next === "remove" ? "" : r.text } };
                        })} />
              );
            })}
            {page.images.filter((im) => (im.bbox[2] - im.bbox[0]) * (im.bbox[3] - im.bbox[1]) < 0.3 * page.width * page.height).map((im) => (
              <button key={im.id} type="button" title={images[im.id] ? "Comes out (tap to keep)" : "Picture (tap to take out)"}
                      className="absolute" style={{ ...toBox(im.bbox, s), border: images[im.id] ? "2px solid #dc2626" : "1px dashed #9ca3af", background: images[im.id] ? "#dc262633" : "transparent", pointerEvents: cover ? "none" : "auto" }}
                      onClick={() => setImages((m) => ({ ...m, [im.id]: !m[im.id] }))} />
            ))}
            {blocks.filter((b) => b.page === page.n && b.kind === "logo" && b.on).map((b) => (
              <div key={b.id} className="absolute pointer-events-none" style={{ ...toBox(b.spot || b.box, s), border: "2px dashed #16a34a" }} />
            ))}
            {look?.marks?.on && (look.marks.pages || []).filter((m) => m.page === page.n && m.on).map((m) => (
              <div key={`m${m.page}`} title="Our small logo" className="absolute pointer-events-none"
                   style={{ ...toBox(m.box, s), border: "2px dashed #16a34a" }} />
            ))}
            {pageBoxes.map((b) => (
              <div key={b.id} title={b.mode === "black" ? "This bucket is made black" : undefined} className="absolute pointer-events-none"
                   style={{ ...toBox(b.box, s), border: b.mode === "black" ? "2px dashed #111827" : "2px solid #2563eb",
                            background: b.mode === "black" ? "#11182733" : b.patch ? `center / 100% 100% no-repeat url(${b.patch})` : b.fill }} />
            ))}
            {draft && (
              <div className="absolute pointer-events-none border-2 border-[#2563eb] bg-[#2563eb22]"
                   style={{ left: Math.min(draft[0][0], draft[1][0]), top: Math.min(draft[0][1], draft[1][1]),
                            width: Math.abs(draft[1][0] - draft[0][0]), height: Math.abs(draft[1][1] - draft[0][1]) }} />
            )}
          </>
        )}
      </PageCanvas>
      {pageBoxes.length > 0 && (
        <div className="space-y-2" data-testid="rebrand-boxes">
          {pageBoxes.map((b) => (
            <div key={b.id} className="flex flex-wrap items-center gap-2 rounded-lg border border-[var(--color-border)] p-2 text-sm">
              <Eraser size={14} className="text-[#2563eb]" />
              <select className="px-2 py-1 rounded border border-[var(--color-border)] text-sm" value={b.mode}
                      onChange={(e) => {
                        const mode = e.target.value;
                        const made = drawn.current.canvas ? makePatch(drawn.current, b.box, H, mode) : {};
                        setBoxes((list) => list.map((x) => (x.id === b.id ? { ...x, mode, ...made } : x)));
                      }}>
                {PATCH_MODES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
              {b.mode === "fill" && (
                <input type="color" value={b.fill || "#ffffff"} aria-label="Colour"
                       onChange={(e) => setBoxes((list) => list.map((x) => (x.id === b.id ? { ...x, fill: e.target.value, patch: "" } : x)))} />
              )}
              <select className="px-2 py-1 rounded border border-[var(--color-border)] text-sm" value={b.logo} aria-label="Logo"
                      onChange={(e) => setBoxes((list) => list.map((x) => (x.id === b.id ? { ...x, logo: e.target.value } : x)))}>
                <option value="">No logo</option>
                <option value="dark">Our logo (dark)</option>
                <option value="light">Our logo (white)</option>
              </select>
              {b.logo && (
                <>
                  <label className="inline-flex items-center gap-1 text-xs">Turn
                    <input type="number" min={-90} max={90} step={1} value={b.angle || 0} aria-label="Turn the logo (degrees)"
                           className="w-14 px-1 py-0.5 rounded border border-[var(--color-border)]"
                           onChange={(e) => setBoxes((list) => list.map((x) => (x.id === b.id ? { ...x, angle: Number(e.target.value) || 0 } : x)))} />°</label>
                  <label className="inline-flex items-center gap-1 text-xs">Strength
                    <input type="range" min={20} max={100} step={5} value={Math.round((b.opacity ?? 1) * 100)} aria-label="How strong the logo prints"
                           onChange={(e) => setBoxes((list) => list.map((x) => (x.id === b.id ? { ...x, opacity: Number(e.target.value) / 100 } : x)))} /></label>
                </>
              )}
              {b.remembered && <span className="text-[10px] uppercase tracking-wide text-[var(--color-text-muted)]">Seen before</span>}
              {b.found && <span className="text-[10px] uppercase tracking-wide text-[var(--color-text-muted)]" title={b.text || ""}>Found in the photo</span>}
              <button type="button" className="ml-auto text-[var(--color-danger)]" aria-label="Remove cover"
                      onClick={() => setBoxes((list) => list.filter((x) => x.id !== b.id))}><Trash2 size={14} /></button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** A cover's look from the rendered page: healed from its edges, blurred, or one flat colour (a bucket made black is
 * cut out and repainted on the server). */
function makePatch({ canvas, px }, box, H, mode) {
  if (!canvas) return { patch: "", fill: "#ffffff" };
  const sx = Math.max(0, Math.floor(box[0] * px));
  const sy = Math.max(0, Math.floor((H - box[3]) * px));
  const w = Math.max(2, Math.min(canvas.width - sx, Math.ceil((box[2] - box[0]) * px)));
  const h = Math.max(2, Math.min(canvas.height - sy, Math.ceil((box[3] - box[1]) * px)));
  if (mode === "black") return { patch: "", fill: "" };     // made on the server, from the photo itself
  const fill = edgeColour(canvas, sx, sy, w, h);
  if (mode === "fill") return { patch: "", fill };
  const patch = mode === "blur" ? blurPatch(canvas, sx, sy, w, h) : healPatch(canvas, sx, sy, w, h);
  return { patch, fill };
}

function PagePanel({ page, runs, setRuns, images, setImages, blocks, setBlocks, boxes, setBoxes, drop, setDrop, showAll, setShowAll }) {
  const changedRuns = page.runs.filter((r) => (runs[r.id]?.action || "keep") !== "keep" || (showAll && r.text.trim()));
  const pics = page.images.filter((im) => im.thumb || images[im.id]);
  const pageBlocks = blocks.filter((b) => b.page === page.n);
  const setBlock = (id, patch) => setBlocks((list) => list.map((b) => (b.id === id ? { ...b, ...patch } : b)));
  return (
    <div className="space-y-3">
      <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 space-y-2">
        <div className="flex items-center gap-2">
          <span className="font-semibold">Page {page.n + 1}</span>
          <label className="ml-auto inline-flex items-center gap-1 text-xs">
            <input type="checkbox" checked={drop.includes(page.n)}
                   onChange={(e) => setDrop((d) => (e.target.checked ? [...d, page.n] : d.filter((x) => x !== page.n)))} /> Leave this page out</label>
        </div>
        <label className="inline-flex items-center gap-1 text-xs text-[var(--color-text-muted)]">
          <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> Show all text (to take out or reword anything else)</label>
        {changedRuns.length === 0 && <p className="text-xs text-[var(--color-text-muted)]">Nothing to change in this page's text.</p>}
        <div className="space-y-2 max-h-[22rem] overflow-y-auto pr-1">
          {changedRuns.map((r) => {
            const want = runs[r.id] || { action: "keep", text: r.text };
            const orig = page.runs.find((x) => x.id === r.id);
            return (
              <div key={r.id} className="rounded-lg border border-[var(--color-border)] p-2 space-y-1" data-testid="rebrand-run">
                <div className="flex items-center gap-2">
                  <span className="text-xs text-[var(--color-text-muted)] truncate flex-1" title={r.text}>{r.text}</span>
                  {orig?.why && <span className="text-[10px] uppercase tracking-wide text-[var(--color-text-muted)]">{WHY[orig.why] || orig.why}</span>}
                </div>
                <div className="flex gap-1">
                  <select className="px-2 py-1 rounded border border-[var(--color-border)] text-xs" value={want.action}
                          onChange={(e) => setRuns((m) => ({ ...m, [r.id]: { action: e.target.value, text: e.target.value === "replace" ? (want.text || r.text) : want.text } }))}>
                    <option value="keep">Keep</option>
                    <option value="replace">Reword</option>
                    <option value="remove">Take out</option>
                  </select>
                  {want.action === "replace" && (
                    <input className="flex-1 min-w-0 px-2 py-1 rounded border border-[var(--color-border)] text-xs" value={want.text}
                           onChange={(e) => setRuns((m) => ({ ...m, [r.id]: { action: "replace", text: e.target.value } }))} />
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>
      {(pics.length > 0) && (
        <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 space-y-2">
          <div className="font-semibold">Small pictures</div>
          <div className="grid grid-cols-3 gap-2">
            {pics.map((im) => (
              <label key={im.id} className={`rounded-lg border p-1 text-[11px] cursor-pointer ${images[im.id] ? "border-[#dc2626] bg-[#fee2e2]" : "border-[var(--color-border)]"}`}>
                <div className="h-14 flex items-center justify-center bg-[repeating-conic-gradient(#eee_0%_25%,#fff_0%_50%)] bg-[length:10px_10px] rounded">
                  {im.thumb ? <img src={im.thumb} alt="" className="max-h-14 max-w-full object-contain" /> : <FileText size={16} />}
                </div>
                <span className="flex items-center gap-1 mt-1">
                  <input type="checkbox" checked={!!images[im.id]} onChange={(e) => setImages((m) => ({ ...m, [im.id]: e.target.checked }))} />
                  {images[im.id] ? "Take out" : "Keep"}
                </span>
              </label>
            ))}
          </div>
        </div>
      )}
      {pageBlocks.map((b) => (
        <div key={b.id} className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 space-y-2">
          <label className="flex items-center gap-2 font-semibold">
            <input type="checkbox" checked={!!b.on} onChange={(e) => setBlock(b.id, { on: e.target.checked })} />
            {b.kind === "logo" ? "Our logo where theirs was" : "Our contact details where theirs were"}
          </label>
          {b.kind === "logo" ? (
            <select className={field} value={b.tone} onChange={(e) => setBlock(b.id, { tone: e.target.value })} aria-label="Logo colour">
              <option value="dark">Dark logo (light background)</option>
              <option value="light">White logo (dark background)</option>
            </select>
          ) : (
            <textarea className={field} rows={5} value={(b.lines || []).join("\n")} aria-label="Contact lines"
                      onChange={(e) => setBlock(b.id, { lines: e.target.value.split("\n") })} />
          )}
        </div>
      ))}
      {boxes.length > 0 && <p className="text-xs text-[var(--color-text-muted)]">{boxes.length} cover{boxes.length > 1 ? "s" : ""} drawn in all.</p>}
    </div>
  );
}

function ResultView({ jobId, page, order }) {
  const { doc, error } = usePdf(`/catalogues/rebrand/${jobId}/file?which=result`);
  const kept = order.indexOf(page);
  if (error) return <p className="text-sm text-[var(--color-danger)]">{error}</p>;
  if (!doc) return <div className="py-16 text-center text-[var(--color-text-muted)]"><Loader2 className="animate-spin inline" size={18} /> Opening the rebranded PDF…</div>;
  if (kept < 0) return <p className="py-16 text-center text-sm text-[var(--color-text-muted)]">This page is left out.</p>;
  return <PageCanvas doc={doc} n={kept} />;
}

function Report({ built, order, setPage, jobId }) {
  const r = built.report || {};
  const left = r.remaining || [];
  const pr = r.print;
  const [busy, setBusy] = useState(false);
  // The press copy: 3 mm bleed and crop marks, made on the server from this rebranded PDF.
  const printCopy = async () => {
    setBusy(true);
    try {
      const { data } = await api.get(`/catalogues/rebrand/${jobId}/file?which=print`, { responseType: "blob", skipCache: true, timeout: 180000 });
      const url = URL.createObjectURL(new Blob([data], { type: "application/pdf" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `${(built.file_name || "brochure.pdf").replace(/\.pdf$/i, "")}-print.pdf`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (e) {
      toast.error(rebrandError(e, "Couldn't make the print copy"));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 space-y-2" data-testid="rebrand-report">
      <div className="font-semibold inline-flex items-center gap-1"><Eye size={14} /> What changed</div>
      <ul className="text-xs space-y-0.5 text-[var(--color-text-muted)]">
        <li>{r.replaced || 0} reworded in the brochure's own font{r.redrawn ? `, ${r.redrawn} redrawn in a plain font` : ""}</li>
        <li>{r.removed || 0} lines taken out · {r.pictures_out || 0} pictures taken out</li>
        <li>{r.boxes || 0} covers{r.buckets ? ` · ${r.buckets} bucket${r.buckets > 1 ? "s" : ""} made black` : ""} · {r.links_out || 0} links taken out · {(built.size_bytes / 1048576).toFixed(1)} MB</li>
        {(r.look?.cover || r.look?.back || r.page_marks) ? (
          <li>Our look: {[r.look?.cover && "cover", r.look?.back && "back cover", r.page_marks && `logo on ${r.page_marks} pages`].filter(Boolean).join(" · ")}</li>
        ) : null}
      </ul>
      {left.length > 0 ? (
        <div className="text-xs">
          <div className="font-medium text-[var(--color-warning,#b45309)]">Still look like the partner's:</div>
          <ul className="space-y-0.5">
            {left.map((x, i) => {
              const orig = typeof order[x.page] === "number" ? order[x.page] : x.page;
              return <li key={i}><button type="button" className="underline" onClick={() => setPage(orig)}>Page {orig + 1}</button>: {x.text}</li>;
            })}
          </ul>
        </div>
      ) : <p className="text-xs text-[var(--color-success)]">No partner names, e-mails or websites left in the text.</p>}
      <p className="text-xs text-[var(--color-text-muted)]">Text inside photos can't be read: look through every page for a logo on a product or tool, and cover it in Review.</p>
      <div className="border-t border-[var(--color-border)] pt-2 space-y-1 text-xs" data-testid="rebrand-print">
        <div className="font-semibold">For printing</div>
        {pr && (
          <ul className="space-y-0.5 text-[var(--color-text-muted)]">
            <li>{pr.pages} pages{pr.booklet ? " · right for a stapled booklet" : " · a stapled booklet needs a multiple of 4: add or leave out pages"}</li>
            {(pr.soft || []).length > 0 ? (
              <li className="text-[var(--color-warning,#b45309)]">May print soft (below 150 dpi):{" "}
                {pr.soft.map((x, i) => (
                  <span key={x.page}>{i ? ", " : ""}<button type="button" className="underline" onClick={() => setPage(x.page)}>page {x.page + 1}</button> ({x.dpi} dpi)</span>
                ))}. Ask the partner for the full-size photo.</li>
            ) : <li>Every photo is sharp enough for print.</li>}
          </ul>
        )}
        <button type="button" onClick={printCopy} disabled={busy} data-testid="rebrand-print-copy"
                className="inline-flex items-center gap-1 px-2 py-1 rounded border border-[var(--color-border)] hover:bg-[var(--color-surface-2,#f4f4f5)]">
          {busy ? <Loader2 size={12} className="animate-spin" /> : <FileText size={12} />} Download print copy (bleed + crop marks)</button>
      </div>
    </div>
  );
}

const PICK = "rounded-md border-2 overflow-hidden aspect-[3/4] bg-[var(--color-surface-2,#f4f4f5)]";

/** Our cover, back cover and the small logo on the pages in between, in the style of the division's own
 * catalogues (docs/BROCHURE_REBRAND.md "Our look"). */
function LookPanel({ look, setLook, pictures, palette, page, last }) {
  const set = (part, patch) => setLook((l) => ({ ...l, [part]: { ...l[part], ...patch } }));
  const marks = look.marks || { on: false, pages: [] };
  const mark = (marks.pages || []).find((m) => m.page === page);
  const Pictures = ({ part }) => (
    <div className="grid grid-cols-4 gap-1">
      {pictures.map((pic) => (
        <button key={pic.id} type="button" onClick={() => set(part, { picture: pic.id })} title={`Photo on page ${pic.page + 1}`}
                className={`${PICK} ${look[part]?.picture === pic.id ? "border-[var(--color-primary)]" : "border-transparent"}`}>
          <img src={pic.thumb} alt={`Page ${pic.page + 1}`} className="w-full h-full object-cover" />
        </button>
      ))}
    </div>
  );
  return (
    <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 space-y-3" data-testid="rebrand-look">
      <div className="font-semibold inline-flex items-center gap-1"><Palette size={14} /> Our look</div>
      <p className="text-xs text-[var(--color-text-muted)]">As our own catalogues: our cover and back cover in place of theirs, and our small logo on the pages between.</p>
      <div className="space-y-2">
        <label className="flex items-center gap-2 font-medium">
          <input type="checkbox" checked={!!look.cover?.on} onChange={(e) => set("cover", { on: e.target.checked })} data-testid="rebrand-look-cover" />
          Our cover (in place of theirs)</label>
        {look.cover?.on && (
          <>
            <Pictures part="cover" />
            <input className={field} value={look.cover.title || ""} maxLength={40} placeholder="Product name" aria-label="Product name on the cover"
                   onChange={(e) => set("cover", { title: e.target.value })} />
            <input className={field} value={look.cover.subtitle || ""} maxLength={70} placeholder="Line under it" aria-label="Line under the name"
                   onChange={(e) => set("cover", { subtitle: e.target.value })} />
          </>
        )}
      </div>
      <div className="space-y-2">
        <label className="flex items-center gap-2 font-medium">
          <input type="checkbox" checked={!!look.back?.on} onChange={(e) => set("back", { on: e.target.checked })} data-testid="rebrand-look-back" />
          Our back cover (in place of their last page)</label>
        {look.back?.on && (
          <>
            <Pictures part="back" />
            <div className="flex flex-wrap gap-1" role="radiogroup" aria-label="Back cover colour">
              {Object.entries(palette).map(([name, hex]) => (
                <button key={name} type="button" role="radio" aria-checked={look.back.color === name} title={name}
                        onClick={() => set("back", { color: name })}
                        className={`w-7 h-7 rounded-full border-2 ${look.back.color === name ? "border-[var(--color-primary)]" : "border-white"}`}
                        style={{ background: hex }} />
              ))}
            </div>
            <textarea className={field} rows={3} value={(look.back.lines || []).join("\n")} aria-label="Contact lines on the back cover"
                      onChange={(e) => set("back", { lines: e.target.value.split("\n") })} placeholder="Phone&#10;Address&#10;Website" />
            <input className={field} value={look.back.link || ""} placeholder="Website for the QR code" aria-label="Website for the QR code"
                   onChange={(e) => set("back", { link: e.target.value })} />
          </>
        )}
      </div>
      <div className="space-y-1">
        <label className="flex items-center gap-2 font-medium">
          <input type="checkbox" checked={!!marks.on} onChange={(e) => set("marks", { on: e.target.checked })} />
          Our logo at the top of the pages</label>
        {marks.on && (
          <label className="flex items-center gap-2 text-xs">
            <input type="checkbox" checked={marks.tab !== false} onChange={(e) => set("marks", { tab: e.target.checked })}
                   data-testid="rebrand-look-tab" />
            Gold page tab at the bottom (as our catalogues)</label>
        )}
        {marks.on && mark && page !== 0 && page !== last && (
          <label className="flex items-center gap-2 text-xs">
            <input type="checkbox" checked={!!mark.on}
                   onChange={(e) => set("marks", { pages: marks.pages.map((m) => (m.page === page ? { ...m, on: e.target.checked } : m)) })} />
            On page {page + 1}
            <select className="ml-auto px-1 py-0.5 rounded border border-[var(--color-border)]" value={mark.tone} aria-label="Logo colour on this page"
                    onChange={(e) => set("marks", { pages: marks.pages.map((m) => (m.page === page ? { ...m, tone: e.target.value } : m)) })}>
              <option value="grey">Grey</option>
              <option value="light">White</option>
            </select>
          </label>
        )}
      </div>
      {(look.codes?.pairs || []).length > 0 && (
        <div className="space-y-1" data-testid="rebrand-look-codes">
          <label className="flex items-center gap-2 font-medium">
            <input type="checkbox" checked={!!look.codes.on} onChange={(e) => set("codes", { on: e.target.checked })} />
            Their codes become ours</label>
          <p className="text-xs text-[var(--color-text-muted)]">Shade and product codes built on their initials.</p>
          {look.codes.on && look.codes.pairs.map((c, i) => (
            <div key={c.from} className="flex items-center gap-2 text-xs">
              <input type="checkbox" checked={c.on !== false} aria-label={`Change ${c.from}`}
                     onChange={(e) => set("codes", { pairs: look.codes.pairs.map((x, k) => (k === i ? { ...x, on: e.target.checked } : x)) })} />
              <span className="w-12 font-mono">{c.from}</span>→
              <input className="w-20 px-1 py-0.5 rounded border border-[var(--color-border)] font-mono" value={c.to} maxLength={12}
                     aria-label={`Our code for ${c.from}`}
                     onChange={(e) => set("codes", { pairs: look.codes.pairs.map((x, k) => (k === i ? { ...x, to: e.target.value.replace(/[^A-Za-z0-9-]/g, "") } : x)) })} />
              <span className="text-[var(--color-text-muted)]">{c.count}×</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
