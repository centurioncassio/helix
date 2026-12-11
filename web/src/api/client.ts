import { newKey } from "../lib/ids";
import type {
  DocumentKind,
  DocumentOut,
  PayableOut,
  PayableState,
  Problem,
  SummaryOut,
  UploadOut,
} from "./types";

const PREFIX = "/api/v1";

/** The API refused the call; `problem` is its RFC 9457 body when it sent one. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string | undefined;
  readonly retryAfter: number | undefined;

  constructor(status: number, problem: Partial<Problem> | undefined, retryAfter?: number) {
    super(problem?.detail ?? problem?.title ?? `Falha ${String(status)}`);
    this.status = status;
    this.code = problem?.code ?? undefined;
    this.retryAfter = retryAfter;
  }
}

async function failure(response: Response): Promise<ApiError> {
  let problem: Partial<Problem> | undefined;
  try {
    problem = (await response.json()) as Partial<Problem>;
  } catch {
    problem = undefined;
  }
  const retry = Number(response.headers.get("Retry-After"));
  return new ApiError(response.status, problem, Number.isFinite(retry) && retry > 0 ? retry : undefined);
}

async function call<T>(
  userId: string,
  method: string,
  path: string,
  options: { json?: unknown; body?: FormData } = {},
): Promise<T> {
  const headers: Record<string, string> = userId ? { "X-Helix-User": userId } : {};
  if (method !== "GET") headers["Idempotency-Key"] = newKey();
  const init: RequestInit = { method, headers };
  if (options.json !== undefined) {
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(options.json);
  } else if (options.body) {
    init.body = options.body;
  }
  const response = await fetch(`${PREFIX}${path}`, init);
  if (!response.ok) throw await failure(response);
  return (await response.json()) as T;
}

export interface Api {
  summary: () => Promise<SummaryOut>;
  exceptions: () => Promise<DocumentOut[]>;
  payables: (state?: PayableState) => Promise<PayableOut[]>;
  correct: (id: string, fields: Record<string, unknown>) => Promise<DocumentOut>;
  reject: (id: string, reason: string) => Promise<DocumentOut>;
  approve: (id: string) => Promise<PayableOut>;
  refuse: (id: string, reason: string) => Promise<PayableOut>;
  sendToErp: (id: string) => Promise<PayableOut>;
  upload: (file: File, kind: DocumentKind) => Promise<UploadOut>;
}

export function makeApi(userId: string): Api {
  return {
    summary: () => call(userId, "GET", "/summary"),
    exceptions: () => call(userId, "GET", "/exceptions"),
    payables: (state) => call(userId, "GET", state ? `/payables?state=${state}` : "/payables"),
    correct: (id, fields) =>
      call(userId, "POST", `/documents/${id}/correct`, { json: { fields } }),
    reject: (id, reason) => call(userId, "POST", `/documents/${id}/reject`, { json: { reason } }),
    approve: (id) => call(userId, "POST", `/payables/${id}/approve`),
    refuse: (id, reason) => call(userId, "POST", `/payables/${id}/refuse`, { json: { reason } }),
    sendToErp: (id) => call(userId, "POST", `/erp-sim/payables/${id}`),
    upload: (file, kind) => {
      const body = new FormData();
      body.append("file", file);
      body.append("kind", kind);
      return call(userId, "POST", "/documents", { body });
    },
  };
}

export const fileUrl = (documentId: string): string => `${PREFIX}/documents/${documentId}/file`;
export const CSV_URL = `${PREFIX}/exports/payables.csv`;
