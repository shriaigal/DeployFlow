import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../context/AuthContext";
import { ToastProvider } from "../context/ToastContext";
import ProtectedRoute from "../routes/ProtectedRoute";
import LoginPage from "../pages/auth/LoginPage";
import StatCard from "../components/dashboard/StatCard";
import MetricChart from "../components/monitoring/MetricChart";
import { ApiError, toApiError, tokenStore } from "../services/api";
import { authApi } from "../services/endpoints";

const wrap = (ui: React.ReactNode, route = "/") => render(
  <MemoryRouter initialEntries={[route]}><ToastProvider><AuthProvider>{ui}</AuthProvider></ToastProvider></MemoryRouter>);

beforeEach(() => { tokenStore.clear(); vi.restoreAllMocks(); });

describe("routing & auth", () => {
  it("redirects unauthenticated users from protected routes to /login", async () => {
    wrap(<Routes><Route path="/login" element={<div>login screen</div>} /><Route element={<ProtectedRoute />}><Route path="/" element={<div>secret</div>} /></Route></Routes>);
    expect(await screen.findByText("login screen")).toBeInTheDocument();
    expect(screen.queryByText("secret")).not.toBeInTheDocument();
  });

  it("shows the backend's error message when login fails", async () => {
    vi.spyOn(authApi, "login").mockRejectedValue(new ApiError(401, "Invalid email or password"));
    wrap(<Routes><Route path="/login" element={<LoginPage />} /></Routes>, "/login");
    await userEvent.type(await screen.findByLabelText("Email"), "a@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "wrong-password");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password");
  });

  it("logs in, stores tokens, and loads the user", async () => {
    vi.spyOn(authApi, "login").mockResolvedValue({ access_token: "A", refresh_token: "R", token_type: "bearer" });
    vi.spyOn(authApi, "me").mockResolvedValue({ id: "1", email: "a@example.com", full_name: "Al", role: "user" });
    wrap(<Routes><Route path="/login" element={<LoginPage />} /><Route path="/" element={<div>home</div>} /></Routes>, "/login");
    await userEvent.type(await screen.findByLabelText("Email"), "a@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "Str0ngPassword1");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(screen.getByText("home")).toBeInTheDocument());
    expect(tokenStore.access()).toBe("A");
    expect(JSON.stringify({ ...sessionStorage })).not.toContain("Str0ngPassword1"); // passwords never stored
  });
});

describe("honest data display", () => {
  it("StatCard shows N/A with a reason instead of a fake number", () => {
    render(<StatCard label="CPU usage" icon={null} unavailable="No metrics collected yet" />);
    expect(screen.getByText("N/A")).toBeInTheDocument();
    expect(screen.getByText("No metrics collected yet")).toBeInTheDocument();
  });
  it("MetricChart shows an empty state when there is no series", () => {
    render(<MetricChart title="CPU usage" data={[]} emptyHint="collector missing" />);
    expect(screen.getByText("No data")).toBeInTheDocument();
    expect(screen.getByText("collector missing")).toBeInTheDocument();
  });
});

describe("error normalisation", () => {
  it("maps backend validation errors to readable text", () => {
    const e = toApiError({ response: { status: 422, data: { error: { message: "Validation failed", details: [{ field: "password", message: "too short" }] } } } });
    expect(e.status).toBe(422); expect(e.message).toBe("password: too short");
  });
  it("reports an unreachable API clearly", () => {
    expect(toApiError({ code: "ERR_NETWORK" }).message).toMatch(/Cannot reach/);
  });
});
