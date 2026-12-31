import type {
  DashboardData,
  DemoResetResponse,
  InvoiceDetail,
  InvoiceListResponse,
  InvoiceStatus,
  ListResponse,
  ProcessResponse,
  PurchaseOrderDetail,
  PurchaseOrderSummary,
  ReviewQueueItem,
  ReviewRequest,
  ReviewResponse,
  RunDetail,
  UploadResponse,
  Vendor,
} from "../types/api";

const rawBase = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim();
export const API_BASE = (rawBase || "http://localhost:8000").replace(/\/+$/, "");

export class ApiError extends Error {
  code: string;
  status: number;
  details: unknown;

  constructor(message: string, options: { code?: string; status?: number; details?: unknown } = {}) {
    super(message);
    this.name = "ApiError";
    this.code = options.code ?? "REQUEST_FAILED";
    this.status = options.status ?? 0;
    this.details = options.details ?? null;
  }
}

export function apiUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) return path;
  return `${API_BASE}${path.startsWith("/") ? path : `/${path}`}`;
}

function extractErrorPayload(payload: unknown, status: number): ApiError {
  if (payload && typeof payload === "object") {
    const record = payload as Record<string, unknown>;
    const nested = record.error;
    if (nested && typeof nested === "object") {
      const error = nested as Record<string, unknown>;
      return new ApiError(
        typeof error.message === "string" ? error.message : "The request could not be completed.",
        {
          code: typeof error.code === "string" ? error.code : "REQUEST_FAILED",
          status,
          details: error.details ?? null,
        },
      );
    }
    if (Array.isArray(record.detail)) {
      const messages = record.detail
        .map((entry) => {
          if (!entry || typeof entry !== "object") return null;
          const item = entry as Record<string, unknown>;
          const location = Array.isArray(item.loc) ? item.loc.slice(1).join(".") : "";
          const message = typeof item.msg === "string" ? item.msg : "Invalid value";
          return location ? `${location}: ${message}` : message;
        })
        .filter(Boolean);
      return new ApiError(messages.join("; ") || "The request was invalid.", {
        code: "VALIDATION_ERROR",
        status,
        details: record.detail,
      });
    }
    if (typeof record.detail === "string") {
      return new ApiError(record.detail, { code: "REQUEST_FAILED", status });
    }
  }
  return new ApiError(
    status >= 500
      ? "The server encountered an error. Please try again."
      : "The request could not be completed.",
    { status },
  );
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(apiUrl(path), {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init.headers ?? {}),
      },
    });
  } catch {
    throw new ApiError(
      "Unable to reach the LedgerFlow API. Check that the backend is running and try again.",
      { code: "NETWORK_ERROR" },
    );
  }

  const contentType = response.headers.get("content-type") ?? "";
  const payload = contentType.includes("application/json")
    ? await response.json().catch(() => null)
    : await response.text().catch(() => "");

  if (!response.ok) {
    throw extractErrorPayload(payload, response.status);
  }
  return payload as T;
}

function queryString(params: Record<string, string | number | null | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === null || value === undefined || value === "") continue;
    search.set(key, String(value));
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : "";
}

export function getDashboard(): Promise<DashboardData> {
  return request<DashboardData>("/api/dashboard");
}

export function getReviewQueue(): Promise<ListResponse<ReviewQueueItem>> {
  return request<ListResponse<ReviewQueueItem>>("/api/review-queue");
}

export function listInvoices(
  params: { status?: InvoiceStatus | null; vendorId?: number; limit?: number; offset?: number } = {},
): Promise<InvoiceListResponse> {
  const query = queryString({
    status: params.status,
    vendor_id: params.vendorId,
    limit: params.limit,
    offset: params.offset,
  });
  return request<InvoiceListResponse>(`/api/invoices${query}`);
}

export function getInvoice(invoiceId: number): Promise<InvoiceDetail> {
  return request<InvoiceDetail>(`/api/invoices/${invoiceId}`);
}

export async function uploadInvoice(file: File): Promise<UploadResponse> {
  const body = new FormData();
  body.append("file", file, file.name);
  return request<UploadResponse>("/api/invoices/upload", {
    method: "POST",
    body,
  });
}

export function processInvoice(invoiceId: number): Promise<ProcessResponse> {
  return request<ProcessResponse>(`/api/invoices/${invoiceId}/process`, {
    method: "POST",
  });
}

export function getRun(runId: number): Promise<RunDetail> {
  return request<RunDetail>(`/api/runs/${runId}`);
}

export function runEventsUrl(runId: number): string {
  return apiUrl(`/api/runs/${runId}/events`);
}

export function submitReview(invoiceId: number, payload: ReviewRequest): Promise<ReviewResponse> {
  return request<ReviewResponse>(`/api/invoices/${invoiceId}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function listPurchaseOrders(): Promise<ListResponse<PurchaseOrderSummary>> {
  return request<ListResponse<PurchaseOrderSummary>>("/api/purchase-orders");
}

export function getPurchaseOrder(poId: number): Promise<PurchaseOrderDetail> {
  return request<PurchaseOrderDetail>(`/api/purchase-orders/${poId}`);
}

export function listVendors(): Promise<ListResponse<Vendor>> {
  return request<ListResponse<Vendor>>("/api/vendors");
}

export function resetDemoData(password: string): Promise<DemoResetResponse> {
  return request<DemoResetResponse>("/api/demo/reset", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Demo-Reset-Token": password,
    },
    body: JSON.stringify({ confirm: "RESET" }),
  });
}

export function documentUrl(invoiceId: number): string {
  return apiUrl(`/api/invoices/${invoiceId}/document`);
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong. Please try again.";
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}
