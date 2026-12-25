import { createContext, type ReactNode, useContext, useState } from "react";

type Theme = "dark" | "light";
const Ctx = createContext<{ theme: Theme; setTheme: (t: Theme) => void }>({ theme: "light", setTheme: () => {} });
export const useTheme = () => useContext(Ctx);

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, set] = useState<Theme>(document.documentElement.dataset.theme === "dark" ? "dark" : "light");
  const setTheme = (t: Theme) => {
    document.documentElement.dataset.theme = t;
    try { localStorage.setItem("fs-theme", t); } catch { /* private mode: the choice lasts for this visit */ }
    set(t);
  };
  return <Ctx value={{ theme, setTheme }}>{children}</Ctx>;
}
