import { isoToJalali, jalaliMonthLength, jalaliToIso, jalaliWeekday, toGregorian, toJalali } from "./jalali";

describe("تبدیل تاریخ شمسی", () => {
  it("نوروز ۱۴۰۳ برابر ۲۰ مارس ۲۰۲۴ است", () => {
    expect(toJalali(2024, 3, 20)).toEqual({ jy: 1403, jm: 1, jd: 1 });
  });
  it("۳۰ نوامبر ۲۰۲۶ برابر ۹ آذر ۱۴۰۵ است", () => {
    expect(toJalali(2026, 11, 30)).toEqual({ jy: 1405, jm: 9, jd: 9 });
  });
  it("رفت‌وبرگشت ISO بدون تغییر است", () => {
    for (const iso of ["2024-03-19", "2025-03-21", "2026-12-31", "2030-02-28"]) {
      expect(jalaliToIso(isoToJalali(iso)!)).toBe(iso);
    }
  });
  it("آخر اسفند سال کبیسه ۱۴۰۳ برابر ۲۹ اسفند است و ۱۴۰۴ سی‌ام ندارد", () => {
    expect(jalaliMonthLength(1403, 12)).toBe(30);
    expect(jalaliMonthLength(1404, 12)).toBe(29);
    expect(toGregorian({ jy: 1403, jm: 12, jd: 30 })).toEqual({ gy: 2025, gm: 3, gd: 20 });
  });
  it("روز هفته با شنبه=۰: ۱ فروردین ۱۴۰۵ (۲۱ مارس ۲۰۲۶) شنبه و ۹ آذر ۱۴۰۵ دوشنبه است", () => {
    expect(jalaliWeekday({ jy: 1405, jm: 1, jd: 1 })).toBe(0);
    expect(jalaliWeekday({ jy: 1405, jm: 9, jd: 9 })).toBe(2);
  });
  it("ورودی نامعتبر null می‌دهد", () => {
    expect(isoToJalali("abc")).toBeNull();
  });
});
