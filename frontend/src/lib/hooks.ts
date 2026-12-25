import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";
import { useAuth } from "@/app/auth";
import { useToast } from "@/ui/overlays";
import { useUrlState } from "@/ui/table";
import { api } from "./api";
import type { Member, PageOf } from "./types";

type Params = Record<string, string | number | boolean | undefined | string[]>;

export const useGet = <T,>(path: string, params?: Params, o: { enabled?: boolean; refetchInterval?: number } = {}) =>
  useQuery({ queryKey: [path, params ?? {}], queryFn: ({ signal }) => api.get<T>(path, params, signal), ...o });

export const useList = <T,>(path: string, params: Params) =>
  useQuery({ queryKey: [path, params], queryFn: ({ signal }) => api.get<PageOf<T>>(path, params, signal), placeholderData: keepPreviousData });

/** A write that reports its outcome and refreshes everything on screen that could have changed. */
export function useAction<A, R = unknown>(fn: (a: A) => Promise<R>, o: { success?: string | ((r: R) => string); onSuccess?: (r: R, a: A) => void } = {}) {
  const client = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: fn,
    onSuccess: (r, a) => {
      void client.invalidateQueries();
      if (o.success) toast.success(typeof o.success === "function" ? o.success(r) : o.success);
      o.onSuccess?.(r, a);
    },
    onError: (e) => toast.error(e),
  });
}

export const RANGES = [
  { value: "24h", label: "Last 24 hours", hours: 24 }, { value: "7d", label: "Last 7 days", hours: 168 },
  { value: "30d", label: "Last 30 days", hours: 720 }, { value: "90d", label: "Last 90 days", hours: 2160 },
];
/** Date range from the URL. The end is rounded up to the minute so the query key stays stable between renders. */
export function useRange(fallback = "7d") {
  const url = useUrlState();
  const value = RANGES.find((r) => r.value === url.get("range"))?.value ?? fallback;
  const minute = Math.ceil(Date.now() / 60_000);
  const params = useMemo(() => {
    const to = minute * 60_000;
    const hours = RANGES.find((r) => r.value === value)!.hours;
    return { date_from: new Date(to - hours * 3600_000).toISOString(), date_to: new Date(to).toISOString() };
    // Recomputed when the range changes or the page remounts, not every minute.
    // eslint-disable-next-line
  }, [value]);
  return { value, params, set: (v: string) => url.set({ range: v === fallback ? undefined : v }) };
}

/** People who can own alerts and incidents. */
export function useAssignees() {
  const { can } = useAuth();
  const q = useGet<Member[]>("/users", undefined, { enabled: can("users:read") });
  return (q.data ?? []).filter((m) => m.is_active && !["viewer", "auditor"].includes(m.role));
}
