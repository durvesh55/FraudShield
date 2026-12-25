import { cx } from "@/ui/primitives";

/** Transaction streams crossing the band; a few pulses travel along them. */
export function Streams({ className }: { className?: string }) {
  const lines = Array.from({ length: 13 }, (_, i) => `M-40 ${40 + i * 46} C 300 ${10 + i * 40}, 520 ${330 + (i - 6) * 9}, 760 ${300 + (i - 6) * 12} S 1220 ${60 + i * 44}, 1500 ${20 + i * 50}`);
  return (
    <svg aria-hidden viewBox="0 0 1440 620" preserveAspectRatio="none" className={cx("absolute inset-0 size-full", className)} fill="none">
      {lines.map((d, i) => <path key={i} d={d} stroke="#fff" strokeOpacity={0.2} vectorEffect="non-scaling-stroke" />)}
      {[1, 4, 7, 10].map((i, n) => <path key={i} d={lines[i]} pathLength={100} className="pulse-line" stroke="#7df0d3" strokeWidth={2} strokeLinecap="round" vectorEffect="non-scaling-stroke" style={{ animationDelay: `${n * -2.3}s` }} />)}
    </svg>
  );
}
