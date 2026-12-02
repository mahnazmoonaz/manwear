import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";
import { PartiesPage } from "./PartiesPage";
import { ProductDetailPage } from "./ProductDetailPage";

vi.mock("../auth/AuthContext", () => ({ useCan: () => true, useAuth: () => ({ user: null }) }));

type Handler = (init: RequestInit | undefined) => { status: number; body: unknown };
function mockApi(routes: Record<string, Handler>) {
  const calls: { url: string; method: string; body: any }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string, init?: RequestInit) => {
      const url = String(input).replace("/api/v1", "").split("?")[0];
      const method = init?.method ?? "GET";
      calls.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      const h = routes[`${method} ${url}`];
      const r = h ? h(init) : { status: 404, body: { code: "not_found", message: "پیدا نشد" } };
      return Promise.resolve(new Response(JSON.stringify(r.body), { status: r.status, headers: { "Content-Type": "application/json" } }));
    }),
  );
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

describe("صفحهٔ مشتریان", () => {
  it("فهرست را نشان می‌دهد و مشتری جدید را با POST می‌فرستد", async () => {
    const page = { items: [{ id: 1, name: "علی رضایی", phone: "09121234567", address: null, is_active: true }], total: 1, limit: 10, offset: 0 };
    const calls = mockApi({
      "GET /customers": () => ({ status: 200, body: page }),
      "POST /customers": () => ({ status: 201, body: { ...page.items[0], id: 2 } }),
    });
    render(<PartiesPage path="/customers" title="مشتریان" singular="مشتری" writePermission="customer:write" />);
    expect(await screen.findByText("علی رضایی")).toBeInTheDocument();
    expect(screen.getByText("۰۹۱۲۱۲۳۴۵۶۷")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "مشتری جدید" }));
    const dlg = screen.getByRole("dialog");
    await userEvent.type(within(dlg).getByLabelText(/^نام/), "مشتری تازه");
    await userEvent.type(within(dlg).getByLabelText("تلفن"), "09120000000");
    await userEvent.click(within(dlg).getByRole("button", { name: "ذخیره" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")!.body).toEqual({ name: "مشتری تازه", phone: "09120000000", address: null });
  });

  it("نام خالی قبل از ارسال رد می‌شود", async () => {
    const calls = mockApi({ "GET /customers": () => ({ status: 200, body: { items: [], total: 0, limit: 10, offset: 0 } }) });
    render(<PartiesPage path="/customers" title="مشتریان" singular="مشتری" writePermission="customer:write" />);
    await userEvent.click(await screen.findByRole("button", { name: "مشتری جدید" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "ذخیره" }));
    expect(await screen.findByText("نام را وارد کنید.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });
});

describe("صفحهٔ محصول و BOM", () => {
  const product = { id: 7, name: "کت", description: null, is_active: true };
  const bomRow = { id: 1, product_id: 7, material_id: 3, material_name: "پارچه", material_unit: "متر", material_is_active: true, qty_per_unit: 1.5, waste_percent: 5 };
  const renderPage = () =>
    render(
      <MemoryRouter initialEntries={["/products/7"]}>
        <Routes><Route path="/products/:id" element={<ProductDetailPage />} /></Routes>
      </MemoryRouter>,
    );

  it("BOM را با واحد و ضایعات نشان می‌دهد", async () => {
    mockApi({
      "GET /products/7": () => ({ status: 200, body: product }),
      "GET /products/7/variants": () => ({ status: 200, body: [] }),
      "GET /products/7/bom": () => ({ status: 200, body: [bomRow] }),
    });
    renderPage();
    expect(await screen.findByText("۱٫۵ متر")).toBeInTheDocument();
    expect(screen.getByText("۵٪")).toBeInTheDocument();
  });

  it("خطای ماده تکراری سرور به فارسی نمایش داده می‌شود", async () => {
    const calls = mockApi({
      "GET /products/7": () => ({ status: 200, body: product }),
      "GET /products/7/variants": () => ({ status: 200, body: [] }),
      "GET /products/7/bom": () => ({ status: 200, body: [] }),
      "GET /materials": () => ({ status: 200, body: { items: [{ id: 3, name: "پارچه", unit: "متر", min_stock: 0, is_active: true }], total: 1, limit: 200, offset: 0 } }),
      "POST /products/7/bom": () => ({ status: 409, body: { code: "bom_duplicate_material", message: "این ماده قبلاً در BOM این محصول ثبت شده است." } }),
    });
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "ماده جدید" }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.selectOptions(await within(dlg).findByLabelText(/ماده اولیه/), "3");
    await userEvent.type(within(dlg).getByLabelText(/مصرف هر واحد/), "۲");
    await userEvent.click(within(dlg).getByRole("button", { name: "ذخیره" }));
    expect(await within(dlg).findByText("این ماده قبلاً در BOM این محصول ثبت شده است.")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")!.body).toEqual({ material_id: 3, qty_per_unit: 2, waste_percent: 0 });
  });

  it("مصرف صفر یا منفی قبل از ارسال رد می‌شود", async () => {
    const calls = mockApi({
      "GET /products/7": () => ({ status: 200, body: product }),
      "GET /products/7/variants": () => ({ status: 200, body: [] }),
      "GET /products/7/bom": () => ({ status: 200, body: [] }),
      "GET /materials": () => ({ status: 200, body: { items: [{ id: 3, name: "پارچه", unit: "متر", min_stock: 0, is_active: true }], total: 1, limit: 200, offset: 0 } }),
    });
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "ماده جدید" }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.selectOptions(await within(dlg).findByLabelText(/ماده اولیه/), "3");
    await userEvent.type(within(dlg).getByLabelText(/مصرف هر واحد/), "0");
    await userEvent.click(within(dlg).getByRole("button", { name: "ذخیره" }));
    expect(await within(dlg).findByText("عددی بزرگ‌تر از صفر وارد کنید.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });
});
