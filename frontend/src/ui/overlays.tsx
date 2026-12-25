import { CheckCircle2, X, XCircle } from "lucide-react";
import { Dialog as RDialog, DropdownMenu as RMenu, Tabs as RTabs, Toast as RToast } from "radix-ui";
import { createContext, type ReactNode, useCallback, useContext, useMemo, useRef, useState } from "react";
import { ApiError } from "@/lib/api";
import { Button, cx } from "./primitives";

export function Dialog({ open, onOpenChange, title, description, children, wide }: {
  open: boolean; onOpenChange: (o: boolean) => void; title: string; description?: ReactNode; children: ReactNode; wide?: boolean;
}) {
  return (
    <RDialog.Root open={open} onOpenChange={onOpenChange}>
      <RDialog.Portal>
        <RDialog.Overlay className="fixed inset-0 z-40 animate-pop bg-[var(--scrim)] backdrop-blur-[2px]" />
        <RDialog.Content {...(description ? {} : { "aria-describedby": undefined })}
          className={cx("fixed top-1/2 left-1/2 z-50 max-h-[90dvh] w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2 animate-pop overflow-y-auto rounded-card border border-line bg-surface p-6 shadow-lg", wide ? "max-w-2xl" : "max-w-md")}>
          <RDialog.Title className="pr-8 text-section font-semibold">{title}</RDialog.Title>
          {description && <RDialog.Description className="mt-1 text-muted">{description}</RDialog.Description>}
          <div className="mt-5">{children}</div>
          <RDialog.Close asChild><Button variant="ghost" size="icon" aria-label="Close" className="absolute top-4 right-4"><X className="size-4" /></Button></RDialog.Close>
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  );
}
export const DialogActions = ({ children }: { children: ReactNode }) => <div className="mt-6 flex flex-wrap justify-end gap-2">{children}</div>;

export function ConfirmDialog({ open, onOpenChange, title, description, confirm, danger, loading, onConfirm }: {
  open: boolean; onOpenChange: (o: boolean) => void; title: string; description: ReactNode; confirm: string; danger?: boolean; loading?: boolean; onConfirm: () => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={title} description={description}>
      <DialogActions>
        <Button onClick={() => onOpenChange(false)}>Cancel</Button>
        <Button variant={danger ? "danger" : "primary"} loading={loading} onClick={onConfirm}>{confirm}</Button>
      </DialogActions>
    </Dialog>
  );
}

export function Menu({ trigger, children, align = "end", className }: { trigger: ReactNode; children: ReactNode; align?: "start" | "end"; className?: string }) {
  return (
    <RMenu.Root modal={false}>
      <RMenu.Trigger asChild>{trigger}</RMenu.Trigger>
      <RMenu.Portal><RMenu.Content align={align} sideOffset={8} collisionPadding={8} className={cx("glass z-50 max-h-[70dvh] min-w-56 animate-pop overflow-y-auto rounded-card p-1.5", className)}>{children}</RMenu.Content></RMenu.Portal>
    </RMenu.Root>
  );
}
export const MenuItem = ({ children, onSelect, disabled }: { children: ReactNode; onSelect: () => void; disabled?: boolean }) => (
  <RMenu.Item disabled={disabled} onSelect={onSelect} className="flex cursor-pointer items-center gap-2.5 rounded-tag px-2.5 py-2 outline-none data-[disabled]:cursor-default data-[disabled]:opacity-60 data-[highlighted]:bg-ink/8">{children}</RMenu.Item>
);
export const MenuLabel = ({ children }: { children: ReactNode }) => <RMenu.Label className="px-2.5 py-1.5 text-caption text-muted">{children}</RMenu.Label>;
export const MenuSeparator = () => <RMenu.Separator className="my-1.5 h-px bg-[var(--glass-line)]" />;

export function Tabs({ tabs, value, onChange, label }: { tabs: { value: string; label: ReactNode; content: ReactNode }[]; value: string; onChange: (v: string) => void; label: string }) {
  return (
    <RTabs.Root value={value} onValueChange={onChange}>
      <RTabs.List aria-label={label} className="mb-5 flex gap-1 overflow-x-auto border-b border-line">
        {tabs.map((t) => (
          <RTabs.Trigger key={t.value} value={t.value} className="-mb-px shrink-0 border-b-2 border-transparent px-3 py-2.5 font-medium text-muted transition-colors -outline-offset-2 hover:text-ink data-[state=active]:border-accent data-[state=active]:text-ink">{t.label}</RTabs.Trigger>
        ))}
      </RTabs.List>
      {tabs.map((t) => <RTabs.Content key={t.value} value={t.value} className="rounded-tag outline-offset-4">{t.content}</RTabs.Content>)}
    </RTabs.Root>
  );
}

/* ---- Toasts ---- */
interface ToastItem { id: number; kind: "success" | "error"; title: string; body?: string }
interface ToastApi { success: (title: string, body?: string) => void; error: (e: unknown, title?: string) => void }
const ToastContext = createContext<ToastApi>({ success: () => {}, error: () => {} });
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const next = useRef(0);
  const push = useCallback((t: Omit<ToastItem, "id">) => setItems((x) => [...x.slice(-3), { ...t, id: ++next.current }]), []);
  const value = useMemo<ToastApi>(() => ({
    success: (title, body) => push({ kind: "success", title, body }),
    error: (e, title = "That did not work") => push({ kind: "error", title, body: e instanceof ApiError || e instanceof Error ? e.message : String(e) }),
  }), [push]);
  return (
    <ToastContext value={value}>
      <RToast.Provider duration={5000} swipeDirection="right">
        {children}
        {items.map((t) => (
          <RToast.Root key={t.id} type={t.kind === "error" ? "foreground" : "background"} duration={t.kind === "error" ? 8000 : 4000}
            onOpenChange={(o) => { if (!o) setItems((x) => x.filter((i) => i.id !== t.id)); }} className="glass flex animate-pop items-start gap-3 rounded-card p-3.5">
            {t.kind === "success" ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success-text" aria-hidden /> : <XCircle className="mt-0.5 size-4 shrink-0 text-critical-text" aria-hidden />}
            <div className="min-w-0 flex-1"><RToast.Title className="font-medium">{t.title}</RToast.Title>{t.body && <RToast.Description className="mt-0.5 break-words text-meta text-muted">{t.body}</RToast.Description>}</div>
            <RToast.Close aria-label="Dismiss" className="text-muted hover:text-ink"><X className="size-4" /></RToast.Close>
          </RToast.Root>
        ))}
        <RToast.Viewport className="fixed right-4 bottom-4 z-[60] flex w-[min(24rem,calc(100vw-2rem))] flex-col gap-2 outline-none" />
      </RToast.Provider>
    </ToastContext>
  );
}
