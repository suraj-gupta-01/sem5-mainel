import { createContext, useContext } from "react";
import type { Subject } from "@/api/types";

export interface AuthState {
  token: string | null;
  subject: Subject | null;
  signIn: (token: string) => Promise<Subject>;
  signOut: () => void;
}

export const AuthContext = createContext<AuthState | null>(null);

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

export const isAdminRole = (role: string | undefined): boolean => role === "admin" || role === "platform_admin";
export const isPlatform = (role: string | undefined): boolean => role === "platform_admin";
