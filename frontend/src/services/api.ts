import axios, { AxiosError, InternalAxiosRequestConfig } from "axios";

export const API_BASE_URL: string = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000/api/v1";
const TIMEOUT = Number(import.meta.env.VITE_API_TIMEOUT_MS ?? 15000);

/**
 * Token handling: the short-lived access token lives only in memory. The refresh token is kept in
 * sessionStorage (cleared when the tab closes). The backend returns tokens in JSON, so httpOnly cookies
 * are not available; the trade-off is documented in the README. Passwords are never stored.
 */
const REFRESH_KEY = "df_refresh";
let accessToken: string | null = null;
export const tokenStore = {
  access: () => accessToken,
  refresh: () => sessionStorage.getItem(REFRESH_KEY),
  set(access: string, refresh: string) { accessToken = access; sessionStorage.setItem(REFRESH_KEY, refresh); },
  clear() { accessToken = null; sessionStorage.removeItem(REFRESH_KEY); },
};

export class ApiError extends Error {
  constructor(public status: number, message: string, public details?: { field: string; message: string }[]) { super(message); }
}

export function toApiError(err: unknown): ApiError {
  if (err instanceof ApiError) return err;
  const e = err as AxiosError<{ error?: { message?: string; details?: { field: string; message: string }[] } }>;
  if (e.response) {
    const body = e.response.data?.error;
    const detail = body?.details?.map((d) => `${d.field}: ${d.message}`).join("; ");
    return new ApiError(e.response.status, detail || body?.message || `Request failed (${e.response.status})`, body?.details);
  }
  if (e.code === "ECONNABORTED") return new ApiError(0, "The request timed out. Please try again.");
  return new ApiError(0, "Cannot reach the DeployFlow API. Check that the backend is running.");
}

export const api = axios.create({ baseURL: API_BASE_URL, timeout: TIMEOUT });
const bare = axios.create({ baseURL: API_BASE_URL, timeout: TIMEOUT }); // no interceptors: used for refresh

api.interceptors.request.use((cfg: InternalAxiosRequestConfig) => {
  if (accessToken) cfg.headers.Authorization = `Bearer ${accessToken}`;
  return cfg;
});

let refreshing: Promise<string> | null = null;
export function refreshAccessToken(): Promise<string> {
  const rt = tokenStore.refresh();
  if (!rt) return Promise.reject(new ApiError(401, "Not signed in"));
  refreshing ??= bare.post("/auth/refresh", { refresh_token: rt })
    .then((r) => { tokenStore.set(r.data.access_token, r.data.refresh_token); return r.data.access_token as string; })
    .finally(() => { refreshing = null; });
  return refreshing;
}

api.interceptors.response.use(undefined, async (error: AxiosError) => {
  const cfg = error.config as (InternalAxiosRequestConfig & { _retried?: boolean }) | undefined;
  const isAuthCall = cfg?.url?.startsWith("/auth/login") || cfg?.url?.startsWith("/auth/refresh");
  if (error.response?.status === 401 && cfg && !cfg._retried && !isAuthCall && tokenStore.refresh()) {
    cfg._retried = true;
    try {
      const token = await refreshAccessToken();
      cfg.headers.Authorization = `Bearer ${token}`;
      return api(cfg);
    } catch {
      tokenStore.clear();
      window.dispatchEvent(new Event("df:logout"));
    }
  }
  return Promise.reject(toApiError(error));
});
