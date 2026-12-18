import { useState } from "react";
import { applyTheme, saveTheme, systemTheme, type Theme } from "../lib/theme";
import { Button } from "./Button";

/** دکمهٔ سراسری حالت روشن/تیره؛ انتخاب کاربر ذخیره می‌شود. */
export function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>(() => (document.documentElement.dataset.theme as Theme | undefined) ?? systemTheme());
  const toggle = () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    applyTheme(next);
    saveTheme(next);
    setTheme(next);
  };
  return (
    <Button onClick={toggle} aria-label={theme === "dark" ? "تغییر به حالت روشن" : "تغییر به حالت تیره"}>
      {theme === "dark" ? "حالت روشن" : "حالت تیره"}
    </Button>
  );
}
