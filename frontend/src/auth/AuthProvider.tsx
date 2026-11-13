import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { setSessionToken, setUnauthorizedHandler } from "@/api/client";
import { getMe } from "@/api/endpoints";
import { keys } from "@/api/queries";
import type { Subject } from "@/api/types";
import { AuthContext, type AuthState } from "./useAuth";

const TOKEN_KEY = "authz.token";
const SUBJECT_KEY = "authz.subject";

function readSubject(): Subject | null {
  const raw = sessionStorage.getItem(SUBJECT_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as Subject;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [token, setToken] = useState<string | null>(() => {
    const t = sessionStorage.getItem(TOKEN_KEY);
    setSessionToken(t);
    return t;
  });
  const [subject, setSubject] = useState<Subject | null>(readSubject);

  const signOut = useCallback(() => {
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(SUBJECT_KEY);
    setSessionToken(null);
    setToken(null);
    setSubject(null);
    qc.removeQueries({ queryKey: keys.me });
  }, [qc]);

  const signIn = useCallback(async (t: string) => {
    const me = await getMe(t);
    sessionStorage.setItem(TOKEN_KEY, t);
    sessionStorage.setItem(SUBJECT_KEY, JSON.stringify(me));
    setSessionToken(t);
    setToken(t);
    setSubject(me);
    qc.setQueryData(keys.me, me);
    return me;
  }, [qc]);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      signOut();
      toast.warning("Session expired. Sign in again.");
      navigate("/signin", { replace: true });
    });
  }, [navigate, signOut]);

  const value = useMemo<AuthState>(() => ({ token, subject, signIn, signOut }), [token, subject, signIn, signOut]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
