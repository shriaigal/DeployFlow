// Optional: renders EVERY authenticated route against a live backend with real data (VITE_INTEGRATION=1).
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import { AuthProvider } from "../context/AuthContext";
import { ThemeProvider } from "../context/ThemeContext";
import { ToastProvider } from "../context/ToastContext";
import { tokenStore } from "../services/api";
import { authApi, deploymentsApi, projectsApi } from "../services/endpoints";

const live = import.meta.env.VITE_INTEGRATION === "1";

describe.skipIf(!live)("every page renders with live data", () => {
  it("renders all routes without crashing or showing error states", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const email = `pg-${Date.now()}@example.com`, pw = "Str0ngPassword1";
    await authApi.register({ full_name: "Page Tester", email, password: pw, confirm_password: pw });
    const t = await authApi.login({ email, password: pw }); tokenStore.set(t.access_token, t.refresh_token);
    const p = await projectsApi.createGithub({ name: "page-app", environment: "dev", owner: "o", repo: "r", branch: "main" });
    const dep = await deploymentsApi.create(p.id);

    const routes: [string, RegExp][] = [
      ["/", /Dashboard/], ["/applications", /Applications/], ["/applications/new", /Create application/], [`/applications/${p.id}`, /page-app/],
      [`/applications/${p.id}/edit`, /Edit application/], ["/deployments", /Deployments/], [`/deployments/${dep.id}`, /Deployment v1/],
      ["/monitoring", /Monitoring/], ["/api-health", /API health/], ["/logs", /Logs/], ["/security", /Security reports/],
      ["/notifications", /Notifications/], ["/settings", /Settings/],
    ];
    for (const [path, heading] of routes) {
      const { unmount } = render(<MemoryRouter initialEntries={[path]}><ThemeProvider><ToastProvider><AuthProvider><App /></AuthProvider></ToastProvider></ThemeProvider></MemoryRouter>);
      expect(await screen.findByRole("heading", { level: 1, name: heading }, { timeout: 8000 }), path).toBeInTheDocument();
      await waitFor(() => expect(document.querySelector("[aria-label='Loading']"), `${path} still loading`).toBeNull(), { timeout: 8000 });
      expect(screen.queryByText("Something went wrong"), `${path} error state`).not.toBeInTheDocument();
      unmount();
    }
  }, 120000);
});
