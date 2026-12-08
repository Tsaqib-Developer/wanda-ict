/**
 * Strict TypeScript API contracts matching docs/API_SPECIFICATION.md
 * and backend/app/schemas/{common,auth,chat,admin}.py.
 */

export interface ApiErrorDetail {
  code: string;
  message: string;
  details: unknown;
}

export interface ApiErrorEnvelope {
  error: ApiErrorDetail;
}

export interface HealthResponse {
  status: "ok";
  ml_service: "ok";
  active_model_version: string | null;
}

export type UserRole = "student" | "admin";

export interface UserProfile {
  id: string;
  role: UserRole;
  nim: string | null;
  full_name: string | null;
}

export interface RegisterRequest {
  nim: string;
  password: string;
  full_name?: string | null;
}

export interface LoginRequest {
  identifier: string;
  password: string;
}

export interface AuthResponse {
  access_token: string;
  refresh_token: string;
  token_type: "bearer";
  user: UserProfile;
}

export interface ChatRequest {
  message: string;
  session_id?: string | null;
}

export interface ChatResponse {
  session_id: string | null;
  user_message_id: string | null;
  assistant_message_id: string | null;
  answer: string;
  predicted_intent_code: string;
  confidence: number;
  threshold: number;
  is_in_scope: boolean;
  model_version: string;
  created_at: string;
  recommended_questions?: string[];
}

export interface ChatSessionSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export type ChatSender = "user" | "assistant";

export interface ChatMessageItem {
  id: string;
  sender: ChatSender;
  content: string;
  predicted_intent_code: string | null;
  confidence: number | null;
  is_in_scope: boolean | null;
  created_at: string;
}

export interface ChatSessionDetail {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  messages: ChatMessageItem[];
}

// --- Admin Contracts (JURU-012 / JURU-014) ---

export interface IntentItem {
  id: string;
  intent_code: string;
  display_name: string | null;
  canonical_answer: string;
  is_active: boolean;
  question_count: number;
  created_at: string;
  updated_at: string;
}

export interface IntentCreateRequest {
  intent_code: string;
  display_name?: string | null;
  canonical_answer: string;
  is_active?: boolean;
}

export interface IntentUpdateRequest {
  display_name?: string | null;
  canonical_answer?: string | null;
  is_active?: boolean | null;
}

export interface DatasetQuestionItem {
  id: string;
  intent_id: string;
  intent_code: string;
  question_text: string;
  question_normalized: string;
  created_at: string;
  updated_at: string;
}

export interface DatasetQuestionCreateRequest {
  intent_id: string;
  question_text: string;
}

export interface DatasetQuestionUpdateRequest {
  intent_id?: string | null;
  question_text?: string | null;
}

export interface CsvImportResponse {
  intents_created: number;
  intents_updated: number;
  questions_inserted: number;
  questions_skipped_duplicate: number;
  errors: string[];
}

export interface TopKCandidate {
  intent_code: string;
  confidence: number;
}

export interface LiveChatbotTestRequest {
  message: string;
  top_k?: number;
}

export interface LiveChatbotTestResponse {
  query_clean: string;
  predicted_intent_code: string;
  confidence: number;
  threshold: number;
  is_in_scope: boolean;
  returned_answer: string;
  top_k: TopKCandidate[];
  model_version: string;
  latency_ms: number;
}

export type TrainingJobStatus = "queued" | "running" | "completed" | "failed";

export interface TrainingJobCreateRequest {
  epochs?: number;
  learning_rate?: number;
  seed?: number;
}

export interface TrainingJobAcceptedResponse {
  job_id: string;
  status: "queued";
  base_model: string;
  dataset_row_count: number;
  num_intents: number;
  created_at: string;
}

export interface TrainingJobItem {
  id: string;
  triggered_by: string;
  status: TrainingJobStatus;
  base_model: string;
  model_version: string | null;
  dataset_row_count: number | null;
  num_intents: number | null;
  dataset_sha256: string | null;
  hyperparams: Record<string, unknown>;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  evaluation_report_id: string | null;
}

export type EvaluationTriggerSource = "ui_retrain" | "ui_eval" | "offline";

export interface EvaluationRunRequest {
  oos_queries?: string[];
}

export interface EvaluationImportRequest {
  model_version: string;
  dataset_version: string;
  oos_threshold?: number;
  accuracy: number;
  macro_f1: number;
  weighted_f1?: number | null;
  per_class_metrics: Record<string, unknown>;
  confusion_matrix_summary: Record<string, unknown>;
  oos_metrics?: Record<string, unknown> | null;
}

export interface EvaluationReportItem {
  id: string;
  training_job_id: string | null;
  trigger_source: EvaluationTriggerSource;
  model_version: string;
  dataset_version: string;
  oos_threshold: number;
  accuracy: number;
  macro_f1: number;
  weighted_f1: number | null;
  per_class_metrics: Record<string, unknown>;
  confusion_matrix_summary: Record<string, unknown>;
  oos_metrics: Record<string, unknown> | null;
  evaluated_by: string | null;
  created_at: string;
}
