import { useEffect, useState } from "react";

const EVENT = "studio-theme";

function currentDark(): boolean {
  return document.documentElement.classList.contains("dark");
}

export function useTheme() {
  const [dark, setDark] = useState(currentDark);

  useEffect(() => {
    const handler = () => setDark(currentDark());
    window.addEventListener(EVENT, handler);
    return () => window.removeEventListener(EVENT, handler);
  }, []);

  const toggle = () => {
    const next = !currentDark();
    document.documentElement.classList.toggle("dark", next);
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute("content", next ? "#070b0f" : "#f3f5f6");
    try {
      localStorage.setItem("studio-theme", next ? "dark" : "light");
    } catch {
      // storage can be unavailable in private mode
    }
    window.dispatchEvent(new Event(EVENT));
  };

  return { dark, toggle };
}
