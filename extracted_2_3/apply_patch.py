#!/usr/bin/env python3
"""اعمال دو ویرایش کوچک روی فایل‌های موجود (idempotent). از ریشهٔ مخزن اجرا شود: python apply_patch.py"""
from pathlib import Path

p = Path("frontend/src/pages/FinancePage.tsx")
s = p.read_text(encoding="utf-8")
if "PeriodsTab" not in s:
    edits = [
        ('import { FinanceEntryDialog, type EntryMode } from "../components/FinanceEntryDialog";\n',
         'import { FinanceEntryDialog, type EntryMode } from "../components/FinanceEntryDialog";\nimport { FinanceReportsTab } from "../components/FinanceReportsTab";\nimport { PeriodsTab } from "../components/PeriodsTab";\n'),
        ('type Tab = "entries" | "customer" | "supplier" | "cost";', 'type Tab = "entries" | "customer" | "supplier" | "cost" | "reports" | "periods";'),
        ('["cost", "بهای تمام‌شده"]];', '["cost", "بهای تمام‌شده"], ["reports", "گزارش‌ها"], ["periods", "دوره‌ها"]];'),
        ('{tab === "entries" ? <EntriesTab /> : tab === "cost" ? <CostsTab /> : <AccountsTab key={tab} party={tab} />}',
         '{tab === "entries" ? <EntriesTab /> : tab === "cost" ? <CostsTab /> : tab === "reports" ? <FinanceReportsTab /> : tab === "periods" ? <PeriodsTab /> : <AccountsTab key={tab} party={tab} />}'),
    ]
    for old, new in edits:
        assert old in s, f"الگو پیدا نشد: {old[:40]}"
        s = s.replace(old, new, 1)
    p.write_text(s, encoding="utf-8")
    print("FinancePage.tsx به‌روز شد")
else:
    print("FinancePage.tsx قبلاً به‌روز شده است")
