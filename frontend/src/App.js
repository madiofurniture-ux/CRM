import "@/App.css";
import { Suspense, useEffect } from "react";
import lazyRetry from "@/lib/lazyRetry";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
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
import { SkinSync } from "@/components/SkinSwitch";
import { useShell } from "@/lib/menuLayout";

// Login is the only screen every visitor needs before auth, so it stays in
// the main bundle. Everything past it loads on demand — the app was
// shipping all ~27 pages in one bundle regardless of which one you landed
// on, which is most of what made the very first load feel slow.
import Login from "@/pages/Login";
const CommandCentre = lazyRetry(() => import("@/pages/CommandCentre"));
const SalesDashboard = lazyRetry(() => import("@/pages/SalesDashboard"));
const HomeDashboards = lazyRetry(() => import("@/pages/HomeDashboards"));
const BusinessPulse = lazyRetry(() => import("@/pages/BusinessPulse"));
const SalesDashboards = lazyRetry(() => import("@/pages/SalesDashboards"));
const AccountsHome = lazyRetry(() => import("@/pages/AccountsHome"));
const Pipeline = lazyRetry(() => import("@/pages/Pipeline"));
const Deals = lazyRetry(() => import("@/pages/Deals"));
const Forecast = lazyRetry(() => import("@/pages/Forecast"));
const Quotes = lazyRetry(() => import("@/pages/Quotes"));
const Sales = lazyRetry(() => import("@/pages/Sales"));
const DeliveryChallans = lazyRetry(() => import("@/pages/DeliveryChallans"));
const EWayBills = lazyRetry(() => import("@/pages/EWayBills"));
const BillMatching = lazyRetry(() => import("@/pages/BillMatching"));
const DocumentInbox = lazyRetry(() => import("@/pages/DocumentInbox"));
const Visitors = lazyRetry(() => import("@/pages/Visitors"));
const Calls = lazyRetry(() => import("@/pages/Calls"));
const WhatsAppInbox = lazyRetry(() => import("@/pages/WhatsAppInbox"));
const WhatsAppCampaigns = lazyRetry(() => import("@/pages/WhatsAppCampaigns"));
const EmailCampaigns = lazyRetry(() => import("@/pages/EmailCampaigns"));
const Analytics = lazyRetry(() => import("@/pages/Analytics"));
const SalesTracker = lazyRetry(() => import("@/pages/SalesTracker"));
const Leads = lazyRetry(() => import("@/pages/Leads"));
const LeadPage = lazyRetry(() => import("@/pages/LeadPage"));
const ArchitectPage = lazyRetry(() => import("@/pages/ArchitectPage"));
const LeadAssistant = lazyRetry(() => import("@/pages/LeadAssistant"));
const Architects = lazyRetry(() => import("@/pages/Architects"));
const Inventory = lazyRetry(() => import("@/pages/Inventory"));
const InventoryAnalytics = lazyRetry(() => import("@/pages/InventoryAnalytics"));
const InventoryItemPage = lazyRetry(() => import("@/pages/InventoryItemPage"));
const PurchaseOrders = lazyRetry(() => import("@/pages/PurchaseOrders"));
const OrderSheets = lazyRetry(() => import("@/pages/OrderSheets"));
const ManufacturerOrders = lazyRetry(() => import("@/pages/ManufacturerOrders"));
const VendorOrderPage = lazyRetry(() => import("@/pages/VendorOrderPage"));
const SalesOrderPage = lazyRetry(() => import("@/pages/SalesOrderPage"));
const Procurement = lazyRetry(() => import("@/pages/Procurement"));
const ProcurementRequestPage = lazyRetry(() => import("@/pages/ProcurementRequestPage"));
const DwPriceLists = lazyRetry(() => import("@/pages/DwPriceLists"));
const Tasks = lazyRetry(() => import("@/pages/Tasks"));
const DailyPlanner = lazyRetry(() => import("@/pages/DailyPlanner"));
const WorkScheduler = lazyRetry(() => import("@/pages/WorkScheduler"));
const GoodsReceipts = lazyRetry(() => import("@/pages/GoodsReceipts"));
const StockCounts = lazyRetry(() => import("@/pages/StockCounts"));
const StockTransfers = lazyRetry(() => import("@/pages/StockTransfers"));
const ProductSets = lazyRetry(() => import("@/pages/ProductSets"));
const ProductSetPage = lazyRetry(() => import("@/pages/ProductSetPage"));
const Samples = lazyRetry(() => import("@/pages/Samples"));
const SamplePage = lazyRetry(() => import("@/pages/SamplePage"));
const MapMaterials = lazyRetry(() => import("@/pages/MapMaterials"));
const Projects = lazyRetry(() => import("@/pages/Projects"));
const Attendance = lazyRetry(() => import("@/pages/Attendance"));
const PayrollPage = lazyRetry(() => import("@/pages/PayrollPage"));
const RoleManager = lazyRetry(() => import("@/pages/RoleManager"));

// Previously orphaned — the sidebar linked to these but no route existed
const Outstanding = lazyRetry(() => import("@/pages/Outstanding"));
const Invoices = lazyRetry(() => import("@/pages/Invoices"));
const PettyCash = lazyRetry(() => import("@/pages/PettyCash"));
const MoneyRequests = lazyRetry(() => import("@/pages/MoneyRequests"));
const ProfitLoss = lazyRetry(() => import("@/pages/ProfitLoss"));
const Cashbook = lazyRetry(() => import("@/pages/Cashbook"));
const TallyLedger = lazyRetry(() => import("@/pages/TallyLedger"));
const Meets = lazyRetry(() => import("@/pages/Meets"));

// Recovered parity modules
const Reports = lazyRetry(() => import("@/pages/Reports"));
const ExecutiveDashboard = lazyRetry(() => import("@/pages/ExecutiveDashboard"));
const Alerts = lazyRetry(() => import("@/pages/Alerts"));
const Discussions = lazyRetry(() => import("@/pages/Discussions"));
const PromoterMeetings = lazyRetry(() => import("@/pages/PromoterMeetings"));
const DWSurvey = lazyRetry(() => import("@/pages/DWSurvey"));
const QuoteWorkspace = lazyRetry(() => import("@/pages/QuoteWorkspace"));
const QuoteBuilder = lazyRetry(() => import("@/pages/QuoteBuilder"));
const QuotePage = lazyRetry(() => import("@/pages/QuotePage"));
const StoreWalk = lazyRetry(() => import("@/pages/StoreWalk"));
// A price tag's QR code (…/scan/<code>): Store Walk for sales, the stock item for store staff (pages/ScanTag.jsx).
const ScanTag = lazyRetry(() => import("@/pages/ScanTag"));
const StockLedger = lazyRetry(() => import("@/pages/StockLedger"));
const DataCentre = lazyRetry(() => import("@/pages/DataCentre"));
const DataHealth = lazyRetry(() => import("@/pages/DataHealth"));
const StaffNamesCleanup = lazyRetry(() => import("@/pages/StaffNamesCleanup"));
const FinancialYear = lazyRetry(() => import("@/pages/FinancialYear"));
const Workflows = lazyRetry(() => import("@/pages/Workflows"));
const FormBuilder = lazyRetry(() => import("@/pages/FormBuilder"));
const Flows = lazyRetry(() => import("@/pages/Flows"));
const GoLiveData = lazyRetry(() => import("@/pages/GoLiveData"));
const StaffImport = lazyRetry(() => import("@/pages/StaffImport"));
const Approvals = lazyRetry(() => import("@/pages/Approvals"));
const DataCheck = lazyRetry(() => import("@/pages/DataCheck"));
const RecycleBin = lazyRetry(() => import("@/pages/RecycleBin"));
const Greetings = lazyRetry(() => import("@/pages/Greetings"));
const StartHere = lazyRetry(() => import("@/pages/StartHere"));
const BusinessSettings = lazyRetry(() => import("@/pages/BusinessSettings"));
const MasterData = lazyRetry(() => import("@/pages/MasterData"));
const CustomFields = lazyRetry(() => import("@/pages/CustomFields"));
const Teams = lazyRetry(() => import("@/pages/Teams"));
const RolesPermissions = lazyRetry(() => import("@/pages/RolesPermissions"));
const AccessHistory = lazyRetry(() => import("@/pages/AccessHistory"));

// Operational flow: Customer
const Customers = lazyRetry(() => import("@/pages/Customers"));
const Contacts = lazyRetry(() => import("@/pages/Contacts"));
const ContactPage = lazyRetry(() => import("@/pages/ContactPage"));
const CustomerPage = lazyRetry(() => import("@/pages/CustomerPage"));
const ProjectPage = lazyRetry(() => import("@/pages/ProjectPage"));
const QuoteFollowups = lazyRetry(() => import("@/pages/QuoteFollowups"));
const ProjectPnL = lazyRetry(() => import("@/pages/ProjectPnL"));
const Incentives = lazyRetry(() => import("@/pages/Incentives"));
const Payments = lazyRetry(() => import("@/pages/Payments"));
const AuditTrail = lazyRetry(() => import("@/pages/AuditTrail"));
const RecordChain = lazyRetry(() => import("@/pages/RecordChain"));
const Service = lazyRetry(() => import("@/pages/Service"));
const SiteVisits = lazyRetry(() => import("@/pages/SiteVisits"));
const Catalogues = lazyRetry(() => import("@/pages/Catalogues"));
const StockCatalogue = lazyRetry(() => import("@/pages/StockCatalogue"));
const ClearanceCombos = lazyRetry(() => import("@/pages/ClearanceCombos"));
const BrochureRebrand = lazyRetry(() => import("@/pages/BrochureRebrand"));
const VendorBrochures = lazyRetry(() => import("@/pages/VendorBrochures"));
const VirtualCatalogue = lazyRetry(() => import("@/pages/VirtualCatalogue"));
const ArchitectStudio = lazyRetry(() => import("@/pages/ArchitectStudio"));
const Moodboards = lazyRetry(() => import("@/pages/Moodboards"));
const StudioKits = lazyRetry(() => import("@/pages/StudioKits"));
const ComboBoard = lazyRetry(() => import("@/pages/ComboBoard"));
const PublicCatalogue = lazyRetry(() => import("@/pages/PublicCatalogue"));
const PublicFeedback = lazyRetry(() => import("@/pages/PublicFeedback"));
const PublicQuote = lazyRetry(() => import("@/pages/PublicQuote"));
const StudioPortal = lazyRetry(() => import("@/pages/StudioPortal"));
const Feedback = lazyRetry(() => import("@/pages/Feedback"));
const FollowUps = lazyRetry(() => import("@/pages/FollowUps"));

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
      <SkinSync />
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
          <Route path="/sp/:token" element={<StudioPortal kind="architect" />} />
          <Route path="/sc/:token" element={<StudioPortal kind="client" />} />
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
          <Route path="/deals" element={<ProtectedRoute page="quotes"><Layout><Deals /></Layout></ProtectedRoute>} />
          <Route path="/forecast" element={<ProtectedRoute page="quotes"><Layout><Forecast /></Layout></ProtectedRoute>} />
          <Route path="/quotes" element={<ProtectedRoute page="quotes"><Layout><Quotes /></Layout></ProtectedRoute>} />
          <Route path="/sales" element={<ProtectedRoute page="sales"><Layout><Sales /></Layout></ProtectedRoute>} />
          <Route path="/sales/:id" element={<ProtectedRoute page="sales"><Layout><SalesOrderPage /></Layout></ProtectedRoute>} />
          <Route path="/delivery-challans" element={<ProtectedRoute page="sales"><Layout><DeliveryChallans /></Layout></ProtectedRoute>} />
          <Route path="/visitors" element={<ProtectedRoute page="visitors"><Layout><Visitors /></Layout></ProtectedRoute>} />
          <Route path="/calls" element={<ProtectedRoute page="calls"><Layout><Calls /></Layout></ProtectedRoute>} />
          <Route path="/whatsapp" element={<ProtectedRoute page="whatsapp"><Layout><WhatsAppInbox /></Layout></ProtectedRoute>} />
          <Route path="/whatsapp/campaigns" element={<ProtectedRoute page="whatsapp"><Layout><WhatsAppCampaigns /></Layout></ProtectedRoute>} />
          <Route path="/email/campaigns" element={<ProtectedRoute page="email-campaigns"><Layout><EmailCampaigns /></Layout></ProtectedRoute>} />
          <Route path="/pulse" element={<ProtectedRoute page="analytics"><Layout><BusinessPulse /></Layout></ProtectedRoute>} />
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
          <Route path="/stock-transfers" element={<ProtectedRoute page="inventory"><Layout><StockTransfers /></Layout></ProtectedRoute>} />
          <Route path="/materials" element={<ProtectedRoute page="inventory"><Layout><MapMaterials /></Layout></ProtectedRoute>} />
          {/* Product sets and the Sample Library (docs/PRODUCT_SETS_AND_SAMPLES.md). */}
          <Route path="/product-sets" element={<ProtectedRoute page="inventory"><Layout><ProductSets /></Layout></ProtectedRoute>} />
          <Route path="/product-sets/:id" element={<ProtectedRoute page="inventory"><Layout><ProductSetPage /></Layout></ProtectedRoute>} />
          <Route path="/samples" element={<ProtectedRoute page={["inventory", "quotes"]}><Layout><Samples /></Layout></ProtectedRoute>} />
          <Route path="/samples/:id" element={<ProtectedRoute page={["inventory", "quotes"]}><Layout><SamplePage /></Layout></ProtectedRoute>} />
          <Route path="/projects" element={<ProtectedRoute page="projects"><Layout><Projects /></Layout></ProtectedRoute>} />
          <Route path="/projects/:id" element={<ProtectedRoute page="projects"><Layout><ProjectPage /></Layout></ProtectedRoute>} />
          <Route path="/catalogues" element={<ProtectedRoute page="documents"><Layout><Catalogues /></Layout></ProtectedRoute>} />
          <Route path="/catalogues/stock" element={<ProtectedRoute page="inventory"><Layout><StockCatalogue /></Layout></ProtectedRoute>} />
          <Route path="/catalogues/clearance" element={<ProtectedRoute><Layout><ClearanceCombos /></Layout></ProtectedRoute>} />
          <Route path="/catalogues/rebrand" element={<ProtectedRoute page="documents"><Layout><BrochureRebrand /></Layout></ProtectedRoute>} />
          <Route path="/architect-studio" element={<ProtectedRoute page={["quotes", "visitors", "leads"]}><Layout><ArchitectStudio /></Layout></ProtectedRoute>} />
          <Route path="/architect-studio/boards" element={<ProtectedRoute page={["quotes", "visitors", "leads"]}><Layout><Moodboards /></Layout></ProtectedRoute>} />
          <Route path="/architect-studio/boards/:id" element={<ProtectedRoute page={["quotes", "visitors", "leads"]}><Layout><Moodboards /></Layout></ProtectedRoute>} />
          <Route path="/architect-studio/kits" element={<ProtectedRoute page={["quotes", "visitors", "leads"]}><Layout><StudioKits /></Layout></ProtectedRoute>} />
          <Route path="/architect-studio/kits/:id" element={<ProtectedRoute page={["quotes", "visitors", "leads"]}><Layout><StudioKits /></Layout></ProtectedRoute>} />
          <Route path="/architect-studio/kits/:id/board" element={<ProtectedRoute page={["quotes", "visitors", "leads"]}><Layout><ComboBoard /></Layout></ProtectedRoute>} />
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
          <Route path="/eway-bills" element={<ProtectedRoute page={["invoice-gen", "sales"]}><Layout><EWayBills /></Layout></ProtectedRoute>} />
          <Route path="/petty-cash" element={<ProtectedRoute page="petty"><Layout><PettyCash /></Layout></ProtectedRoute>} />
          <Route path="/money-requests" element={<ProtectedRoute page="expenses"><Layout><MoneyRequests /></Layout></ProtectedRoute>} />
          <Route path="/approvals" element={<ProtectedRoute page="expenses"><Layout><MoneyRequests /></Layout></ProtectedRoute>} />
          <Route path="/finance/pnl" element={<ProtectedRoute page="pnl"><Layout><ProfitLoss /></Layout></ProtectedRoute>} />
          <Route path="/cashbook" element={<ProtectedRoute page="cashbook"><Layout><Cashbook /></Layout></ProtectedRoute>} />
          <Route path="/finance/tally" element={<ProtectedRoute page="cashbook"><Layout><TallyLedger /></Layout></ProtectedRoute>} />
          <Route path="/finance/matching" element={<ProtectedRoute page="cashbook"><Layout><BillMatching /></Layout></ProtectedRoute>} />
          <Route path="/finance/documents" element={<ProtectedRoute page="cashbook"><Layout><DocumentInbox /></Layout></ProtectedRoute>} />
          <Route path="/meets" element={<ProtectedRoute page="meetplan"><Layout><Meets /></Layout></ProtectedRoute>} />

          {/* Recovered parity modules */}
          <Route path="/reports" element={<ProtectedRoute page="reports"><Layout><Reports /></Layout></ProtectedRoute>} />
          <Route path="/executive" element={<ProtectedRoute page="executive"><Layout><ExecutiveDashboard /></Layout></ProtectedRoute>} />
          <Route path="/items-to-approve" element={<ProtectedRoute page="approvals"><Layout><Approvals /></Layout></ProtectedRoute>} />
          <Route path="/alerts" element={<ProtectedRoute page="alerts"><Layout><Alerts /></Layout></ProtectedRoute>} />
          <Route path="/discussions" element={<ProtectedRoute page="discussions"><Layout><Discussions /></Layout></ProtectedRoute>} />
          <Route path="/promoter-meetings" element={<ProtectedRoute page="promoter-meetings"><Layout><PromoterMeetings /></Layout></ProtectedRoute>} />
          <Route path="/dw-survey" element={<ProtectedRoute page="dwsurvey"><Layout><DWSurvey /></Layout></ProtectedRoute>} />
          <Route path="/quotes/ws/:id" element={<ProtectedRoute page="quotes"><Layout><QuoteWorkspace /></Layout></ProtectedRoute>} />
          <Route path="/quotes/:id" element={<ProtectedRoute page="quotes"><Layout><QuotePage /></Layout></ProtectedRoute>} />
          <Route path="/feedback" element={<ProtectedRoute page="projects"><Layout><Feedback /></Layout></ProtectedRoute>} />
          <Route path="/scan/:code" element={<ProtectedRoute page={["quotes", "inventory"]}><Layout><ScanTag /></Layout></ProtectedRoute>} />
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
          <Route path="/admin/access-history" element={<ProtectedRoute page="roles-permissions"><Layout><AccessHistory /></Layout></ProtectedRoute>} />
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
