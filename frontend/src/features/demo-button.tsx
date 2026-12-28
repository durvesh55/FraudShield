import { type ComponentProps, useState } from "react";
import { useNavigate } from "react-router";
import { useAuth } from "@/app/auth";
import { errorText } from "@/features/access-layout";
import { Button } from "@/ui/primitives";

/** Opens the shared, view-only demo. Show it only when /auth/options says there is one. */
export function DemoButton({ onError, ...p }: { onError: (message: string | null) => void } & Omit<ComponentProps<typeof Button>, "onClick" | "loading" | "onError">) {
  const { enterDemo } = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const enter = async () => {
    setBusy(true); onError(null);
    try { await enterDemo(); void navigate("/dashboard"); } catch (e) { onError(errorText(e)); setBusy(false); }
  };
  return <Button {...p} loading={busy} onClick={() => void enter()}>Explore the demo</Button>;
}
