import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from "react";
import {
  ApiError, type Analytics, type DemoGrant, type DemoInfo, type DemoStatus, demoStorageKey, type EnvironmentData,
  loadEnvironments, type ProviderStatus, recovery, request, type Summary, storedDemoGrant,
} from "./api";

export function useResource<T>(
  load: ((signal: AbortSignal) => Promise<T>) | undefined, interval = 0,
) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(!!load);
  const [revision, setRevision] = useState(0);
  const refresh = useCallback(() => setRevision((previous) => previous + 1), []);
  useEffect(() => {
    if (!load) return;
    const controller = new AbortController();
    let pending = false;
    async function update() {
      if (pending || !load) return;
      pending = true;
      try {
        const result = await load(controller.signal);
        if (!controller.signal.aborted) {
          setData(result);
          setError("");
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          setError(error instanceof Error ? error.message : "Request failed.");
        }
      } finally {
        pending = false;
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    void update();
    const timer = interval ? window.setInterval(() => { if (!document.hidden) void update(); }, interval) : undefined;
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [load, interval, revision]);
  return { data, error, loading: !!load && loading, refresh };
}

type RecoveryData = { runs: Summary[]; analytics: Analytics; provider: boolean; providerIssue: ProviderStatus["issue"] };
type Console = {
  token: string;
  setToken: (value: string) => void;
  startDemo: (accessCode: string) => Promise<void>;
  demoInfo: ReturnType<typeof useResource<DemoInfo>>;
  demoStatus: DemoStatus | null;
  demoExpired: boolean;
  connect: () => void;
  publicData: ReturnType<typeof useResource<EnvironmentData[]>>;
  secured: ReturnType<typeof useResource<RecoveryData>>;
  online: boolean;
  refresh: () => void;
};
const Context = createContext<Console | null>(null);

export function useConsole() {
  const context = useContext(Context);
  if (!context) throw new Error("Console provider is missing.");
  return context;
}

export function ConsoleProvider({ children, onConnect }: { children: ReactNode; onConnect: () => void }) {
  const [operatorToken, setTokenState] = useState(() => sessionStorage.getItem("ghostprocess.operator") ?? "");
  const [demoGrant, setDemoGrant] = useState(storedDemoGrant);
  const [demoExpired, setDemoExpired] = useState(false);
  const fetchDemo = useCallback((signal: AbortSignal) => request<DemoInfo>("/demo", { signal }), []);
  const demoInfo = useResource(fetchDemo, 30_000);
  const publicDemo = demoInfo.data?.public_demo;
  const token = publicDemo === true ? demoGrant?.token ?? "" : publicDemo === false ? operatorToken : "";
  const setToken = useCallback((value: string) => {
    if (value) sessionStorage.setItem("ghostprocess.operator", value);
    else sessionStorage.removeItem("ghostprocess.operator");
    setTokenState(value);
  }, []);
  const startDemo = useCallback(async (accessCode: string) => {
    const grant = await request<DemoGrant>("/demo/sessions", { body: { access_code: accessCode } });
    sessionStorage.setItem(demoStorageKey, JSON.stringify(grant));
    setDemoGrant(grant);
    setDemoExpired(false);
  }, []);
  const expire = useCallback(() => {
    sessionStorage.removeItem(demoStorageKey);
    setDemoGrant(null);
    setDemoExpired(true);
  }, []);
  const fetchDemoStatus = useCallback(async (signal: AbortSignal) => {
    try {
      const status = await request<DemoStatus>("/demo/sessions/current", { token, signal });
      return { status, token };
    } catch (error) {
      if (!signal.aborted && error instanceof ApiError && error.status === 401 && storedDemoGrant()?.token === token) expire();
      throw error;
    }
  }, [expire, token]);
  const session = useResource(publicDemo && token ? fetchDemoStatus : undefined, 15_000);
  useEffect(() => {
    if (!publicDemo || !demoGrant) return;
    const timer = window.setTimeout(expire, Math.max(0, Date.parse(demoGrant.expires_at) - Date.now()));
    return () => window.clearTimeout(timer);
  }, [publicDemo, demoGrant, expire]);
  const loadSecured = useCallback(async (signal: AbortSignal) => {
    const [runs, analytics, provider] = await Promise.all([
      request<Summary[]>(recovery, { token, signal }),
      request<Analytics>(recovery + "/analytics", { token, signal }),
      request<ProviderStatus>(recovery + "/provider", { token, signal }),
    ]);
    return { runs, analytics, provider: provider.configured, providerIssue: provider.issue, token };
  }, [token]);
  const publicKey = publicDemo ? token : "";
  const loadPublic = useCallback(async (signal: AbortSignal) => ({
    data: await loadEnvironments(signal), key: publicKey,
  }), [publicKey]);
  const result = useResource(publicDemo === false || (publicDemo && token) ? loadPublic : undefined, publicDemo ? 24_000 : 12_000);
  const publicData = { ...result, data: result.data?.key === publicKey ? result.data?.data : undefined };
  const securedData = useResource(token ? loadSecured : undefined, publicDemo ? 18_000 : 8_000);
  const secured = { ...securedData, data: token && securedData.data?.token === token ? securedData.data : undefined };
  const loadHealth = useCallback((signal: AbortSignal) => request<{ status: string }>("/health", { signal }), []);
  const health = useResource(loadHealth, 12_000);
  const refresh = useCallback(() => {
    publicData.refresh();
    securedData.refresh();
    health.refresh();
    session.refresh();
  }, [publicData.refresh, securedData.refresh, health.refresh, session.refresh]);
  return <Context.Provider value={{
    token, setToken, publicData, secured, refresh, connect: onConnect, startDemo, demoInfo, demoExpired,
    demoStatus: publicDemo ? (session.data?.token === token ? session.data.status : demoGrant) : null,
    online: health.data?.status === "ok" && !health.error,
  }}>{children}</Context.Provider>;
}
