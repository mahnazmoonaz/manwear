#!/usr/bin/env bash
# اجرا از ریشهٔ پروژهٔ manwear (Git Bash):  bash apply.sh
set -e
[ -f frontend/src/App.tsx ] || { echo "اسکریپت را در ریشهٔ پروژهٔ manwear اجرا کنید."; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
cp -r "$HERE/frontend/src/." frontend/src/

APP=frontend/src/App.tsx; MENU=frontend/src/auth/menu.ts; CSS=frontend/src/styles.css
grep -q ManagementDashboardPage $APP || {
  sed -i 's|^import { ProductsPage } from "./pages/ProductsPage";|&\nimport { ManagementDashboardPage } from "./pages/ManagementDashboardPage";|' $APP
  sed -i 's|"/finance"\]);|"/finance", "/management"]);|' $APP
  sed -i '/path="\/finance"/a\        <Route path="/management" element={<RoleRoute path="/management"><ManagementDashboardPage /></RoleRoute>} />' $APP
}
grep -q '"/management"' $MENU || \
  sed -i '/path: "\/dashboard"/a\  { path: "/management", label: "داشبورد مدیریتی", roles: ["admin", "manager"] },' $MENU
grep -q -- '--c-sales' $CSS || {
  sed -i '0,/--sidebar-w: 248px;/s||&\n  --c-sales: #3b6fd4; --c-costs: #b0802c; --c-profit: #2d7a58; --c-orders: #7b5cd6; --c-muted: #8a94a6;|' $CSS
  sed -i '0,/--danger-soft: #3a1f1c;/s||&\n    --c-sales: #6c96ee; --c-costs: #d9a64a; --c-profit: #4bb589; --c-orders: #a28cf0;|' $CSS
}
sed -i 's/toBe(15)/toBe(16)/' frontend/src/components/components.test.tsx
sed -i 's/toHaveLength(15)/toHaveLength(16)/' frontend/src/auth/AuthContext.test.ts
echo "انجام شد. حالا: cd frontend && npm run typecheck && npm test"
