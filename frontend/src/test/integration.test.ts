// Optional: runs the REAL frontend service layer against a live backend.
//   INTEGRATION_API=http://localhost:8000/api/v1 npx vitest run src/test/integration.test.ts
// The backend's FRONTEND_URL must be http://localhost:3000 (jsdom's origin) for CORS.
import { describe, expect, it } from "vitest";
import { api, tokenStore } from "../services/api";
import { authApi, dashboardApi, deploymentsApi, logsApi, monitoringApi, notificationsApi, projectsApi, securityApi, settingsApi } from "../services/endpoints";

const live = !!import.meta.env.VITE_API_BASE_URL && import.meta.env.VITE_INTEGRATION === "1";
const zip = () => { // minimal valid ZIP containing requirements.txt + main.py, built without extra deps
  const enc = new TextEncoder();
  const files: [string, string][] = [["requirements.txt", "fastapi\n"], ["main.py", "from fastapi import FastAPI\napp = FastAPI()\n"]];
  const crcT = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
  const crc = (b: Uint8Array) => { let c = 0xffffffff; for (const x of b) c = crcT[(c ^ x) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
  const parts: Uint8Array[] = [], central: Uint8Array[] = []; let off = 0;
  for (const [name, text] of files) {
    const n = enc.encode(name), d = enc.encode(text), c = crc(d);
    const lh = new DataView(new ArrayBuffer(30)); lh.setUint32(0, 0x04034b50, true); lh.setUint16(4, 20, true); lh.setUint32(14, c, true); lh.setUint32(18, d.length, true); lh.setUint32(22, d.length, true); lh.setUint16(26, n.length, true);
    const ch = new DataView(new ArrayBuffer(46)); ch.setUint32(0, 0x02014b50, true); ch.setUint16(4, 20, true); ch.setUint16(6, 20, true); ch.setUint32(16, c, true); ch.setUint32(20, d.length, true); ch.setUint32(24, d.length, true); ch.setUint16(28, n.length, true); ch.setUint32(42, off, true);
    parts.push(new Uint8Array(lh.buffer), n, d); central.push(new Uint8Array(ch.buffer), n); off += 30 + n.length + d.length;
  }
  const cdSize = central.reduce((s, x) => s + x.length, 0);
  const end = new DataView(new ArrayBuffer(22)); end.setUint32(0, 0x06054b50, true); end.setUint16(8, files.length, true); end.setUint16(10, files.length, true); end.setUint32(12, cdSize, true); end.setUint32(16, off, true);
  return new Blob([...parts, ...central, new Uint8Array(end.buffer)] as BlobPart[], { type: "application/zip" });
};

describe.skipIf(!live)("frontend services against a live backend", () => {
  const email = `it-${Date.now()}@example.com`, pw = "Str0ngPassword1";
  it("full user journey", async () => {
    await authApi.register({ full_name: "Integration User", email, password: pw, confirm_password: pw });
    const t = await authApi.login({ email, password: pw }); tokenStore.set(t.access_token, t.refresh_token);
    expect((await authApi.me()).email).toBe(email);

    // expired/invalid access token -> interceptor refreshes once and retries transparently
    tokenStore.set("garbage", tokenStore.refresh()!);
    expect((await authApi.me()).email).toBe(email);
    expect(tokenStore.access()).not.toBe("garbage");

    const gh = await projectsApi.createGithub({ name: "gh-app", environment: "dev", owner: "octo", repo: "demo", branch: "main" });
    const file = new File([zip()], "src.zip", { type: "application/zip" });
    const up = await projectsApi.uploadZip("zip-app", "prod", file);
    expect(up.analysis.framework).toBe("fastapi"); expect(up.status).toBe("ready");

    const list = await projectsApi.list(); expect(list.total).toBe(2);
    await projectsApi.update(gh.id, { description: "edited", environment: "prod" });
    await projectsApi.setEnv(up.project_id, "SECRET_KEY", "hunter2");
    const env = await projectsApi.env(up.project_id);
    expect(env.variables[0].name).toBe("SECRET_KEY"); expect(JSON.stringify(env)).not.toContain("hunter2");

    const dep = await deploymentsApi.create(up.project_id);
    expect(dep.status).toBe("queued"); expect(dep.stages).toHaveLength(12);
    expect((await deploymentsApi.get(dep.id)).stages.every((s) => s.status === "pending")).toBe(true);
    expect(await deploymentsApi.logs(dep.id)).toEqual([]);
    await expect(deploymentsApi.rollback(dep.id)).rejects.toMatchObject({ status: 501 });

    const sum = await dashboardApi.summary();
    expect(sum.applications.total).toBe(2); expect(sum.deployments.total).toBe(1);
    expect(sum.cpu_percent).toBeNull(); expect(sum.uptime_percent_24h).toBeNull();

    const ep = await monitoringApi.addEndpoint(up.project_id, { method: "GET", path: "/health", interval_seconds: 60, enabled: true });
    await expect(monitoringApi.addEndpoint(up.project_id, { method: "DELETE", path: "/x", interval_seconds: 60, enabled: true })).rejects.toMatchObject({ status: 422 });
    expect((await monitoringApi.endpoints(up.project_id))).toHaveLength(1);
    expect((await monitoringApi.health(up.project_id, 24)).uptime_percent).toBeNull();
    expect((await monitoringApi.metrics(up.project_id, 24)).series.cpu_percent).toEqual([]);
    expect((await monitoringApi.checks(up.project_id, ep.id, 24)).checks).toEqual([]);
    await monitoringApi.deleteEndpoint(up.project_id, ep.id);

    expect((await logsApi.list({ source: "build" })).total).toBe(0);
    expect((await logsApi.system({})).total).toBeGreaterThan(0);
    expect((await securityApi.list({})).total).toBe(0);
    expect((await notificationsApi.list()).total).toBe(0);
    expect((await settingsApi.github()).install_flow_implemented).toBe(false);
    expect((await settingsApi.prefs()).cpu_threshold_percent).toBe(85);

    // isolation: a second user sees nothing of the first
    const other = `it2-${Date.now()}@example.com`;
    await authApi.register({ full_name: "Other User", email: other, password: pw, confirm_password: pw });
    const t2 = await authApi.login({ email: other, password: pw }); tokenStore.set(t2.access_token, t2.refresh_token);
    expect((await projectsApi.list()).total).toBe(0);
    await expect(projectsApi.get(up.project_id)).rejects.toMatchObject({ status: 404 });
    await expect(deploymentsApi.get(dep.id)).rejects.toMatchObject({ status: 404 });

    await authApi.logout(tokenStore.refresh()!);
    await expect(api.post("/auth/refresh", { refresh_token: t2.refresh_token })).rejects.toMatchObject({ status: 401 });
  }, 60000);
});
