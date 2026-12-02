import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth/AuthContext";
import { MENU, menuForRole } from "./auth/menu";
import { Layout } from "./components/Layout";
import { LoginPage } from "./pages/LoginPage";
import { MaterialsPage } from "./pages/MaterialsPage";
import { OrderDetailPage } from "./pages/OrderDetailPage";
import { OrderFormPage } from "./pages/OrderFormPage";
import { OrdersPage } from "./pages/OrdersPage";
import { PartiesPage } from "./pages/PartiesPage";
import { PlaceholderPage } from "./pages/PlaceholderPage";
import { ProductDetailPage } from "./pages/ProductDetailPage";
import { ProductsPage } from "./pages/ProductsPage";
import type { ReactNode } from "react";

const IMPLEMENTED = new Set(["/customers", "/suppliers", "/materials", "/products", "/orders"]);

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
