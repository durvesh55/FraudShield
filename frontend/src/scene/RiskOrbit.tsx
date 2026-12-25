import { lazy, Suspense } from "react";
import type { Level } from "@/lib/types";
import { cx } from "@/ui/primitives";
import type { Counts } from "./counts";

const Canvas = lazy(() => import("./Canvas"));

/** Decorative view of numbers that are always written out beside it, so it is hidden from assistive technology. */
export function RiskOrbit({ counts, focus, className }: { counts: Counts; focus?: Level | null; className?: string }) {
  return <div aria-hidden className={cx("relative overflow-hidden", className)}><Suspense fallback={null}><Canvas counts={counts} focus={focus} /></Suspense></div>;
}
