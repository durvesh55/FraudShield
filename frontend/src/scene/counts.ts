import type { Level } from "@/lib/types";

export type Counts = Record<Level, number>;
/** Above this many events, one coin stands for several. */
export const MAX_COINS = 420;
export const countLevels = (levels: (Level | null)[]): Counts => {
  const c: Counts = { LOW: 0, MEDIUM: 0, HIGH: 0, CRITICAL: 0 };
  for (const l of levels) if (l) c[l]++;
  return c;
};
