import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { menuForRole } from "../auth/menu";
import { ROLE_LABELS } from "../i18n/fa";
import { Button } from "./Button";
import { ThemeToggle } from "./ThemeToggle";

export function Layout() {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const items = menuForRole(user?.role);

  useEffect(() => setOpen(false), [location.pathname]);

  return (
    <div className="app">
      <aside className={`sidebar ${open ? "open" : ""}`} aria-label="منوی اصلی">
        <div className="brand">
          سامانه تولیدی
          <small>لباس مردانه</small>
        </div>
        <nav>
          {items.map((m) => (
            <NavLink key={m.path} to={m.path} className={({ isActive }) => (isActive ? "active" : "")}>
              {m.label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div className={`scrim ${open ? "open" : ""}`} onClick={() => setOpen(false)} aria-hidden="true" />
      <div className="main">
        <header className="topbar">
          <Button className="menu-btn" aria-label="باز کردن منو" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
            ☰
          </Button>
          <div className="spacer" />
          <ThemeToggle />
          <div className="who">
            {user?.full_name || user?.username}
            <small>{user ? ROLE_LABELS[user.role] : ""}</small>
          </div>
          <Button onClick={logout}>خروج</Button>
        </header>
        <main className="content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
