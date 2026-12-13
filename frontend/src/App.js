import "@/App.css";
import { Suspense, lazy, useEffect } from "react";
import { BrowserRouter, Routes, Route, Navigate, useLocation, useParams } from "react-router-dom";
import { Toaster } from "sonner";

import { AuthProvider, useAuth } from "@/context/AuthContext";
import { PrivacyModeProvider } from "@/context/PrivacyModeContext";
import { TenantConfigProvider } from "@/context/TenantConfigContext";
import PrivacyPinModal from "@/components/PrivacyPinModal";
import ProtectedRoute from "@/components/ProtectedRoute";
import IdleSignOut from "@/components/auth/IdleSignOut";
import RouteTracker from "@/components/attendance/RouteTracker";
import Layout from "@/components/Layout";
import GlobalLoader from "@/components/GlobalLoader";
import { GuideProvider, isSalesPerson, useGuide } from "@/components/guide/GuideProvider";
import { LostReasonProvider } from "@/components/LostReasonDialog";
import { UI_THEME, UI_SHELL } from "@/lib/featureFlags";
import { MenuLayoutSync } from "@/components/MenuLayoutSwitch";
import { useShell } from "@/lib/menuLayout";

// Login is the only screen every visitor needs before auth, so it stays in
// the main bundle. Everything past it loads on demand — the app was
// shipping all ~27 pages in one bundle regardless of which one you landed
// on, which is most of what made the very first load feel slow.
import Login from "@/pages/Login";
const CommandCentre = lazy(() => import("@/pages/CommandCentre"));
const SalesDashboard = lazy(() => import("@/pages/SalesDashboard"));
const HomeDashboards = lazy(() => import("@/pages/HomeDashboards"));
const SalesDashboards = lazy(() => import("@/pages/SalesDashboards"));
const AccountsHome = lazy(() => import("@/pages/AccountsHome"));
const Pipeline = lazy(() => import("@/pages/Pipeline"));
const Quotes = lazy(() => import("@/pages/Quotes"));
const Sales = lazy(() => import("@/pages/Sales"));
const DeliveryChallans = lazy(() => import("@/pages/DeliveryChallans"));
const Visitors = lazy(() => import("@/pages/Visitors"));
const Calls = lazy(() => import("@/pages/Calls"));
const WhatsAppInbox = lazy(() => import("@/pages/WhatsAppInbox"));
const WhatsAppCampaigns = lazy(() => import("@/pages/WhatsAppCampaigns"));
const Analytics = lazy(() => import("@/pages/Analytics"));
const SalesTracker = lazy(() => import("@/pages/SalesTracker"));
const Leads = lazy(() => import("@/pages/Leads"));
const LeadPage = lazy(() => import("@/pages/LeadPage"));
const ArchitectPage = lazy(() => import("@/pages/ArchitectPage"));
const LeadAssistant = lazy(() => import("@/pages/LeadAssistant"));
const Architects = lazy(() => import("@/pages/Architects"));
const Inventory = lazy(() => import("@/pages/Inventory"));
const InventoryAnalytics = lazy(() => import("@/pages/InventoryAnalytics"));
const InventoryItemPage = lazy(() => import("@/pages/InventoryItemPage"));
const PurchaseOrders = lazy(() => import("@/pages/PurchaseOrders"));
const OrderSheets = lazy(() => import("@/pages/OrderSheets"));
const ManufacturerOrders = lazy(() => import("@/pages/ManufacturerOrders"));
const VendorOrderPage = lazy(() => import("@/pages/VendorOrderPage"));
const SalesOrderPage = lazy(() => import("@/pages/SalesOrderPage"));
const Procurement = lazy(() => import("@/pages/Procurement"));
const ProcurementRequestPage = lazy(() => import("@/pages/ProcurementRequestPage"));
const DwPriceLists = lazy(() => import("@/pages/DwPriceLists"));
const Tasks = lazy(() => import("@/pages/Tasks"));
const DailyPlanner = lazy(() => import("@/pages/DailyPlanner"));
const WorkScheduler = lazy(() => import("@/pages/WorkScheduler"));
const GoodsReceipts = lazy(() => import("@/pages/GoodsReceipts"));
const StockCounts = lazy(() => import("@/pages/StockCounts"));
const ProductSets = lazy(() => import("@/pages/ProductSets"));
const ProductSetPage = lazy(() => import("@/pages/ProductSetPage"));
const Samples = lazy(() => import("@/pages/Samples"));
const SamplePage = lazy(() => import("@/pages/SamplePage"));
const MapMaterials = lazy(() => import("@/pages/MapMaterials"));
const Projects = lazy(() => import("@/pages/Projects"));
const Attendance = lazy(() => import("@/pages/Attendance"));
const PayrollPage = lazy(() => import("@/pages/PayrollPage"));
const RoleManager = lazy(() => import("@/pages/RoleManager"));

// Previously orphaned — the sidebar linked to these but no route existed
const Outstanding = lazy(() => import("@/pages/Outstanding"));
const Invoices = lazy(() => import("@/pages/Invoices"));
const PettyCash = lazy(() => import("@/pages/PettyCash"));
const MoneyRequests = lazy(() => import("@/pages/MoneyRequests"));
const ProfitLoss = lazy(() => import("@/pages/ProfitLoss"));
const Cashbook = lazy(() => import("@/pages/Cashbook"));
const TallyLedger = lazy(() => import("@/pages/TallyLedger"));
const Meets = lazy(() => import("@/pages/Meets"));

// Recovered parity modules
const Reports = lazy(() => import("@/pages/Reports"));
const ExecutiveDashboard = lazy(() => import("@/pages/ExecutiveDashboard"));
const Alerts = lazy(() => import("@/pages/Alerts"));
const Discussions = lazy(() => import("@/pages/Discussions"));
const DWSurvey = lazy(() => import("@/pages/DWSurvey"));
const QuoteWorkspace = lazy(() => import("@/pages/QuoteWorkspace"));
const QuoteBuilder = lazy(() => import("@/pages/QuoteBuilder"));
const QuotePage = lazy(() => import("@/pages/QuotePage"));
const StoreWalk = lazy(() => import("@/pages/StoreWalk"));
// A price tag's QR code (…/scan/<code>), opened with the phone's own camera: Store Walk with that product added.
function ScanTag() {
  const { code } = useParams();
  return <Navigate to={`/quotes/walk?add=${encodeURIComponent(code || "")}`} replace />;
}
const StockLedger = lazy(() => import("@/pages/StockLedger"));
const DataCentre = lazy(() => import("@/pages/DataCentre"));
const DataHealth = lazy(() => import("@/pages/DataHealth"));
const StaffNamesCleanup = lazy(() => import("@/pages/StaffNamesCleanup"));
const FinancialYear = lazy(() => import("@/pages/FinancialYear"));
const Workflows = lazy(() => import("@/pages/Workflows"));
const FormBuilder = lazy(() => import("@/pages/FormBuilder"));
const Flows = lazy(() => import("@/pages/Flows"));
const GoLiveData = lazy(() => import("@/pages/GoLiveData"));
const StaffImport = lazy(() => import("@/pages/StaffImport"));
const Approvals = lazy(() => import("@/pages/Approvals"));
const DataCheck = lazy(() => import("@/pages/DataCheck"));
const RecycleBin = lazy(() => import("@/pages/RecycleBin"));
const Greetings = lazy(() => import("@/pages/Greetings"));
const StartHere = lazy(() => import("@/pages/StartHere"));
const BusinessSettings = lazy(() => import("@/pages/BusinessSettings"));
const MasterData = lazy(() => import("@/pages/MasterData"));
const CustomFields = lazy(() => import("@/pages/CustomFields"));
const Teams = lazy(() => import("@/pages/Teams"));
const RolesPermissions = lazy(() => import("@/pages/RolesPermissions"));

// Operational flow: Customer
const Customers = lazy(() => import("@/pages/Customers"));
const Contacts = lazy(() => import("@/pages/Contacts"));
const ContactPage = lazy(() => import("@/pages/ContactPage"));
const CustomerPage = lazy(() => import("@/pages/CustomerPage"));
const ProjectPage = lazy(() => import("@/pages/ProjectPage"));
const QuoteFollowups = lazy(() => import("@/pages/QuoteFollowups"));
const ProjectPnL = lazy(() => import("@/pages/ProjectPnL"));
const Incentives = lazy(() => import("@/pages/Incentives"));
const Payments = lazy(() => import("@/pages/Payments"));
const AuditTrail = lazy(() => import("@/pages/AuditTrail"));
const RecordChain = lazy(() => import("@/pages/RecordChain"));
const Service = lazy(() => import("@/pages/Service"));
const SiteVisits = lazy(() => import("@/pages/SiteVisits"));
const Catalogues = lazy(() => import("@/pages/Catalogues"));
const StockCatalogue = lazy(() => import("@/pages/StockCatalogue"));
const BrochureRebrand = lazy(() => import("@/pages/BrochureRebrand"));
const VendorBrochures = lazy(() => import("@/pages/VendorBrochures"));
const VirtualCatalogue = lazy(() => import("@/pages/VirtualCatalogue"));
const ArchitectStudio = lazy(() => import("@/pages/ArchitectStudio"));
const Moodboards = lazy(() => import("@/pages/Moodboards"));
const PublicCatalogue = lazy(() => import("@/pages/PublicCatalogue"));
const PublicFeedback = lazy(() => import("@/pages/PublicFeedback"));
const PublicQuote = lazy(() => import("@/pages/PublicQuote"));
const Feedback = lazy(() => import("@/pages/Feedback"));
const FollowUps = lazy(() => import("@/pages/FollowUps"));

// Suspense fallback while a route's lazy chunk downloads — same branded
// mark as GlobalLoader (lib/loadingStore drives that one off API calls;
// this one is a static always-on version for the one moment there's no
// request in flight yet to track, just a chunk loading).
function PageLoader() {
  return (
    <div className="madio-loader-overlay" style={{ position: "fixed" }} role="status" aria-live="polite" aria-label="Loading">
      <div className="madio-loader-panel">
        <div className="madio-loader-badge">
          <svg className="madio-loader-ring" viewBox="0 0 64 64" fill="none" aria-hidden="true">
            <circle className="madio-loader-ring-track" cx="32" cy="32" r="27" strokeWidth="4" />
            <circle className="madio-loader-ring-sweep" cx="32" cy="32" r="27" strokeWidth="4" />
          </svg>
          <span className="madio-loader-mark">M</span>
        </div>
        <span className="madio-loader-text">MADIO</span>
      </div>
      <span className="sr-only">Loading…</span>
    </div>
  );
}

// Home: for everyone who can open leads, walk-ins or quotations, the Dashboards (donut charts) with Sales figures one
// tab away, as Lightning Home opens on a dashboard (docs/SALES_DASHBOARDS.md "Home"). The accounts desk (money grants,
// and no selling or no dashboard) gets the Accounts Desk; anyone else the company dashboard. A launch page picked per
// person in Role Manager (users.landing_page) still wins (ProtectedRoute `landing`).
const SELLING = ["leads", "quotes", "visitors"];
const HOME_PAGES = ["dashboard", "invoice-gen", "cashbook", ...SELLING];
const START_SHOWN = "madio:start-shown";
function Home() {
  const { user, canAccess, rolesReady } = useAuth();
  const guide = useGuide();
  const location = useLocation();
  if (user?.role_id && user.role !== "admin" && !rolesReady) return <PageLoader />;
  // Sales logins open on Start here once per sign-in (docs/GUIDANCE.md); "My dashboard" there comes back here.
  if (isSalesPerson(user, canAccess) && !location.state?.fromStart) {
    if (!guide.ready) return <PageLoader />;
    let shown = true;
    try { shown = sessionStorage.getItem(START_SHOWN) === user.id; } catch { /* storage blocked: don't loop */ }
    if (guide.state.start_on_login && !shown) {
      try { sessionStorage.setItem(START_SHOWN, user.id); } catch { /* ignore */ }
      return <Navigate to="/start" replace />;
    }
  }
  const money = canAccess(["invoice-gen", "cashbook"]);
  const accountsDesk = money && (!canAccess("dashboard") || !canAccess(SELLING));
  if (accountsDesk) return <AccountsHome />;
  // The company view stays at /overview (Company overview on the dashboards' strip).
  return canAccess(SELLING) ? <HomeDashboards /> : <CommandCentre />;
}

function App() {
  // UI_THEME is static per build (a build-time env var), so it is set once — the attribute every CSS rule in
  // index.css's [data-ui-theme="light"] block keys off. The shell follows the person's Top / Left menu choice
  // (lib/menuLayout.js), so data-ui-shell is set again whenever they switch.
  const shell = useShell();
  useEffect(() => { document.documentElement.setAttribute("data-ui-theme", UI_THEME); }, []);
  useEffect(() => { document.documentElement.setAttribute("data-ui-shell", shell === "baseplate" ? UI_SHELL : shell); }, [shell]);

  return (
    <AuthProvider>
      <IdleSignOut />
      <MenuLayoutSync />
      <RouteTracker />
      <TenantConfigProvider>
      <PrivacyModeProvider>
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[200] focus:px-4 focus:py-2 focus:rounded-xl focus:bg-blue-600 focus:text-white focus:outline-none focus:ring-2 focus:ring-white"
      >
        Skip to main content
      </a>
      <Toaster position="top-right" richColors closeButton />
      <GlobalLoader />
      <PrivacyPinModal />
      <LostReasonProvider>
      <BrowserRouter>
        <GuideProvider>
        <Suspense fallback={<PageLoader />}>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/c/:token" element={<PublicCatalogue />} />
          <Route path="/f/:token" element={<PublicFeedback />} />
          <Route path="/q/:token" element={<PublicQuote />} />
          <Route
            path="/"
            element={
              <ProtectedRoute page={HOME_PAGES} landing>
                <Layout><Home /></Layout>
              </ProtectedRoute>
            }
          />
          <Route path="/sales-dashboard" element={<ProtectedRoute page={SELLING}><Layout><SalesDashboard /></Layout></ProtectedRoute>} />
          <Route path="/dashboards" element={<ProtectedRoute page={SELLING}><Layout><SalesDashboards /></Layout></ProtectedRoute>} />
          <Route path="/accounts" element={<ProtectedRoute page={["invoice-gen", "cashbook"]}><Layout><AccountsHome /></Layout></ProtectedRoute>} />
          <Route
            path="/overview"
            element={
              <ProtectedRoute page="dashboard" landing>
                <Layout><CommandCentre /></Layout>
              </ProtectedRoute>
            }
          />
          <Route path="/pipeline" element={<ProtectedRoute page="pipeline"><Layout><Pipeline /></Layout></ProtectedRoute>} />
          <Route path="/quotes" element={<ProtectedRoute page="quotes"><Layout><Quotes /></Layout></ProtectedRoute>} />
          <Route path="/sales" element={<ProtectedRoute page="sales"><Layout><Sales /></Layout></ProtectedRoute>} />
          <Route path="/sales/:id" element={<ProtectedRoute page="sales"><Layout><SalesOrderPage /></Layout></ProtectedRoute>} />
          <Route path="/delivery-challans" element={<ProtectedRoute page="sales"><Layout><DeliveryChallans /></Layout></ProtectedRoute>} />
          <Route path="/visitors" element={<ProtectedRoute page="visitors"><Layout><Visitors /></Layout></ProtectedRoute>} />
          <Route path="/calls" element={<ProtectedRoute page="calls"><Layout><Calls /></Layout></ProtectedRoute>} />
          <Route path="/whatsapp" element={<ProtectedRoute page="whatsapp"><Layout><WhatsAppInbox /></Layout></ProtectedRoute>} />
          <Route path="/whatsapp/campaigns" element={<ProtectedRoute page="whatsapp"><Layout><WhatsAppCampaigns /></Layout></ProtectedRoute>} />
          <Route path="/analytics" element={<ProtectedRoute page="analytics"><Layout><Analytics /></Layout></ProtectedRoute>} />
          <Route path="/sales-tracker" element={<ProtectedRoute page="analytics"><Layout><SalesTracker /></Layout></ProtectedRoute>} />
          <Route path="/leads" element={<ProtectedRoute page="leads"><Layout><Leads /></Layout></ProtectedRoute>} />
          <Route path="/leads/:id" element={<ProtectedRoute page="leads"><Layout><LeadPage /></Layout></ProtectedRoute>} />
          <Route path="/leads/assistant" element={<ProtectedRoute page="leads"><Layout><LeadAssistant /></Layout></ProtectedRoute>} />
          <Route path="/architects" element={<ProtectedRoute page="architects"><Layout><Architects /></Layout></ProtectedRoute>} />
          <Route path="/architects/:id" element={<ProtectedRoute page="architects"><Layout><ArchitectPage /></Layout></ProtectedRoute>} />
          <Route path="/inventory" element={<ProtectedRoute page="inventory"><Layout><Inventory /></Layout></ProtectedRoute>} />
          <Route path="/inventory/analytics" element={<ProtectedRoute page="inv-analytics"><Layout><InventoryAnalytics /></Layout></ProtectedRoute>} />
          <Route path="/inventory/:id" element={<ProtectedRoute page="inventory"><Layout><InventoryItemPage /></Layout></ProtectedRoute>} />
          <Route path="/purchase-orders" element={<ProtectedRoute page="purchase-orders"><Layout><PurchaseOrders /></Layout></ProtectedRoute>} />
          {/* MAP order sheets (docs/ORDER_SHEETS.md): the Excel-style material order; rides the Purchase Orders page. */}
          <Route path="/purchase-orders/sheets" element={<ProtectedRoute page="purchase-orders"><Layout><OrderSheets /></Layout></ProtectedRoute>} />
          <Route path="/purchase-orders/sheets/:id" element={<ProtectedRoute page="purchase-orders"><Layout><OrderSheets /></Layout></ProtectedRoute>} />
          <Route path="/manufacturer-orders" element={<ProtectedRoute page="manufacturer-orders"><Layout><ManufacturerOrders /></Layout></ProtectedRoute>} />
          <Route path="/manufacturer-orders/:id" element={<ProtectedRoute page="manufacturer-orders"><Layout><VendorOrderPage /></Layout></ProtectedRoute>} />
          {/* Procurement: vendor quotation requests (docs/VENDOR_RFQ.md); rides the Vendor Orders grant. */}
          {/* Doors & Windows manufacturer price lists (docs/DW_PRICE_LISTS.md): same grant, landing-price holders. */}
          <Route path="/procurement/price-lists" element={<ProtectedRoute page="manufacturer-orders"><Layout><DwPriceLists /></Layout></ProtectedRoute>} />
          <Route path="/procurement" element={<ProtectedRoute page="manufacturer-orders"><Layout><Procurement /></Layout></ProtectedRoute>} />
          <Route path="/procurement/:id" element={<ProtectedRoute page="manufacturer-orders"><Layout><ProcurementRequestPage /></Layout></ProtectedRoute>} />
          <Route path="/tasks" element={<ProtectedRoute page="tasks"><Layout><Tasks /></Layout></ProtectedRoute>} />
          <Route path="/daily-planner" element={<ProtectedRoute page="daily-planner"><Layout><DailyPlanner /></Layout></ProtectedRoute>} />
          <Route path="/work-schedule" element={<ProtectedRoute page="tasks"><Layout><WorkScheduler /></Layout></ProtectedRoute>} />
          <Route path="/goods-receipts" element={<ProtectedRoute page="inventory"><Layout><GoodsReceipts /></Layout></ProtectedRoute>} />
          <Route path="/stock-counts" element={<ProtectedRoute page="inventory"><Layout><StockCounts /></Layout></ProtectedRoute>} />
          <Route path="/materials" element={<ProtectedRoute page="inventory"><Layout><MapMaterials /></Layout></ProtectedRoute>} />
          {/* Product sets and the Sample Library (docs/PRODUCT_SETS_AND_SAMPLES.md). */}
          <Route path="/product-sets" element={<ProtectedRoute page="inventory"><Layout><ProductSets /></Layout></ProtectedRoute>} />
          <Route path="/product-sets/:id" element={<ProtectedRoute page="inventory"><Layout><ProductSetPage /></Layout></ProtectedRoute>} />
          <Route path="/samples" element={<ProtectedRoute page={["inventory", "quotes"]}><Layout><Samples /></Layout></ProtectedRoute>} />
          <Route path="/samples/:id" element={<ProtectedRoute page={["inventory", "quotes"]}><Layout><SamplePage /></Layout></ProtectedRoute>} />
          <Route path="/projects" element={<ProtectedRoute page="projects"><Layout><Projects /></Layout></ProtectedRoute>} />
          <Route path="/projects/:id" element={<ProtectedRoute page="projects"><Layout><ProjectPage /></Layout></ProtectedRoute>} />
          <Route path="/catalogues" element={<ProtectedRoute page="quotes"><Layout><Catalogues /></Layout></ProtectedRoute>} />
          <Route path="/catalogues/stock" element={<ProtectedRoute page="inventory"><Layout><StockCatalogue /></Layout></ProtectedRoute>} />
          <Route path="/catalogues/rebrand" element={<ProtectedRoute page="quotes"><Layout><BrochureRebrand /></Layout></ProtectedRoute>} />
          <Route path="/architect-studio" element={<ProtectedRoute page={["quotes", "visitors", "leads"]}><Layout><ArchitectStudio /></Layout></ProtectedRoute>} />
          <Route path="/architect-studio/boards" element={<ProtectedRoute page={["quotes", "visitors", "leads"]}><Layout><Moodboards /></Layout></ProtectedRoute>} />
          <Route path="/architect-studio/boards/:id" element={<ProtectedRoute page={["quotes", "visitors", "leads"]}><Layout><Moodboards /></Layout></ProtectedRoute>} />
          <Route path="/virtual-catalogue" element={<ProtectedRoute page={["quotes", "visitors", "leads"]}><Layout><VirtualCatalogue /></Layout></ProtectedRoute>} />
          <Route path="/vendor-brochures" element={<ProtectedRoute page="quotes"><Layout><VendorBrochures /></Layout></ProtectedRoute>} />
          <Route path="/service" element={<ProtectedRoute page="projects"><Layout><Service /></Layout></ProtectedRoute>} />
          <Route path="/service/visits" element={<ProtectedRoute page="projects"><Layout><SiteVisits /></Layout></ProtectedRoute>} />
          <Route path="/follow-ups" element={<ProtectedRoute page="leads"><Layout><FollowUps /></Layout></ProtectedRoute>} />
          <Route path="/attendance" element={<ProtectedRoute page="attendance"><Layout><Attendance /></Layout></ProtectedRoute>} />
          <Route path="/people/payroll" element={<ProtectedRoute page="payroll"><Layout><PayrollPage /></Layout></ProtectedRoute>} />
          <Route path="/admin/roles" element={<ProtectedRoute page="roles"><Layout><RoleManager /></Layout></ProtectedRoute>} />

          {/* Previously orphaned — sidebar linked here but no route existed */}
          <Route path="/outstanding" element={<ProtectedRoute page="outstanding"><Layout><Outstanding /></Layout></ProtectedRoute>} />
          <Route path="/invoices" element={<ProtectedRoute page="invoice-gen"><Layout><Invoices /></Layout></ProtectedRoute>} />
          <Route path="/petty-cash" element={<ProtectedRoute page="petty"><Layout><PettyCash /></Layout></ProtectedRoute>} />
          <Route path="/money-requests" element={<ProtectedRoute page="expenses"><Layout><MoneyRequests /></Layout></ProtectedRoute>} />
          <Route path="/approvals" element={<ProtectedRoute page="expenses"><Layout><MoneyRequests /></Layout></ProtectedRoute>} />
          <Route path="/finance/pnl" element={<ProtectedRoute page="pnl"><Layout><ProfitLoss /></Layout></ProtectedRoute>} />
          <Route path="/cashbook" element={<ProtectedRoute page="cashbook"><Layout><Cashbook /></Layout></ProtectedRoute>} />
          <Route path="/finance/tally" element={<ProtectedRoute page="cashbook"><Layout><TallyLedger /></Layout></ProtectedRoute>} />
          <Route path="/meets" element={<ProtectedRoute page="meetplan"><Layout><Meets /></Layout></ProtectedRoute>} />

          {/* Recovered parity modules */}
          <Route path="/reports" element={<ProtectedRoute page="reports"><Layout><Reports /></Layout></ProtectedRoute>} />
          <Route path="/executive" element={<ProtectedRoute page="executive"><Layout><ExecutiveDashboard /></Layout></ProtectedRoute>} />
          <Route path="/items-to-approve" element={<ProtectedRoute page="approvals"><Layout><Approvals /></Layout></ProtectedRoute>} />
          <Route path="/alerts" element={<ProtectedRoute page="alerts"><Layout><Alerts /></Layout></ProtectedRoute>} />
          <Route path="/discussions" element={<ProtectedRoute page="discussions"><Layout><Discussions /></Layout></ProtectedRoute>} />
          <Route path="/dw-survey" element={<ProtectedRoute page="dwsurvey"><Layout><DWSurvey /></Layout></ProtectedRoute>} />
          <Route path="/quotes/ws/:id" element={<ProtectedRoute page="quotes"><Layout><QuoteWorkspace /></Layout></ProtectedRoute>} />
          <Route path="/quotes/:id" element={<ProtectedRoute page="quotes"><Layout><QuotePage /></Layout></ProtectedRoute>} />
          <Route path="/feedback" element={<ProtectedRoute page="projects"><Layout><Feedback /></Layout></ProtectedRoute>} />
          <Route path="/scan/:code" element={<ProtectedRoute page="quotes"><ScanTag /></ProtectedRoute>} />
          <Route path="/quotes/walk" element={<ProtectedRoute page="quotes"><Layout><StoreWalk /></Layout></ProtectedRoute>} />
          <Route path="/quotes/builder" element={<ProtectedRoute page="quote-builder"><Layout><QuoteBuilder /></Layout></ProtectedRoute>} />
          <Route path="/quotes/builder/:id" element={<ProtectedRoute page="quote-builder"><Layout><QuoteBuilder /></Layout></ProtectedRoute>} />
          <Route path="/stock-ledger" element={<ProtectedRoute page="stock-ledger"><Layout><StockLedger /></Layout></ProtectedRoute>} />
          <Route path="/data-centre" element={<ProtectedRoute page="data-centre"><Layout><DataCentre /></Layout></ProtectedRoute>} />
          <Route path="/admin/data-health" element={<ProtectedRoute page="data-health"><Layout><DataHealth /></Layout></ProtectedRoute>} />
          <Route path="/admin/staff-names" element={<ProtectedRoute page="data-health"><Layout><StaffNamesCleanup /></Layout></ProtectedRoute>} />
          <Route path="/admin/financial-year" element={<ProtectedRoute page="financial-year"><Layout><FinancialYear /></Layout></ProtectedRoute>} />
          <Route path="/admin/workflows" element={<ProtectedRoute page="workflows"><Layout><Workflows /></Layout></ProtectedRoute>} />
          <Route path="/admin/forms" element={<ProtectedRoute page="forms"><Layout><FormBuilder /></Layout></ProtectedRoute>} />
          <Route path="/admin/flows" element={<ProtectedRoute page="flows"><Layout><Flows /></Layout></ProtectedRoute>} />
          <Route path="/admin/go-live" element={<ProtectedRoute page="go-live"><Layout><GoLiveData /></Layout></ProtectedRoute>} />
          <Route path="/admin/staff-import" element={<ProtectedRoute page="staff-import"><Layout><StaffImport /></Layout></ProtectedRoute>} />
          {/* Start here (docs/GUIDANCE.md) rides grants people already have, so nobody needs re-permissioning. */}
          <Route path="/start" element={<ProtectedRoute page={["dashboard", "leads", "quotes", "visitors", "tasks", "calls", "customers", "attendance", "invoice-gen", "cashbook", "finance-payments", "inventory", "purchase-orders", "projects"]}><Layout><StartHere /></Layout></ProtectedRoute>} />
          <Route path="/admin/data-check" element={<ProtectedRoute page="data-check"><Layout><DataCheck /></Layout></ProtectedRoute>} />
          <Route path="/admin/recycle-bin" element={<ProtectedRoute page="audit-trail"><Layout><RecycleBin /></Layout></ProtectedRoute>} />
          <Route path="/admin/greetings" element={<ProtectedRoute page="greetings"><Layout><Greetings /></Layout></ProtectedRoute>} />
          <Route path="/admin/business" element={<ProtectedRoute page="business"><Layout><BusinessSettings /></Layout></ProtectedRoute>} />
          <Route path="/admin/master-data" element={<ProtectedRoute page="master-data"><Layout><MasterData /></Layout></ProtectedRoute>} />
          <Route path="/admin/custom-fields" element={<ProtectedRoute page="custom-fields"><Layout><CustomFields /></Layout></ProtectedRoute>} />
          <Route path="/admin/teams" element={<ProtectedRoute page="teams"><Layout><Teams /></Layout></ProtectedRoute>} />
          <Route path="/admin/roles-permissions" element={<ProtectedRoute page="roles-permissions"><Layout><RolesPermissions /></Layout></ProtectedRoute>} />
          <Route path="/contacts" element={<ProtectedRoute page={["customers", "architects"]}><Layout><Contacts /></Layout></ProtectedRoute>} />
          <Route path="/contacts/:id" element={<ProtectedRoute page={["customers", "architects"]}><Layout><ContactPage /></Layout></ProtectedRoute>} />
          <Route path="/customers" element={<ProtectedRoute page="customers"><Layout><Customers /></Layout></ProtectedRoute>} />
          <Route path="/customers/:id" element={<ProtectedRoute page="customers"><Layout><CustomerPage /></Layout></ProtectedRoute>} />
          <Route path="/quotes/followups" element={<ProtectedRoute page="quote-followups"><Layout><QuoteFollowups /></Layout></ProtectedRoute>} />
          <Route path="/reports/project-pnl" element={<ProtectedRoute page="project-pnl"><Layout><ProjectPnL /></Layout></ProtectedRoute>} />
          <Route path="/incentives" element={<ProtectedRoute page="incentives"><Layout><Incentives /></Layout></ProtectedRoute>} />
          <Route path="/payments" element={<ProtectedRoute page="finance-payments"><Layout><Payments /></Layout></ProtectedRoute>} />
          <Route path="/audit" element={<ProtectedRoute page="audit-trail"><Layout><AuditTrail /></Layout></ProtectedRoute>} />
          <Route path="/record-chain" element={<ProtectedRoute page="record-chain"><Layout><RecordChain /></Layout></ProtectedRoute>} />
          {/* Unknown URL (old bookmark, typo) -> home instead of a blank page. */}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </Suspense>
        </GuideProvider>
      </BrowserRouter>
      </LostReasonProvider>
      </PrivacyModeProvider>
      </TenantConfigProvider>
    </AuthProvider>
  );
}

export default App;
