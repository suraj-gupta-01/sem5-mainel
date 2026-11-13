import { useEffect, type ReactNode } from "react";
import { Navigate } from "react-router-dom";
import { toast } from "sonner";
import { useDevMode } from "@/api/queries";
import { SkeletonRows } from "@/components/ui/skeleton";
import { useAuth } from "./useAuth";

function Redirect({ message }: { message: string }) {
  useEffect(() => {
    toast.warning(message, { id: "route-guard" });
  }, [message]);
  return <Navigate to="/ask" replace />;
}

/** Route guard by role and dev availability (FRONTEND_BUILD_PROMPT.md §4). */
export function RequireRole({ roles, dev = false, children }: { roles?: readonly string[]; dev?: boolean; children: ReactNode }) {
  const { subject } = useAuth();
  const devMode = useDevMode();
  if (!subject) return <Navigate to="/signin" replace />;
  if (dev && devMode === "unknown") return <SkeletonRows rows={6} />;
  if (dev && devMode === "off") return <Redirect message="Research pages need the dev backend." />;
  if (roles && !roles.includes(subject.role)) return <Redirect message="Your role cannot open that page." />;
  return <>{children}</>;
}
