import { Suspense, useEffect } from "react";
import { useLocation } from "react-router-dom";
import Header from "@/components/Header";
import ErrorBoundary from "@/components/ErrorBoundary";
import ListCapBanner from "@/components/ListCapBanner";
import LightAppShell from "@/components/light/LightAppShell";
import LightningShell from "@/components/lightning/LightningShell";
import ModernShell from "@/components/modern/ModernShell";
import { IS_LIGHT_THEME } from "@/lib/featureFlags";
import { useShell } from "@/lib/menuLayout";
import { watchTables } from "@/lib/responsiveTables";

const IS_STAGING = process.env.REACT_APP_ENV === "staging";

function PageAreaLoader() {
  return (
    <div className="flex items-center justify-center py-24" role="status" aria-live="polite" data-testid="page-area-loader">
      <span className="h-8 w-8 rounded-full border-4 border-[var(--line,#d8dde6)] border-t-[#0176d3] animate-spin" aria-hidden="true" />
      <span className="sr-only">Loading…</span>
    </div>
  );
}

export default function Layout({ children }) {
  // Every authenticated route renders through here, so one boundary around
  // the page slot covers all of them. Keyed on pathname so navigating to a
  // different screen clears a caught error instead of stranding the user on
  // the fallback panel.
  const { pathname } = useLocation();
  const shell = useShell();
  // Phone list views as cards (lib/responsiveTables.js, docs/UI_BASELINE.md); follows the shell's own <main>.
  useEffect(() => watchTables(document.getElementById("main-content")), [shell]);
  // The page's own code downloads the first time it is opened. Waiting for it inside the page area keeps the menu,
  // tabs and header on screen (the app-wide loader in App.js blanked the whole window on every first visit).
  const page = (
    <ErrorBoundary key={pathname}>
      {/* A list on this screen that stopped at the server's limit says so here (lib/listCap.js). */}
      <ListCapBanner />
      <Suspense fallback={<PageAreaLoader />}>{children}</Suspense>
    </ErrorBoundary>
  );
  const stagingBanner = IS_STAGING && (
    <div className="bg-amber-500 text-white text-center text-xs font-bold py-1 tracking-wider" data-testid="staging-banner">
      STAGING / TEST — not production data
    </div>
  );

  if (shell === "modern") {
    return (
      <>
        {stagingBanner}
        <ModernShell>{page}</ModernShell>
      </>
    );
  }

  if (shell === "lightning") {
    return (
      <>
        {stagingBanner}
        <LightningShell>{page}</LightningShell>
      </>
    );
  }

  if (IS_LIGHT_THEME) {
    return (
      <>
        {stagingBanner}
        <LightAppShell>{page}</LightAppShell>
      </>
    );
  }

  return (
    <div className="min-h-screen bg-[var(--bg)]">
      {stagingBanner}
      <Header />
      <main id="main-content" tabIndex={-1} className="outline-none">
        {page}
      </main>
    </div>
  );
}
