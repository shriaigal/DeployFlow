import { Navigate, Route, Routes } from "react-router-dom";
import ProtectedRoute from "./routes/ProtectedRoute";
import AppLayout from "./components/layout/AppLayout";
import LoginPage from "./pages/auth/LoginPage";
import RegisterPage from "./pages/auth/RegisterPage";
import ForgotPasswordPage from "./pages/auth/ForgotPasswordPage";
import ResetPasswordPage from "./pages/auth/ResetPasswordPage";
import DashboardPage from "./pages/dashboard/DashboardPage";
import ApplicationsPage from "./pages/applications/ApplicationsPage";
import CreateApplicationPage from "./pages/applications/CreateApplicationPage";
import ApplicationDetailsPage from "./pages/applications/ApplicationDetailsPage";
import EditApplicationPage from "./pages/applications/EditApplicationPage";
import DeploymentsPage from "./pages/deployments/DeploymentsPage";
import DeploymentDetailsPage from "./pages/deployments/DeploymentDetailsPage";
import MonitoringPage from "./pages/monitoring/MonitoringPage";
import ApiHealthPage from "./pages/monitoring/ApiHealthPage";
import LogsPage from "./pages/logs/LogsPage";
import SecurityPage from "./pages/security/SecurityPage";
import SecurityReportPage from "./pages/security/SecurityReportPage";
import NotificationsPage from "./pages/notifications/NotificationsPage";
import SettingsPage from "./pages/settings/SettingsPage";
import DevelopmentPage from "./pages/development/DevelopmentPage";

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route element={<ProtectedRoute />}>
        <Route element={<AppLayout />}>
          <Route index element={<DashboardPage />} />
          <Route path="applications" element={<ApplicationsPage />} />
          <Route path="applications/new" element={<CreateApplicationPage />} />
          <Route path="applications/:id" element={<ApplicationDetailsPage />} />
          <Route path="applications/:id/edit" element={<EditApplicationPage />} />
          <Route path="development" element={<DevelopmentPage />} />
          <Route path="dev-environment" element={<Navigate to="/development" replace />} />
          <Route path="deployments" element={<DeploymentsPage />} />
          <Route path="deployments/:id" element={<DeploymentDetailsPage />} />
          <Route path="monitoring" element={<MonitoringPage />} />
          <Route path="api-health" element={<ApiHealthPage />} />
          <Route path="logs" element={<LogsPage />} />
          <Route path="security" element={<SecurityPage />} />
          <Route path="security/:id" element={<SecurityReportPage />} />
          <Route path="notifications" element={<NotificationsPage />} />
          <Route path="settings" element={<SettingsPage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
