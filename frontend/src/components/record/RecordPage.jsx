import { Children, useRef } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ChevronRight } from "lucide-react";
import { ObjectTile } from "@/components/lightning/LightningShell";
import { HelpButton } from "@/components/guide/GuideProvider";
import ErrorState from "@/components/ErrorState";
import { Skeleton } from "@/components/ui/skeleton";
import { RecordList, GROUPS } from "@/components/ContextRecords";

/**
 * A Salesforce Lightning-style record page, shared by every object that has one:
 *
 *   ┌ highlights panel: object tile, object name, record title, actions, key fields ┐
 *   ├ path (the record's stage) and any banners under it                            ┤
 *   ├ main column: tabs (Activity / Details / Related …)  │ side column: related lists ┤
 *
 * Everything inside is passed in, so a page decides its own fields and lists:
 *   objectId     nav id for the tile colour and icon (lib/apps.js), e.g. "leads"
 *   objectLabel  "Lead"; breadcrumb {label, to} back to the list
 *   title / subtitle, highlights [{label, value, testid?}], actions (buttons)
 *   path         the StagePath (and banners) shown under the header
 *   tabs         [{id, label, count?, content}]; the open tab is kept in ?tab= so a refresh or Back keeps it
 *   side         related-list cards (RelatedCard / RelatedRecords) for the right-hand column
 *   loading / error (+ onRetry): the page shows a skeleton or an error with a way back to the list
 */
export default function RecordPage({
  objectId, objectLabel, breadcrumb, title, subtitle, highlights = [], actions, path, tabs = [], side,
  loading = false, error = null, onRetry, testid = "record-page",
}) {
  const [params, setParams] = useSearchParams();
  const shown = tabs.filter(Boolean);
  const wanted = params.get("tab");
  const active = shown.find((t) => t.id === wanted) || shown[0];
  const tabRefs = useRef({});

  const pick = (id) => {
    const next = new URLSearchParams(params);
    if (id === shown[0]?.id) next.delete("tab"); else next.set("tab", id);
    setParams(next, { replace: true });
  };
  // Arrow keys move between tabs, as in any tab strip.
  const onTabKey = (e, i) => {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const t = shown[(i + step + shown.length) % shown.length];
    pick(t.id);
    tabRefs.current[t.id]?.focus();
  };

  const crumbs = breadcrumb && (
    <nav className="text-xs text-[var(--color-text-muted)] flex items-center gap-1 px-3 sm:px-6 pt-3" aria-label="Breadcrumb">
      <Link to={breadcrumb.to} className="hover:underline hover:text-[var(--color-primary)]">{breadcrumb.label}</Link>
      <ChevronRight size={12} aria-hidden="true" />
      <span className="text-[var(--color-text)] truncate">{title || "…"}</span>
    </nav>
  );

  if (error) {
    return (
      <div data-testid={`${testid}-error`}>
        {crumbs}
        <div className="p-4 sm:p-6 space-y-3">
          <ErrorState title={error} onRetry={onRetry} />
          {breadcrumb && <Link to={breadcrumb.to} className="text-sm text-[var(--color-primary)]">← {breadcrumb.label}</Link>}
        </div>
      </div>
    );
  }

  return (
    <div className="pb-8" data-testid={testid}>
      {crumbs}
      {/* Highlights panel */}
      <header className="rec-highlights" data-testid={`${testid}-highlights`}>
        <div className="flex flex-wrap items-start gap-3">
          <ObjectTile id={objectId} size={40} />
          <div className="flex-1 min-w-[12rem]">
            <div className="text-xs text-[var(--color-text-muted)] leading-tight">{objectLabel}</div>
            {loading ? <Skeleton className="h-6 w-48 mt-1" /> : (
              <h1 className="font-heading text-[18px] sm:text-[20px] font-bold text-[var(--color-text)] leading-tight break-words"
                  data-testid={`${testid}-title`}>{title}</h1>
            )}
            {subtitle && !loading && <div className="text-xs text-[var(--color-text-muted)] mt-0.5">{subtitle}</div>}
          </div>
          <div className="rec-actions flex items-center gap-2 flex-wrap justify-end" data-testid={`${testid}-actions`}>
            {!loading && actions}
            <HelpButton />
          </div>
        </div>
        {(loading || highlights.length > 0) && (
          <dl className="rec-highlight-fields">
            {loading ? Array.from({ length: 5 }).map((_, i) => (
              <div key={i}><Skeleton className="h-3 w-16 mb-1" /><Skeleton className="h-4 w-24" /></div>
            )) : highlights.filter(Boolean).map((h) => (
              <div key={h.label} data-testid={h.testid}>
                <dt>{h.label}</dt>
                <dd>{h.value === undefined || h.value === null || h.value === "" ? "—" : h.value}</dd>
              </div>
            ))}
          </dl>
        )}
      </header>

      {!loading && path && <div className="rec-section space-y-3">{path}</div>}

      <div className="rec-columns">
        <section className="rec-card min-w-0" aria-label={`${objectLabel} details`}>
          {loading ? <div className="p-4 space-y-3"><Skeleton className="h-8 w-full" /><Skeleton className="h-40 w-full" /></div> : (
            <>
              <div className="rec-tabs" role="tablist" aria-label={`${objectLabel} sections`}>
                {shown.map((t, i) => (
                  <button key={t.id} ref={(el) => { tabRefs.current[t.id] = el; }} type="button" role="tab"
                          id={`${testid}-tab-${t.id}`} aria-controls={`${testid}-panel-${t.id}`}
                          aria-selected={active?.id === t.id} tabIndex={active?.id === t.id ? 0 : -1}
                          onClick={() => pick(t.id)} onKeyDown={(e) => onTabKey(e, i)}
                          className={`rec-tab ${active?.id === t.id ? "is-active" : ""}`} data-testid={`${testid}-tab-${t.id}`}>
                    {t.label}{t.count ? <span className="rec-count">{t.count}</span> : null}
                  </button>
                ))}
              </div>
              {active && (
                <div role="tabpanel" id={`${testid}-panel-${active.id}`} aria-labelledby={`${testid}-tab-${active.id}`}
                     className="p-3 sm:p-4" data-testid={`${testid}-panel-${active.id}`}>
                  {active.content}
                </div>
              )}
            </>
          )}
        </section>
        {side && (
          <aside className="space-y-3 min-w-0" aria-label="Related" data-testid={`${testid}-side`}>
            {loading ? <Skeleton className="h-40 w-full" /> : side}
          </aside>
        )}
      </div>
    </div>
  );
}

/** One related-list card for the side column (or the Related tab): a header with
 * an icon, the title and count, an optional action ("New"), and its body. */
export function RelatedCard({ title, count, icon: Icon, action, viewAll, children, testid }) {
  return (
    <section className="rec-card" data-testid={testid}>
      <div className="rec-card-head">
        <h2 className="text-sm font-semibold inline-flex items-center gap-2 min-w-0">
          {Icon && <span className="rec-card-icon"><Icon size={14} aria-hidden="true" /></span>}
          <span className="truncate">{title}</span>
          {count !== undefined && <span className="text-[var(--color-text-muted)] font-normal">({count})</span>}
        </h2>
        {action}
      </div>
      <div className="px-3 pb-3">{children}</div>
      {viewAll && <div className="rec-card-foot">{viewAll}</div>}
    </section>
  );
}

/** A related list of linked records (quotations, projects, tasks …) drawn the way the
 * customer and project pages draw them (ContextRecords GROUPS); the first `limit`
 * rows, then "View all" opens the Related tab. */
export function RelatedRecords({ kind, rows = [], icon, action, limit = 4, onViewAll, testid, title }) {
  const g = GROUPS[kind];
  const more = rows.length > limit;
  return (
    <RelatedCard title={title || g.label} count={rows.length} icon={icon} action={action} testid={testid}
                 viewAll={more && onViewAll ? <button type="button" className="text-xs text-[var(--color-primary)] hover:underline" onClick={onViewAll}>View all</button> : null}>
      <RecordList kind={kind} rows={rows.slice(0, limit)} testid={`${testid}-list`} />
    </RelatedCard>
  );
}

/** A Details section: a heading and a two-column grid of label / value pairs.
 * A field with `wide` spans both columns (addresses, long notes). */
export function DetailSection({ title, fields = [], children, testid }) {
  const shown = fields.filter(Boolean);
  const empty = !shown.length && !Children.count(children);
  if (empty) return null;
  return (
    <section className="mb-5 last:mb-0" data-testid={testid}>
      <h3 className="rec-section-title">{title}</h3>
      {shown.length > 0 && (
        <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-6">
          {shown.map((f) => (
            <div key={f.label} className={`rec-field ${f.wide ? "sm:col-span-2" : ""}`}>
              <dt>{f.label}</dt>
              <dd className="whitespace-pre-wrap break-words">{f.value === undefined || f.value === null || f.value === "" ? "—" : f.value}</dd>
            </div>
          ))}
        </dl>
      )}
      {children}
    </section>
  );
}
