import { useEffect, useRef, useState } from "react";
import { useTheme } from "@/app/theme";
import type { Level } from "@/lib/types";
import { type Hover, SkylineScene } from "./engine";
import type { Skyline } from "./towers";

export default function Canvas({ skyline, focus = null }: { skyline: Skyline; focus?: Level | null }) {
  const host = useRef<HTMLDivElement>(null);
  const scene = useRef<SkylineScene | null>(null);
  const [hover, setHover] = useState<Hover | null>(null);
  const { theme } = useTheme();
  useEffect(() => {
    try {
      scene.current = new SkylineScene(host.current!, matchMedia("(prefers-reduced-motion: reduce)").matches, setHover);
    } catch { return; } // No WebGL: the page says everything in text as well, so it simply goes without the picture.
    return () => { scene.current?.dispose(); scene.current = null; };
  }, []);
  useEffect(() => { scene.current?.setSkyline(skyline); }, [skyline]);
  useEffect(() => { scene.current?.setFocus(focus); }, [focus]);
  useEffect(() => { scene.current?.applyTheme(); }, [theme]);
  return (
    <>
      <div ref={host} className="absolute inset-0" />
      {hover && <div style={{ left: hover.x, top: hover.y }} className="pointer-events-none absolute z-1 w-max max-w-56 -translate-x-1/2 -translate-y-[calc(100%+0.75rem)] rounded-control border border-line bg-surface px-3 py-2 text-caption text-ink shadow-lg"><p className="font-semibold">{hover.title}</p><p className="mt-0.5 text-muted">{hover.detail}</p></div>}
    </>
  );
}
