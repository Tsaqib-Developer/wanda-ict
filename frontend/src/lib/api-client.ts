/**
 * Typed REST API client for Core Backend (/api/v1/*) with standardized
 * error envelope parsing and Bahasa Indonesia user-facing error mapping
 * (docs/UI_UX_DESIGN.md Section 7.1, docs/API_SPECIFICATION.md).
 */

import type {
  ApiErrorEnvelope,
  AuthResponse,
  ChatRequest,
  ChatResponse,
  ChatSessionDetail,
  ChatSessionSummary,
  CsvImportResponse,
  DatasetQuestionCreateRequest,
  DatasetQuestionItem,
  DatasetQuestionUpdateRequest,
  EvaluationImportRequest,
  EvaluationReportItem,
  EvaluationRunRequest,
  EvaluationTriggerSource,
  HealthResponse,
  IntentCreateRequest,
  IntentItem,
  IntentUpdateRequest,
  LiveChatbotTestRequest,
  LiveChatbotTestResponse,
  LoginRequest,
  PaginatedResponse,
  RegisterRequest,
  TrainingJobAcceptedResponse,
  TrainingJobCreateRequest,
  TrainingJobItem,
  UserProfile,
} from "../types/api";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly retryAfterSeconds: number | null;
  readonly details: unknown;

  constructor(
    status: number,
    code: string,
    message: string,
    retryAfterSeconds: number | null = null,
    details: unknown = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.retryAfterSeconds = retryAfterSeconds;
    this.details = details;
  }
}

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  if (configured) {
    return configured.replace(/\/+$/, "");
  }
  return "http://localhost:8000";
}

export function mapApiErrorToIndonesian(
  status: number,
  code?: string | null,
  fallbackMessage?: string | null,
): string {
  const normalizedCode = (code ?? "").toUpperCase();

  if (status === 400) {
    if (normalizedCode.includes("CSV")) {
      return "Format atau header file CSV tidak valid. Pastikan file berencoding UTF-8 dengan kolom Intent,question,answer.";
    }
    return "Permintaan tidak valid. Periksa kembali data yang Anda masukkan.";
  }

  if (status === 401) {
    if (normalizedCode === "INVALID_CREDENTIALS") {
      return "NIM/email atau kata sandi tidak sesuai.";
    }
    return "Sesi Anda telah berakhir. Silakan masuk kembali.";
  }

  if (status === 403 || normalizedCode === "FORBIDDEN") {
    return "Anda tidak memiliki izin untuk mengakses halaman atau fitur ini.";
  }

  if (status === 404) {
    return "Data yang diminta tidak ditemukan.";
  }

  if (status === 409) {
    if (normalizedCode === "NIM_ALREADY_REGISTERED") {
      return "NIM ini sudah terdaftar. Silakan masuk menggunakan akun Anda.";
    }
    if (normalizedCode === "TRAINING_JOB_ALREADY_RUNNING") {
      return "Proses retraining model lain sedang berjalan. Tunggu hingga selesai.";
    }
    if (normalizedCode === "DUPLICATE_QUESTION") {
      return "Pertanyaan serupa sudah terdaftar di dataset.";
    }
    if (normalizedCode === "DUPLICATE_INTENT") {
      return "Kode intent ini sudah terdaftar.";
    }
    return "Terjadi konflik data. Silakan periksa kembali input Anda.";
  }

  if (status === 413) {
    return "Ukuran file CSV melebihi batas maksimal 5 MB.";
  }

  if (status === 422) {
    if (fallbackMessage && fallbackMessage.trim().length > 0 && fallbackMessage.length <= 200) {
      return fallbackMessage;
    }
    return "Data yang dimasukkan tidak memenuhi format yang diminta.";
  }

  if (status === 429) {
    return "Terlalu banyak permintaan. Silakan tunggu beberapa saat lalu coba lagi.";
  }

  if (status === 503 || normalizedCode === "ML_SERVICE_UNAVAILABLE") {
    return "Layanan AI sedang tidak tersedia sementara. Silakan coba beberapa saat lagi.";
  }

  return "Terjadi kesalahan pada layanan. Silakan coba beberapa saat lagi.";
}

interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  token?: string | null;
  body?: unknown;
  formData?: FormData;
  signal?: AbortSignal;
}

async function apiRequest<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const { method = "GET", token, body, formData, signal } = options;
  const headers: Record<string, string> = {};

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  if (body !== undefined && !formData) {
    headers["Content-Type"] = "application/json";
  }

  let response: Response;
  try {
    response = await fetch(`${getApiBaseUrl()}${path}`, {
      method,
      headers,
      body: formData ?? (body !== undefined ? JSON.stringify(body) : undefined),
      signal,
    });
  } catch {
    throw new ApiError(
      503,
      "ML_SERVICE_UNAVAILABLE",
      mapApiErrorToIndonesian(503, "ML_SERVICE_UNAVAILABLE"),
    );
  }

  if (!response.ok) {
    let code = "HTTP_ERROR";
    let rawMessage: string | null = null;
    let details: unknown = null;

    try {
      const parsed = (await response.json()) as Partial<ApiErrorEnvelope>;
      if (parsed.error) {
        code = parsed.error.code || code;
        rawMessage = parsed.error.message || null;
        details = parsed.error.details ?? null;
      }
    } catch {
      // Response was not JSON
    }

    const retryAfterHeader = response.headers.get("Retry-After");
    const retryAfterSeconds = retryAfterHeader ? Number(retryAfterHeader) : null;

    throw new ApiError(
      response.status,
      code,
      mapApiErrorToIndonesian(response.status, code, rawMessage),
      Number.isFinite(retryAfterSeconds) ? retryAfterSeconds : null,
      details,
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

function buildQuery(params: Record<string, string | number | boolean | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

export const apiClient = {
  // --- Health ---
  getHealth: () => apiRequest<HealthResponse>("/api/v1/health"),

  // --- Auth ---
  registerStudent: (payload: RegisterRequest) =>
    apiRequest<AuthResponse>("/api/v1/auth/register", {
      method: "POST",
      body: payload,
    }),

  login: (payload: LoginRequest) =>
    apiRequest<AuthResponse>("/api/v1/auth/login", {
      method: "POST",
      body: payload,
    }),

  getMe: (token: string) =>
    apiRequest<UserProfile>("/api/v1/auth/me", { token }),

  logout: (token: string) =>
    apiRequest<void>("/api/v1/auth/logout", {
      method: "POST",
      token,
    }),

  // --- Student Chat & History ---
  sendChat: (payload: ChatRequest, token?: string | null) =>
    apiRequest<ChatResponse>("/api/v1/chat", {
      method: "POST",
      token: token ?? undefined,
      body: payload,
    }),

  listChatSessions: (token: string, page = 1, pageSize = 20) =>
    apiRequest<PaginatedResponse<ChatSessionSummary>>(
      `/api/v1/chat/sessions${buildQuery({ page, page_size: pageSize })}`,
      { token },
    ),

  getChatSession: (token: string, sessionId: string) =>
    apiRequest<ChatSessionDetail>(`/api/v1/chat/sessions/${sessionId}`, {
      token,
    }),

  deleteChatSession: (token: string, sessionId: string) =>
    apiRequest<void>(`/api/v1/chat/sessions/${sessionId}`, {
      method: "DELETE",
      token,
    }),

  deleteChatMessage: (token: string, messageId: string) =>
    apiRequest<void>(`/api/v1/chat/messages/${messageId}`, {
      method: "DELETE",
      token,
    }),

  // --- Admin: Intents ---
  listAdminIntents: (
    token: string,
    params: { page?: number; page_size?: number; search?: string; is_active?: boolean | null } = {},
  ) =>
    apiRequest<PaginatedResponse<IntentItem>>(
      `/api/v1/admin/intents${buildQuery(params)}`,
      { token },
    ),

  createAdminIntent: (token: string, payload: IntentCreateRequest) =>
    apiRequest<IntentItem>("/api/v1/admin/intents", {
      method: "POST",
      token,
      body: payload,
    }),

  updateAdminIntent: (token: string, intentId: string, payload: IntentUpdateRequest) =>
    apiRequest<IntentItem>(`/api/v1/admin/intents/${intentId}`, {
      method: "PATCH",
      token,
      body: payload,
    }),

  deleteAdminIntent: (token: string, intentId: string) =>
    apiRequest<void>(`/api/v1/admin/intents/${intentId}`, {
      method: "DELETE",
      token,
    }),

  // --- Admin: Dataset ---
  listAdminDataset: (
    token: string,
    params: { page?: number; page_size?: number; intent_id?: string; search?: string } = {},
  ) =>
    apiRequest<PaginatedResponse<DatasetQuestionItem>>(
      `/api/v1/admin/dataset${buildQuery(params)}`,
      { token },
    ),

  createAdminQuestion: (token: string, payload: DatasetQuestionCreateRequest) =>
    apiRequest<DatasetQuestionItem>("/api/v1/admin/dataset", {
      method: "POST",
      token,
      body: payload,
    }),

  updateAdminQuestion: (
    token: string,
    questionId: string,
    payload: DatasetQuestionUpdateRequest,
  ) =>
    apiRequest<DatasetQuestionItem>(`/api/v1/admin/dataset/${questionId}`, {
      method: "PATCH",
      token,
      body: payload,
    }),

  deleteAdminQuestion: (token: string, questionId: string) =>
    apiRequest<void>(`/api/v1/admin/dataset/${questionId}`, {
      method: "DELETE",
      token,
    }),

  importAdminDatasetCsv: (token: string, file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return apiRequest<CsvImportResponse>("/api/v1/admin/dataset/import", {
      method: "POST",
      token,
      formData,
    });
  },

  exportAdminDatasetCsv: async (token: string): Promise<Blob> => {
    let response: Response;
    try {
      response = await fetch(`${getApiBaseUrl()}/api/v1/admin/dataset/export`, {
        method: "GET",
        headers: { Authorization: `Bearer ${token}` },
      });
    } catch {
      throw new ApiError(
        503,
        "ML_SERVICE_UNAVAILABLE",
        mapApiErrorToIndonesian(503, "ML_SERVICE_UNAVAILABLE"),
      );
    }
    if (!response.ok) {
      throw new ApiError(
        response.status,
        "EXPORT_FAILED",
        mapApiErrorToIndonesian(response.status),
      );
    }
    return response.blob();
  },

  // --- Admin: Live Chatbot Testing ---
  testAdminChatbot: (token: string, payload: LiveChatbotTestRequest) =>
    apiRequest<LiveChatbotTestResponse>("/api/v1/admin/chatbot/test", {
      method: "POST",
      token,
      body: payload,
    }),

  // --- Admin: Retraining Jobs ---
  triggerTrainingJob: (token: string, payload: TrainingJobCreateRequest) =>
    apiRequest<TrainingJobAcceptedResponse>("/api/v1/admin/training-jobs", {
      method: "POST",
      token,
      body: payload,
    }),

  listTrainingJobs: (token: string, page = 1, pageSize = 20) =>
    apiRequest<PaginatedResponse<TrainingJobItem>>(
      `/api/v1/admin/training-jobs${buildQuery({ page, page_size: pageSize })}`,
      { token },
    ),

  getTrainingJob: (token: string, jobId: string) =>
    apiRequest<TrainingJobItem>(`/api/v1/admin/training-jobs/${jobId}`, {
      token,
    }),

  // --- Admin: Evaluation Reports ---
  listEvaluations: (
    token: string,
    params: { page?: number; page_size?: number; trigger_source?: EvaluationTriggerSource | "" } = {},
  ) =>
    apiRequest<PaginatedResponse<EvaluationReportItem>>(
      `/api/v1/admin/evaluations${buildQuery(params)}`,
      { token },
    ),

  getEvaluation: (token: string, reportId: string) =>
    apiRequest<EvaluationReportItem>(`/api/v1/admin/evaluations/${reportId}`, {
      token,
    }),

  runEvaluation: (token: string, payload: EvaluationRunRequest = {}) =>
    apiRequest<EvaluationReportItem>("/api/v1/admin/evaluations/run", {
      method: "POST",
      token,
      body: payload,
    }),

  importEvaluation: (token: string, payload: EvaluationImportRequest) =>
    apiRequest<EvaluationReportItem>("/api/v1/admin/evaluations/import", {
      method: "POST",
      token,
      body: payload,
    }),
};
