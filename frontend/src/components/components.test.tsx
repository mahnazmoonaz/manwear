import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { menuForRole } from "../auth/menu";
import { ConfirmDialog } from "./ConfirmDialog";
import { DataTable } from "./DataTable";
import { JalaliDatePicker } from "./JalaliDatePicker";
import { Stepper } from "./Stepper";

describe("منوی نقش‌ها", () => {
  it("فروش به مالی و کاربران دسترسی منو ندارد", () => {
    const paths = menuForRole("sales").map((m) => m.path);
    expect(paths).not.toContain("/finance");
    expect(paths).not.toContain("/users");
    expect(paths).toContain("/orders");
    expect(paths).toContain("/customers");
    expect(paths).not.toContain("/suppliers");
  });
  it("admin همه منوها را می‌بیند", () => {
    expect(menuForRole("admin").length).toBe(15);
  });
});

describe("DataTable", () => {
  const rows = Array.from({ length: 25 }, (_, i) => ({ id: i + 1, name: i === 3 ? "پیراهن" : `شلوار ${i}` }));
  const cols = [{ key: "name", header: "نام" }];
  it("صفحه‌بندی ۱۰تایی و جستجو", async () => {
    render(<DataTable columns={cols} rows={rows} rowKey={(r) => r.id} />);
    expect(screen.getAllByRole("row")).toHaveLength(11); // سرستون + ۱۰
    await userEvent.click(screen.getByText("بعدی"));
    expect(screen.getByText("صفحهٔ ۲ از ۳")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("جستجو"), "پیراهن");
    expect(screen.getAllByRole("row")).toHaveLength(2);
  });
  it("حالت خالی", () => {
    render(<DataTable columns={cols} rows={[]} rowKey={(r: any) => r.id} />);
    expect(screen.getByText("موردی برای نمایش نیست.")).toBeInTheDocument();
  });
});

describe("ConfirmDialog", () => {
  it("تأیید، انصراف و Escape", async () => {
    const ok = vi.fn(), cancel = vi.fn();
    render(<ConfirmDialog open title="تأیید سفارش" onConfirm={ok} onCancel={cancel}>اثر: رزرو مواد</ConfirmDialog>);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await userEvent.click(screen.getByText("تأیید"));
    expect(ok).toHaveBeenCalled();
    await userEvent.keyboard("{Escape}");
    expect(cancel).toHaveBeenCalled();
  });
  it("بسته است وقتی open نیست", () => {
    render(<ConfirmDialog open={false} title="x" onConfirm={() => {}} onCancel={() => {}} />);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("Stepper", () => {
  it("مرحلهٔ جاری مشخص می‌شود", () => {
    render(<Stepper steps={[{ key: "a", label: "الف" }, { key: "b", label: "ب" }, { key: "c", label: "ج" }]} current="b" />);
    expect(screen.getByText("ب")).toHaveAttribute("aria-current", "step");
    expect(screen.getByText("الف")).toHaveClass("done");
    expect(screen.getByText("ج")).not.toHaveClass("done");
  });
});

describe("JalaliDatePicker", () => {
  it("تاریخ انتخابی ISO میلادی می‌دهد و شمسی نمایش می‌دهد", async () => {
    const onChange = vi.fn();
    render(<JalaliDatePicker label="موعد" value="2026-11-30" onChange={onChange} />);
    const input = screen.getByLabelText("موعد");
    expect(input).toHaveValue("۱۴۰۵/۰۹/۰۹");
    await userEvent.click(input);
    await userEvent.click(screen.getByRole("button", { name: "۱۵" }));
    expect(onChange).toHaveBeenCalledWith("2026-12-06"); // ۱۵ آذر ۱۴۰۵
  });
});
