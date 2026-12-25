import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, ChevronsUpDown, Search, X } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { count } from "@/lib/format";
import type { PageOf } from "@/lib/types";
import { Button, cx, EmptyState, ErrorState, Input, Select, Skeleton } from "./primitives";

export interface Column<T> {
  key: string; header: ReactNode; cell: (row: T) => ReactNode; sort?: string; align?: "right"; className?: string;
  /** Hidden below this width; the essentials stay visible on small screens. */
  from?: "sm" | "md" | "lg" | "xl";
}
const FROM = { sm: "hidden sm:table-cell", md: "hidden md:table-cell", lg: "hidden lg:table-cell", xl: "hidden xl:table-cell" };

/** Filters, sorting and paging live in the URL, so views can be linked, reloaded and stepped back through. */
export function useUrlState() {
  const [params, setParams] = useSearchParams();
  const get = (k: string) => params.get(k) ?? "";
  const set = (changes: Record<string, string | undefined>) => setParams((prev) => {
    const p = new URLSearchParams(prev);
    for (const [k, v] of Object.entries(changes)) { if (v) p.set(k, v); else p.delete(k); }
    if (!("page" in changes)) p.delete("page");
    return p;
  }, { replace: true });
  return { get, set, page: Math.max(1, Number(params.get("page")) || 1), params };
}
export type UrlState = ReturnType<typeof useUrlState>;

export function DataTable<T extends { id: string }>({ q, columns, label, url, defaultSort, empty, selection, rowLabel }: {
  q: { data: PageOf<T> | undefined; error: unknown; refetch: () => unknown; isPlaceholderData?: boolean };
  columns: Column<T>[]; label: string; url: UrlState; defaultSort?: string; empty: ReactNode;
  selection?: { ids: Set<string>; set: (ids: Set<string>) => void; selectable: (row: T) => boolean }; rowLabel?: (row: T) => string;
}) {
  const sort = url.get("sort") || defaultSort || "";
  if (q.error && !q.data) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const rows = q.data?.items;
  const able = selection ? (rows ?? []).filter(selection.selectable) : [];
  const all = able.length > 0 && able.every((r) => selection!.ids.has(r.id));
  const toggle = (ids: string[], on: boolean) => {
    const next = new Set(selection!.ids);
    ids.forEach((i) => (on ? next.add(i) : next.delete(i)));
    selection!.set(next);
  };
  return (
    <>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={label}>
        <table className={cx("w-full border-collapse text-left text-meta transition-opacity", q.isPlaceholderData && "opacity-60")} aria-busy={!rows}>
          <thead>
            <tr className="border-y border-line bg-elevated/50 text-muted">
              {selection && <th className="w-10 py-2.5 pl-5"><input type="checkbox" className="size-4 accent-[var(--accent)]" aria-label="Select all on this page" checked={all} disabled={!able.length} onChange={(e) => toggle(able.map((r) => r.id), e.target.checked)} /></th>}
              {columns.map((c) => {
                const dir = c.sort && sort.replace("-", "") === c.sort ? (sort.startsWith("-") ? "descending" : "ascending") : undefined;
                const Icon = dir === "descending" ? ArrowDown : dir === "ascending" ? ArrowUp : ChevronsUpDown;
                return (
                  <th key={c.key} scope="col" aria-sort={c.sort ? dir ?? "none" : undefined} className={cx("px-3 py-2.5 font-medium whitespace-nowrap first:pl-5 last:pr-5", c.align === "right" && "text-right", c.from && FROM[c.from])}>
                    {c.sort
                      ? <button type="button" className={cx("inline-flex items-center gap-1 hover:text-ink", dir && "text-ink")} onClick={() => url.set({ sort: dir === "descending" ? c.sort : `-${c.sort}` })}>{c.header}<Icon className="size-3.5" aria-hidden /></button>
                      : c.header}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {rows
              ? rows.map((r) => (
                <tr key={r.id} className="border-b border-line transition-colors last:border-0 hover:bg-elevated/50">
                  {selection && <td className="py-2.5 pl-5"><input type="checkbox" className="size-4 accent-[var(--accent)]" aria-label={`Select ${rowLabel?.(r) ?? "row"}`} disabled={!selection.selectable(r)} checked={selection.ids.has(r.id)} onChange={(e) => toggle([r.id], e.target.checked)} /></td>}
                  {columns.map((c) => <td key={c.key} className={cx("px-3 py-2.5 align-middle first:pl-5 last:pr-5", c.align === "right" && "num text-right", c.from && FROM[c.from], c.className)}>{c.cell(r)}</td>)}
                </tr>
              ))
              : Array.from({ length: 8 }, (_, i) => <tr key={i} className="border-b border-line">{selection && <td />}{columns.map((c) => <td key={c.key} className={cx("px-3 py-3.5 first:pl-5", c.from && FROM[c.from])}><Skeleton className="h-3.5" /></td>)}</tr>)}
          </tbody>
        </table>
      </div>
      {rows?.length === 0 && empty}
      {q.data && q.data.total > 0 && <Pager total={q.data.total} page={q.data.page} size={q.data.page_size} onPage={(p) => url.set({ page: p > 1 ? String(p) : undefined })} />}
    </>
  );
}

export function Pager({ total, page, size, onPage }: { total: number; page: number; size: number; onPage: (p: number) => void }) {
  const last = Math.max(1, Math.ceil(total / size));
  return (
    <nav aria-label="Pages" className="flex items-center justify-between gap-4 border-t border-line px-5 py-3 text-meta text-muted">
      <span className="num">{count(Math.min(total, (page - 1) * size + 1))}–{count(Math.min(total, page * size))} of {count(total)}</span>
      <span className="flex items-center gap-1">
        <Button variant="ghost" size="icon" aria-label="Previous page" disabled={page <= 1} onClick={() => onPage(page - 1)}><ChevronLeft className="size-4" /></Button>
        <span className="num px-1">Page {page} of {last}</span>
        <Button variant="ghost" size="icon" aria-label="Next page" disabled={page >= last} onClick={() => onPage(page + 1)}><ChevronRight className="size-4" /></Button>
      </span>
    </nav>
  );
}

export const FilterBar = ({ children }: { children: ReactNode }) => <div className="flex flex-wrap items-center gap-2 px-5 py-4">{children}</div>;

export function SearchBox({ url, placeholder }: { url: UrlState; placeholder: string }) {
  const applied = url.get("q");
  const [value, setValue] = useState(applied);
  const setUrl = useRef(url.set);
  setUrl.current = url.set;
  useEffect(() => setValue(applied), [applied]);
  useEffect(() => {
    if (value === applied) return;
    const t = setTimeout(() => setUrl.current({ q: value.trim() }), 300);
    return () => clearTimeout(t);
    // Only typing should schedule an update; `applied` changing is handled above.
    // eslint-disable-next-line
  }, [value]);
  return (
    <div className="relative min-w-52 flex-1 sm:max-w-80">
      <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" aria-hidden />
      <Input type="search" aria-label={placeholder} placeholder={placeholder} maxLength={100} value={value} onChange={(e) => setValue(e.target.value)} className="pl-9 [&::-webkit-search-cancel-button]:hidden" />
      {value && <button type="button" aria-label="Clear search" className="absolute top-1/2 right-2.5 -translate-y-1/2 text-muted hover:text-ink" onClick={() => { setValue(""); url.set({ q: undefined }); }}><X className="size-4" /></button>}
    </div>
  );
}
/** Ticks at once; the URL follows a moment later. */
export function FilterCheckbox({ url, name, label }: { url: UrlState; name: string; label: string }) {
  const applied = url.get(name) === "true";
  const [on, setOn] = useState(applied);
  useEffect(() => setOn(applied), [applied]);
  return <label className="flex h-10 cursor-pointer items-center gap-2 px-1"><input type="checkbox" className="size-4" checked={on} onChange={(e) => { setOn(e.target.checked); url.set({ [name]: e.target.checked ? "true" : undefined }); }} />{label}</label>;
}
export function FilterSelect({ url, name, label, options }: { url: UrlState; name: string; label: string; options: { value: string; label: string }[] }) {
  return <Select className="w-auto min-w-36" aria-label={label} placeholder={label} value={url.get(name)} onChange={(e) => url.set({ [name]: e.target.value })} options={options} />;
}
export function ClearFilters({ url, names }: { url: UrlState; names: string[] }) {
  if (!names.some((n) => url.get(n))) return null;
  return <Button variant="ghost" size="sm" onClick={() => url.set(Object.fromEntries(names.map((n) => [n, undefined])))}><X className="size-3.5" aria-hidden />Clear filters</Button>;
}
export function NoResults({ url, names, title, children, action }: { url: UrlState; names: string[]; title: string; children: ReactNode; action?: ReactNode }) {
  const filtered = names.some((n) => url.get(n));
  return filtered
    ? <EmptyState title="Nothing matches these filters" action={<ClearFilters url={url} names={names} />}>Try a wider date range or fewer filters.</EmptyState>
    : <EmptyState title={title} action={action}>{children}</EmptyState>;
}
