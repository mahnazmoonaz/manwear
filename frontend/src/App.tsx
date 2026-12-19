import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth/AuthContext";
import { MENU, menuForRole } from "./auth/menu";
import { Layout } from "./components/Layout";
import { LoginPage } from "./pages/LoginPage";
import { FinancePage } from "./pages/FinancePage";
import { DashboardPage } from "./pages/DashboardPage";
import { ReportsPage } from "./pages/ReportsPage";
import { InventoryPage } from "./pages/InventoryPage";
import { MaterialsPage } from "./pages/MaterialsPage";
import { OrderDetailPage } from "./pages/OrderDetailPage";
import { OrderFormPage } from "./pages/OrderFormPage";
import { OrdersPage } from "./pages/OrdersPage";
import { ImportPage } from "./pages/ImportPage";
import { AssistantPage } from "./pages/AssistantPage";
import { AuditPage } from "./pages/AuditPage";
import { UsersPage } from "./pages/UsersPage";
import { MarketingPage } from "./pages/MarketingPage";
import { PartiesPage } from "./pages/PartiesPage";
import { ProductionPage } from "./pages/ProductionPage";
import { RunPage } from "./pages/RunPage";
import { PurchaseOrderDetailPage } from "./pages/PurchaseOrderDetailPage";
import { PurchasingPage } from "./pages/PurchasingPage";
import { PlaceholderPage } from "./pages/PlaceholderPage";
import { ProductDetailPage } from "./pages/ProductDetailPage";
import { ProductsPage } from "./pages/ProductsPage";
import type { ReactNode } from "react";

const IMPLEMENTED = new Set(["/customers", "/suppliers", "/materials", "/products", "/orders", "/inventory", "/purchasing", "/production", "/dashboard", "/reports", "/finance", "/marketing", "/users", "/audit", "/import", "/assistant"]);

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <div className="login-wrap" role="status">در حال بارگذاری…</div>;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return <>{children}</>;
}

/** فقط تجربهٔ کاربری: دسترسی واقعی را سرور کنترل می‌کند. */
function RoleRoute({ path, children }: { path: string; children: ReactNode }) {
  const { user } = useAuth();
  const allowed = MENU.find((m) => m.path === path)?.roles.includes(user!.role);
  return allowed ? <>{children}</> : <div className="card" role="alert">شما به این بخش دسترسی ندارید.</div>;
}

function Home() {
  const { user } = useAuth();
  const first = menuForRole(user?.role)[0];
  return first ? <Navigate to={first.path} replace /> : <div className="card">برای حساب شما هنوز بخشی فعال نشده است.</div>;
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<RequireAuth><Layout /></RequireAuth>}>
        <Route index element={<Home />} />
        <Route path="/customers" element={<RoleRoute path="/customers"><PartiesPage path="/customers" title="مشتریان" singular="مشتری" writePermission="customer:write" /></RoleRoute>} />
        <Route path="/suppliers" element={<RoleRoute path="/suppliers"><PartiesPage path="/suppliers" title="تأمین‌کنندگان" singular="تأمین‌کننده" writePermission="supplier:write" /></RoleRoute>} />
        <Route path="/materials" element={<RoleRoute path="/materials"><MaterialsPage /></RoleRoute>} />
        <Route path="/inventory" element={<RoleRoute path="/inventory"><InventoryPage /></RoleRoute>} />
        <Route path="/purchasing" element={<RoleRoute path="/purchasing"><PurchasingPage /></RoleRoute>} />
        <Route path="/purchasing/orders/:id" element={<RoleRoute path="/purchasing"><PurchaseOrderDetailPage /></RoleRoute>} />
        <Route path="/production" element={<RoleRoute path="/production"><ProductionPage /></RoleRoute>} />
        <Route path="/production/:id" element={<RoleRoute path="/production"><RunPage /></RoleRoute>} />
        <Route path="/dashboard" element={<RoleRoute path="/dashboard"><DashboardPage /></RoleRoute>} />
        <Route path="/reports" element={<RoleRoute path="/reports"><ReportsPage /></RoleRoute>} />
        <Route path="/finance" element={<RoleRoute path="/finance"><FinancePage /></RoleRoute>} />
        <Route path="/marketing" element={<RoleRoute path="/marketing"><MarketingPage /></RoleRoute>} />
        <Route path="/assistant" element={<RoleRoute path="/assistant"><AssistantPage /></RoleRoute>} />
        <Route path="/import" element={<RoleRoute path="/import"><ImportPage /></RoleRoute>} />
        <Route path="/users" element={<RoleRoute path="/users"><UsersPage /></RoleRoute>} />
        <Route path="/audit" element={<RoleRoute path="/audit"><AuditPage /></RoleRoute>} />
        <Route path="/orders" element={<RoleRoute path="/orders"><OrdersPage /></RoleRoute>} />
        <Route path="/orders/new" element={<RoleRoute path="/orders"><OrderFormPage /></RoleRoute>} />
        <Route path="/orders/:id" element={<RoleRoute path="/orders"><OrderDetailPage /></RoleRoute>} />
        <Route path="/orders/:id/edit" element={<RoleRoute path="/orders"><OrderFormPage /></RoleRoute>} />
        <Route path="/products" element={<RoleRoute path="/products"><ProductsPage /></RoleRoute>} />
        <Route path="/products/:id" element={<RoleRoute path="/products"><ProductDetailPage /></RoleRoute>} />
        {MENU.filter((m) => !IMPLEMENTED.has(m.path)).map((m) => (
          <Route key={m.path} path={`${m.path}/*`} element={<RoleRoute path={m.path}><PlaceholderPage title={m.label} /></RoleRoute>} />
        ))}
        <Route path="*" element={<div className="card">صفحه پیدا نشد.</div>} />
      </Route>
    </Routes>
  );
}
