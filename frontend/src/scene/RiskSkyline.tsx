import { lazy, Suspense } from "react";
import type { Level } from "@/lib/types";
import { cx } from "@/ui/primitives";
import type { Skyline } from "./towers";

const Canvas = lazy(() => import("./Canvas"));

/** A picture of facts that are always written out beside it, so it is hidden from assistive technology. */
export function RiskSkyline({ skyline, focus, className }: { skyline: Skyline; focus?: Level | null; className?: string }) {
  return <div aria-hidden className={cx("relative overflow-hidden", className)}><Suspense fallback={null}><Canvas skyline={skyline} focus={focus} /></Suspense></div>;
}
