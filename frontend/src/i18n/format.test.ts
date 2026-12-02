import { toEnDigits, toFaDigits } from "./digits";
import { formatDate, formatNumber, formatRial } from "./format";

describe("ارقام و قالب‌بندی", () => {
  it("لاتین → فارسی و برعکس", () => {
    expect(toFaDigits(1405)).toBe("۱۴۰۵");
    expect(toEnDigits("۱۲۳٫۵ ٠١")).toBe("123.5 01");
  });
  it("عدد و ریال با جداکنندهٔ هزارگان", () => {
    expect(formatNumber(1234567)).toBe("۱٬۲۳۴٬۵۶۷");
    expect(formatRial(5000)).toBe("۵٬۰۰۰ ریال");
    expect(formatNumber(null)).toBe("—");
    expect(formatNumber(1.5)).toBe("۱٫۵");
  });
  it("تاریخ شمسی با ارقام فارسی", () => {
    expect(formatDate("2026-11-30")).toBe("۱۴۰۵/۰۹/۰۹");
    expect(formatDate(null)).toBe("—");
  });
});
