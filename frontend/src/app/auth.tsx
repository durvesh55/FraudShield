import { useQueryClient } from "@tanstack/react-query";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, api, hasSession, refreshSession, setAccessToken, setRulesChangedHandler, setSignedOutHandler } from "@/lib/api";
import { setTimezone } from "@/lib/format";
import type { Me, TokenResponse } from "@/lib/types";

type State = { status: "loading" } | { status: "error"; error: unknown } | { status: "out"; expired: boolean } | { status: "in"; me: Me };
interface Auth {
  state: State; me: Me; can: (p: string) => boolean; /** Resolves to a challenge when a two-factor code is still needed. */ login: (email: string, password: string) => Promise<string | null>; loginWithCode: (challenge: string, code: string) => Promise<void>; logout: () => Promise<void>; /** Looks around the shared demo, where the installation offers one. */ enterDemo: () => Promise<void>;
  switchOrg: (id: string) => Promise<void>; adopt: (t: TokenResponse) => void; setMe: (m: Me) => void; retry: () => void;
}
const Ctx = createContext<Auth | null>(null);

export function useAuth(): Auth {
  const a = useContext(Ctx);
  if (!a) throw new Error("useAuth outside AuthProvider");
  return a;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ status: "loading" });
  const client = useQueryClient();
  const channel = useRef<BroadcastChannel | null>(null);

  const setMe = useCallback((me: Me) => { setTimezone(me.organization.timezone); setState({ status: "in", me }); }, []);
  const adopt = useCallback((t: TokenResponse) => { setAccessToken(t.access_token); setMe(t.user); }, [setMe]);
  const signedOut = useCallback((expired: boolean) => { setAccessToken(null); client.clear(); setState({ status: "out", expired }); }, [client]);

  const boot = useCallback(() => {
    if (!hasSession()) { setState({ status: "out", expired: false }); return; }
    setState({ status: "loading" });
    refreshSession().then(adopt, (e) => {
      if (e instanceof ApiError && (e.status === 401 || e.status === 403)) signedOut(false);
      else setState({ status: "error", error: e });
    });
  }, [adopt, signedOut]);

  useEffect(() => {
    setSignedOutHandler(() => signedOut(true));
    setRulesChangedHandler(() => { void api.get<Me>("/auth/me").then(setMe, () => {}); });
    boot();
    // The session cookie is shared by all tabs, so signing out or switching organization must reach them too.
    const c = new BroadcastChannel("fs-auth");
    c.onmessage = () => window.location.reload();
    channel.current = c;
    return () => c.close();
  }, [boot, signedOut, setMe]);

  const value = useMemo<Auth>(() => {
    const me = state.status === "in" ? state.me : (undefined as unknown as Me);
    return {
      state, me, adopt, setMe, retry: boot,
      can: (p) => me?.permissions.includes(p) ?? false,
      login: async (email, password) => {
        const r = await api.post<TokenResponse | { mfa_required: true; challenge: string }>("/auth/login", { email, password });
        if ("challenge" in r) return r.challenge;
        client.clear(); adopt(r);
        return null;
      },
      loginWithCode: async (challenge, code) => { const t = await api.post<TokenResponse>("/auth/login/code", { challenge, code }); client.clear(); adopt(t); },
      enterDemo: async () => { const t = await api.post<TokenResponse>("/auth/demo"); client.clear(); adopt(t); channel.current?.postMessage("in"); },
      logout: async () => { await api.post("/auth/logout"); signedOut(false); channel.current?.postMessage("out"); },
      switchOrg: async (id) => {
        const t = await api.post<TokenResponse>("/auth/switch-org", { organization_id: id });
        client.clear();
        adopt(t);
        channel.current?.postMessage("switch");
      },
    };
  }, [state, adopt, setMe, boot, client, signedOut]);
  return <Ctx value={value}>{children}</Ctx>;
}
