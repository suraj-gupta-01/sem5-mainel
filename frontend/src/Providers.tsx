import { QueryClientProvider, type QueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { AuthProvider } from "./auth/AuthProvider";
import { TooltipProvider } from "./components/ui/tooltip";
import { LabSessionProvider } from "./lab/Scoreboard";
import { PresenterProvider } from "./layout/PresenterMode";

/** All app providers. Must render inside a Router (AuthProvider navigates on 401). */
export function Providers({ client, children }: { client: QueryClient; children: ReactNode }) {
  return (
    <QueryClientProvider client={client}>
      <PresenterProvider>
        <TooltipProvider>
          <AuthProvider>
            <LabSessionProvider>{children}</LabSessionProvider>
          </AuthProvider>
        </TooltipProvider>
      </PresenterProvider>
    </QueryClientProvider>
  );
}

