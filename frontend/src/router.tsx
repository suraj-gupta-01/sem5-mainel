import { Navigate, Route, Routes } from "react-router-dom";
import { RequireRole } from "./auth/RequireRole";
import { useAuth } from "./auth/useAuth";
import { AppShell } from "./layout/AppShell";
import { Ask } from "./pages/Ask";
import { AttackLab } from "./pages/AttackLab";
import { Audit } from "./pages/Audit";
import { Integrity } from "./pages/Integrity";
import { Policies } from "./pages/Policies";
import { Evaluation } from "./pages/Evaluation";
import { Landing } from "./pages/Landing";
import { AsPersona, SignIn } from "./pages/SignIn";
import { System } from "./pages/System";

const ADMIN_ROLES = ["admin", "platform_admin"] as const;
const PLATFORM_ROLES = ["platform_admin"] as const;

export function AppRoutes() {
  const { subject } = useAuth();
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/signin" element={<SignIn />} />
      <Route path="/as/:userId" element={<AsPersona />} />
      <Route element={subject ? <AppShell /> : <Navigate to="/signin" replace />}>
        <Route path="/ask" element={<RequireRole><Ask /></RequireRole>} />
        <Route path="/evaluation" element={<RequireRole><Evaluation /></RequireRole>} />
        <Route path="/lab" element={<RequireRole dev><AttackLab /></RequireRole>} />
        <Route path="/policies" element={<RequireRole roles={ADMIN_ROLES}><Policies /></RequireRole>} />
        <Route path="/integrity" element={<RequireRole roles={PLATFORM_ROLES}><Integrity /></RequireRole>} />
        <Route path="/audit" element={<RequireRole dev><Audit /></RequireRole>} />
        <Route path="/system" element={<RequireRole dev><System /></RequireRole>} />
      </Route>
      <Route path="*" element={<Navigate to={subject ? "/ask" : "/"} replace />} />
    </Routes>
  );
}
