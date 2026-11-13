import { isApiError, type ApiErrorCode } from "@/api/client";

const TEXT: Record<ApiErrorCode, string> = {
  UNAUTHORIZED: "Your session is not valid. Sign in again.",
  FORBIDDEN: "Your role is not allowed to do this.",
  NOT_FOUND: "Not found.",
  VALIDATION: "The request was invalid.",
  AUTHZ_UNAVAILABLE: "Authorization unavailable. Nothing was released.",
  REJECTED: "Rejected by the backend.",
  NETWORK: "Backend unreachable. Check that uvicorn is running.",
  UNKNOWN: "Unexpected error.",
};

export function errorText(error: unknown): { title: string; detail: string | null; code: string } {
  if (isApiError(error)) {
    const title = TEXT[error.code];
    return { title, detail: error.message !== title ? error.message : null, code: error.code };
  }
  return { title: TEXT.UNKNOWN, detail: error instanceof Error ? error.message : null, code: "UNKNOWN" };
}
