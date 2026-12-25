import { useEffect, useRef } from "react";
import { useTheme } from "@/app/theme";
import type { Level } from "@/lib/types";
import type { Counts } from "./counts";
import { ShieldScene } from "./engine";

export default function Canvas({ counts, focus = null }: { counts: Counts; focus?: Level | null }) {
  const host = useRef<HTMLDivElement>(null);
  const scene = useRef<ShieldScene | null>(null);
  const { theme } = useTheme();
  const { LOW, MEDIUM, HIGH, CRITICAL } = counts;
  useEffect(() => {
    try {
      scene.current = new ShieldScene(host.current!, matchMedia("(prefers-reduced-motion: reduce)").matches);
    } catch { return; } // No WebGL: the page says everything in text as well, so it simply goes without the picture.
    return () => { scene.current?.dispose(); scene.current = null; };
  }, []);
  useEffect(() => { scene.current?.setCounts({ LOW, MEDIUM, HIGH, CRITICAL }); }, [LOW, MEDIUM, HIGH, CRITICAL]);
  useEffect(() => { scene.current?.setFocus(focus); }, [focus]);
  useEffect(() => { scene.current?.applyTheme(); }, [theme]);
  return <div ref={host} className="absolute inset-0" />;
}
