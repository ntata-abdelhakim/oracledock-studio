import { Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, PublicOnly, RequireAuth } from "./lib/auth";
import { Layout } from "./components/Layout";
import { Login } from "./pages/Login";
import { Overview } from "./pages/Overview";
import { Schema } from "./pages/Schema";
import { DataBrowser } from "./pages/DataBrowser";
import { Workbench } from "./pages/Workbench";
import { Operations } from "./pages/Operations";
import { Audit } from "./pages/Audit";
import { Backups } from "./pages/Backups";
import { Tests } from "./pages/Tests";
import { Logs } from "./pages/Logs";
import { Observability } from "./pages/Observability";
import { SettingsPage } from "./pages/Settings";

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route
          path="/login"
          element={
            <PublicOnly>
              <Login />
            </PublicOnly>
          }
        />
        <Route element={<RequireAuth />}>
          <Route element={<Layout />}>
            <Route index element={<Overview />} />
            <Route path="observability" element={<Observability />} />
            <Route path="schema" element={<Schema />} />
            <Route path="data" element={<DataBrowser />} />
            <Route path="sql" element={<Workbench />} />
            <Route path="operations" element={<Operations />} />
            <Route path="audit" element={<Audit />} />
            <Route path="backups" element={<Backups />} />
            <Route path="tests" element={<Tests />} />
            <Route path="logs" element={<Logs />} />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Route>
      </Routes>
    </AuthProvider>
  );
}
