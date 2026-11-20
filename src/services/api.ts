/**
 * FactLens API client.
 *
 * Every analysis is asynchronous. The API writes a PENDING scan, queues it and
 * returns a scan id immediately; this client polls until the status is
 * terminal. That is the proposal's lifecycle:
 *
 *     PENDING -> PROCESSING -> COMPLETED
 *       PARTIAL         a usable verdict produced without part of the system
 *       FAILED          a critical failure
 *       TIMEOUT         over the time budget, and retryable
 *       AWAITING_INPUT  OCR could not read the image; the user types the text
 *
 * PARTIAL is not an error. It means a model or an external service was
 * unavailable and the module fell back to its other signals. The UI must show
 * the verdict *and* say what was missing, so `degraded_reason` travels with
 * every response rather than being swallowed here.
 */

const API_BASE_URL = import.meta.env.VITE_API_URL || '';

/** Direct service ports, used when the nginx gateway is not in front. */
const DIRECT_PORTS = {
  identity: 8001,
  rumour: 8002,
  scam: 8003,
  image: 8004,
} as const;

type ServiceKey = keyof typeof DIRECT_PORTS;

// ---------------------------------------------------------------------------
// Shared types
// ---------------------------------------------------------------------------

export type ScanStatus =
  | 'PENDING'
  | 'PROCESSING'
  | 'COMPLETED'
  | 'PARTIAL'
  | 'FAILED'
  | 'TIMEOUT'
  | 'AWAITING_INPUT';

export const TERMINAL_STATUSES: ScanStatus[] = [
  'COMPLETED',
  'PARTIAL',
  'FAILED',
  'TIMEOUT',
  'AWAITING_INPUT',
];

export function isTerminal(status: string): boolean {
  return TERMINAL_STATUSES.includes(status as ScanStatus);
}

/** One component that was unavailable, with copy written for the user. */
export interface DegradationEntry {
  component: string;
  reason: string;
  user_message: string;
  user_message_bn?: string | null;
  severity?: string;
}

export interface ModelRunRecord {
  model_name: string;
  model_version: string;
  status: 'OK' | 'UNAVAILABLE' | 'TIMEOUT' | 'ERROR';
  latency_ms?: number | null;
  error_message?: string | null;
}

export interface ScanAccepted {
  scan_id: string;
  status: ScanStatus;
  type: string;
  poll_url: string;
  created_at: string;
  estimated_seconds: number;
  cached: boolean;
  message: string;
}

/**
 * Submit a scan once per navigation.
 *
 * React's StrictMode (development) mounts every page twice, so a page that
 * submits from useEffect would create two scans for one click. The models
 * never queue: the duplicate arrived while the first was still running and
 * came back "model busy", and the page showed the duplicate. Keyed by the
 * router's location.key, both mounts share one submission. A failed
 * submission is forgotten so "Scan again" can retry.
 */
const submissions = new Map<string, Promise<ScanAccepted>>();

export function submitScanOnce(
  key: string,
  submit: () => Promise<ScanAccepted>,
): Promise<ScanAccepted> {
  const existing = submissions.get(key);
  if (existing) return existing;
  const pending = submit();
  submissions.set(key, pending);
  pending.catch(() => submissions.delete(key));
  if (submissions.size > 50) {
    const oldest = submissions.keys().next().value;
    if (oldest !== undefined) submissions.delete(oldest);
  }
  return pending;
}

export interface UrlFlag {
  code: string;
  category: string;
  severity: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
  message: string;
  message_bn?: string | null;
  detail?: string | null;
}

export interface UrlAnalysisRecord {
  id: number;
  url: string;
  domain?: string | null;
  registered_domain?: string | null;
  tld?: string | null;
  has_https: boolean;
  redirect_chain?: string[] | null;
  reputation_score?: number | null;
  reputation_source?: string | null;
  flags?: UrlFlag[] | null;
}

// ---------------------------------------------------------------------------
// Transport
// ---------------------------------------------------------------------------

function authToken(): string | null {
  return (
    localStorage.getItem('factlens_access_token') ||
    localStorage.getItem('factlens_auth_token')
  );
}

/** True when a bearer token is stored, i.e. backend lists are per-user. */
export function isSignedIn(): boolean {
  return Boolean(authToken());
}

function authHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const token = authToken();
  return token ? { ...extra, Authorization: `Bearer ${token}` } : extra;
}

/** Candidate base URLs for a service: gateway first, then the direct port. */
function candidates(service: ServiceKey, path: string): string[] {
  const port = DIRECT_PORTS[service];
  const urls = [`${API_BASE_URL}${path}`];
  if (!API_BASE_URL) {
    urls.push(`http://127.0.0.1:${port}${path}`, `http://localhost:${port}${path}`);
  }
  return urls;
}

export class ApiError extends Error {
  status: number;
  detail: string;
  constructor(status: number, detail: string) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

/**
 * FastAPI sends `detail` as a string for HTTPException but as a list of
 * `{loc, msg}` objects for a 422 validation error. Pages render `detail`
 * directly, and React cannot render a list of objects, so flatten it here.
 */
export function errorDetailText(detail: unknown): string | null {
  if (detail == null) return null;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    const parts = detail.map((item) => {
      if (item && typeof item === 'object' && 'msg' in item) {
        const msg = String((item as { msg: unknown }).msg).replace(/^Value error, /, '');
        const loc = (item as { loc?: unknown[] }).loc;
        const field = Array.isArray(loc) ? loc.filter((p) => p !== 'body').join('.') : '';
        return field ? `${field}: ${msg}` : msg;
      }
      return String(item);
    });
    return parts.join(' ');
  }
  return JSON.stringify(detail);
}

async function request<T>(
  service: ServiceKey,
  path: string,
  init: RequestInit = {},
  timeoutMs = 20000,
): Promise<T> {
  let lastError: unknown = null;

  for (const url of candidates(service, path)) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetch(url, { ...init, signal: controller.signal });
      clearTimeout(timer);

      if (response.ok) {
        if (response.status === 204) return undefined as T;
        return (await response.json()) as T;
      }

      // A 4xx is the server's considered answer — a validation failure, a rate
      // limit, a permission error. Retrying the next host would only repeat
      // it, and would hide the message the user needs to see.
      if (response.status >= 400 && response.status < 500) {
        let detail = `Request failed (${response.status}).`;
        try {
          const body = await response.json();
          detail = errorDetailText(body?.detail) ?? detail;
        } catch {
          /* non-JSON error body */
        }
        throw new ApiError(response.status, detail);
      }

      lastError = new ApiError(response.status, `Server error (${response.status}).`);
    } catch (error) {
      clearTimeout(timer);
      if (error instanceof ApiError) throw error;
      lastError = error;
    }
  }

  throw lastError instanceof Error
    ? lastError
    : new Error('The FactLens backend could not be reached.');
}

// ---------------------------------------------------------------------------
// Polling
// ---------------------------------------------------------------------------

export interface PollOptions {
  /** Called on each poll so the UI can show live progress. */
  onUpdate?: (status: ScanStatus, attempt: number) => void;
  /** Give up after this long and report a client-side timeout. */
  timeoutMs?: number;
  signal?: AbortSignal;
}

/**
 * Poll a scan until it reaches a terminal status.
 *
 * The interval backs off from 700 ms to 3 s: early polls catch the fast cases
 * (a cache hit) without making a 100-second rumor scan
 * hammer the API.
 */
async function pollScan<T extends { status: string }>(
  service: ServiceKey,
  path: string,
  options: PollOptions = {},
): Promise<T> {
  const timeoutMs = options.timeoutMs ?? 180000;
  const startedAt = Date.now();
  let attempt = 0;

  for (;;) {
    if (options.signal?.aborted) throw new Error('Polling was cancelled.');

    const scan = await request<T>(service, path, { headers: authHeaders() }, 15000);
    attempt += 1;
    options.onUpdate?.(scan.status as ScanStatus, attempt);

    if (isTerminal(scan.status)) return scan;

    if (Date.now() - startedAt > timeoutMs) {
      throw new ApiError(
        504,
        'This scan is taking longer than expected. It is still running — open it ' +
          'from your history in a moment to see the result.',
      );
    }

    const delay = Math.min(3000, 700 + attempt * 250);
    await new Promise((resolve) => setTimeout(resolve, delay));
  }
}

// ---------------------------------------------------------------------------
// Health
// ---------------------------------------------------------------------------

export interface ServiceHealth {
  service: string;
  status: string;
  version: string;
  degraded_components: string[];
  database?: { backend: string; reachable: boolean; degraded_to_sqlite: boolean };
  queue?: { mode: string; async: boolean; queue: string };
  cache?: { available: boolean };
  model?: {
    model: string;
    version: string;
    available: boolean;
    reason?: string | null;
    manifest?: Record<string, unknown>;
  };
  ocr?: { engine: string; available: boolean; version: string };
  rules?: { version: string; rule_count: number; available: boolean };
  registry?: {
    registered_count: number;
    total_count: number;
    models: Array<{ name: string; registered: boolean; version: string; notes?: string }>;
  };
}

export async function checkServiceHealth(service: ServiceKey): Promise<ServiceHealth | null> {
  // The gateway (nginx in production, the Vite proxy in development) exposes
  // each service's /health under /api/v1/health/<service>. The direct port is
  // the fallback when nothing sits in front of the services.
  const urls = [`${API_BASE_URL}/api/v1/health/${service}`];
  if (!API_BASE_URL) {
    urls.push(`http://127.0.0.1:${DIRECT_PORTS[service]}/health`);
  }

  for (const url of urls) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 6000);
    try {
      const response = await fetch(url, { signal: controller.signal });
      clearTimeout(timer);
      if (!response.ok) continue;
      // An SPA fallback returns index.html with a 200; only JSON is health.
      if (!(response.headers.get('content-type') ?? '').includes('application/json')) continue;
      return (await response.json()) as ServiceHealth;
    } catch {
      clearTimeout(timer);
    }
  }
  return null;
}

/** Backwards-compatible: the rumour service's health. */
export async function checkBackendHealth(): Promise<
  (ServiceHealth & { model_loaded: boolean }) | null
> {
  const health = await checkServiceHealth('rumour');
  if (!health) return null;
  return { ...health, model_loaded: Boolean(health.model?.available) };
}

// ---------------------------------------------------------------------------
// OCR — the shared input layer
// ---------------------------------------------------------------------------

export interface OcrResponseData {
  success: boolean;
  extracted_text: string;
  confidence: number;
  confidence_pct: string;
  language: string;
  resolution?: string;
  engine?: string;
  detected_urls?: string[];
  blocks?: Array<{ text: string; confidence: number; bbox: number[] }>;
  requires_user_review?: boolean;
  next_action?: 'REVIEW_AND_CONFIRM' | 'MANUAL_ENTRY';
  next_action_message?: string;
  next_action_message_bn?: string;
  error?: string | null;
}

/**
 * Extract text from a screenshot for the user to review.
 *
 * Nothing is analyzed here. The review step is not optional: Bangla OCR on
 * low-quality screenshots makes errors that would silently corrupt every
 * downstream stage, so the confirmed text is submitted separately.
 */
export async function extractOcrApi(file: File): Promise<OcrResponseData | null> {
  const form = new FormData();
  form.append('file', file);
  try {
    return await request<OcrResponseData>(
      'rumour',
      '/api/v1/ocr',
      { method: 'POST', body: form, headers: authHeaders() },
      60000,
    );
  } catch (error) {
    if (error instanceof ApiError) {
      return {
        success: false,
        extracted_text: '',
        confidence: 0,
        confidence_pct: '0%',
        language: 'bn',
        error: error.detail,
        next_action: 'MANUAL_ENTRY',
      };
    }
    console.warn('[FactLens OCR] request failed:', error);
    return null;
  }
}

// ---------------------------------------------------------------------------
// Module 1 — Rumor / Claim Scanner
// ---------------------------------------------------------------------------

export interface EvidenceItem {
  id: string | number;
  title: string;
  source_name?: string;
  publisher?: string;
  source_type: string;
  url: string;
  relevance_score: number;
  source_reliability?: number;
  directness_score?: number;
  temporal_match_score?: number;
  stance?: 'SUPPORTING' | 'CONTRADICTING' | 'NEUTRAL' | 'INSUFFICIENT';
  relationship: 'SUPPORTING' | 'CONTRADICTING' | 'NEUTRAL' | 'INSUFFICIENT';
  stance_source?: string;
  published_date?: string;
  published_at?: string;
  snippet: string;
  reason?: string;
}

export interface BanglaVerifyDetails {
  model_name: string;
  version: string;
  base_architecture?: string;
  task_type?: string;
  available: boolean;
  reason?: string | null;
  /** Per-mode calibrated thresholds, e.g. { full: 0.65, short: 0.485 }. */
  decision_threshold?: number | Record<string, number> | null;
  metrics?: Record<string, unknown>;
  headline_word_threshold?: number;
}

export interface PrecedenceDetails {
  verdict: string;
  confidence: number;
  /** model | model+evidence | evidence | no_signal */
  decided_by: string;
  weights?: { model_decisive_bar?: number } | null;
  model_label?: string | null;
  disagreement?: string | null;
  rationale: string[];
  evidence_strength: Record<string, number>;
}

export interface RumorExplanation {
  headline: string;
  headline_bn: string;
  summary: string;
  summary_bn: string;
  evidence_found?: { supporting: number; contradicting: number; total: number };
  sources_cited?: Array<Record<string, unknown>>;
  reasoning?: string[];
  decided_by?: string;
  disagreement?: string | null;
  model_note?: string;
  degraded?: string[];
  unverified_notice?: string | null;
  unverified_notice_bn?: string | null;
}

export type RumorVerdict =
  | 'SUPPORTED'
  | 'CONTRADICTED'
  | 'UNVERIFIED'
  | 'UNVERIFIED_SUSPICIOUS'
  | 'UNABLE_TO_ANALYZE';

export interface ClaimVerifyResponse {
  scan_id: string;
  user_id?: string | null;
  type: 'RUMOR';
  status: ScanStatus;
  is_terminal: boolean;
  is_degraded: boolean;

  claim_text?: string;
  normalized_text?: string;
  input_url?: string | null;
  language?: string | null;

  verdict?: RumorVerdict | null;
  confidence?: number | null;
  confidence_display?: string | null;
  title?: string | null;
  title_bn?: string | null;

  summary?: string | null;
  summary_bn?: string | null;
  explanation?: RumorExplanation | null;
  limitations?: string[] | null;
  detail?: Record<string, any> | null;
  signal_summary?: Record<string, any> | null;
  degraded_reason?: DegradationEntry[] | null;

  banglaverify?: BanglaVerifyDetails | null;
  web_search?: {
    performed: boolean;
    queries_executed: string[];
    total_results: number;
    independent_sources?: number;
  } | null;
  evidence_summary?: {
    supporting_sources: number;
    contradicting_sources: number;
    neutral_sources: number;
    total_sources: number;
    decided_by?: string;
  } | null;

  evidence: EvidenceItem[];
  url_analyses?: UrlAnalysisRecord[];
  model_runs?: ModelRunRecord[];

  created_at: string;
  started_at?: string | null;
  completed_at?: string | null;
  duration_ms?: number | null;
}

export interface RumorScanInput {
  claim: string;
  input_url?: string;
  source_format?: 'TEXT' | 'IMAGE' | 'URL';
  ocr_confirmed?: boolean;
}

/** Submit a claim. Returns as soon as the scan is queued. */
export async function createRumorScan(input: RumorScanInput): Promise<ScanAccepted> {
  return request<ScanAccepted>('rumour', '/api/v1/rumours/scans', {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({
      claim: input.claim,
      input_url: input.input_url ?? null,
      source_format: input.source_format ?? 'TEXT',
      ocr_confirmed: input.ocr_confirmed ?? false,
    }),
  });
}

export async function getRumorScan(scanId: string): Promise<ClaimVerifyResponse> {
  return request<ClaimVerifyResponse>('rumour', `/api/v1/rumours/scans/${scanId}`, {
    headers: authHeaders(),
  });
}

export async function pollRumorScan(
  scanId: string,
  options: PollOptions = {},
): Promise<ClaimVerifyResponse> {
  return pollScan<ClaimVerifyResponse>(
    'rumour',
    `/api/v1/rumours/scans/${scanId}`,
    options,
  );
}

export interface BackendScanListItem {
  id: string;
  scan_id: string;
  claim_text?: string;
  status: ScanStatus;
  verdict?: string | null;
  confidence?: number | null;
  confidence_display?: string | null;
  evidence_count: number;
  created_at: string;
}

/** The caller's rumour scans, newest first; null when the service is unreachable. */
export async function listScansApi(limit = 100): Promise<BackendScanListItem[] | null> {
  try {
    return await request<BackendScanListItem[]>('rumour', `/api/v1/rumours/scans?limit=${limit}`, {
      headers: authHeaders(),
    });
  } catch {
    return null;
  }
}

export async function deleteRumorScan(scanId: string): Promise<boolean> {
  try {
    await request('rumour', `/api/v1/rumours/scans/${scanId}`, {
      method: 'DELETE',
      headers: authHeaders(),
    });
    return true;
  } catch {
    return false;
  }
}

// ---------------------------------------------------------------------------
// Module 2 — Scam Alert
// ---------------------------------------------------------------------------

export type RiskLevel = 'LOW_RISK' | 'MEDIUM_RISK' | 'HIGH_RISK' | 'UNABLE_TO_ANALYZE';
export type ScamRisk = 'High' | 'Medium' | 'Low' | 'Unable to Analyze';
export type ScamNetClass = 'normal' | 'promo' | 'smish';

export interface ScamIndicator {
  id: number;
  rule_id?: string | null;
  category: string;
  severity: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
  description: string;
  description_bn?: string | null;
  matched_text?: string | null;
  weight?: number | null;
}

export interface ScamExplanation {
  headline: string;
  headline_bn: string;
  summary: string;
  reasons: Array<{
    source: string;
    category: string;
    severity: string;
    text: string;
    text_bn?: string | null;
    url?: string;
  }>;
  model_note?: string | null;
  recommendation: string;
  recommendation_bn: string;
  degraded?: string[];
  scoring?: Record<string, unknown>;
}

export interface ScamScanResponse {
  scan_id: string;
  user_id?: string | null;
  type: 'SCAM';
  status: ScanStatus;
  is_terminal: boolean;
  is_degraded: boolean;

  message_text?: string | null;
  input_url?: string | null;
  language?: string | null;

  /** The proposal's categories. */
  risk?: ScamRisk | null;
  /** What to show: "High Risk", "Medium Risk", "Low Risk" or "Promotional message". */
  risk_label?: string | null;
  risk_level?: RiskLevel | null;
  /** The model's scam probability x 100; null without a model answer. */
  risk_score?: number | null;
  confidence?: number | null;
  confidence_display?: string | null;

  // -- ScamNet-BN (null / empty when the model gave no answer)
  class?: ScamNetClass | null;
  probabilities?: Record<ScamNetClass, number> | null;
  /** Model indicator codes: url, phone, money, code, account, email, urgent, finance, reward, action, threat, job. */
  indicators: string[];
  model_version?: string | null;

  summary?: string | null;
  summary_bn?: string | null;
  explanation?: ScamExplanation | null;
  limitations?: string[] | null;
  detail?: Record<string, any> | null;
  signal_summary?: Record<string, any> | null;
  degraded_reason?: DegradationEntry[] | null;

  /** Every stored indicator row: the model's signals. */
  indicator_details: ScamIndicator[];
  url_analyses: UrlAnalysisRecord[];
  model_runs: ModelRunRecord[];

  created_at: string;
  started_at?: string | null;
  completed_at?: string | null;
  duration_ms?: number | null;
}

export interface ScamScanInput {
  message: string;
  input_url?: string;
  source_format?: 'TEXT' | 'IMAGE' | 'URL';
  ocr_confirmed?: boolean;
}

export async function createScamScan(input: ScamScanInput): Promise<ScanAccepted> {
  return request<ScanAccepted>('scam', '/api/v1/scams/scans', {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({
      message: input.message,
      input_url: input.input_url ?? null,
      source_format: input.source_format ?? 'TEXT',
      ocr_confirmed: input.ocr_confirmed ?? false,
    }),
  });
}

export async function getScamScan(scanId: string): Promise<ScamScanResponse> {
  return request<ScamScanResponse>('scam', `/api/v1/scams/scans/${scanId}`, {
    headers: authHeaders(),
  });
}

export async function pollScamScan(
  scanId: string,
  options: PollOptions = {},
): Promise<ScamScanResponse> {
  return pollScan<ScamScanResponse>('scam', `/api/v1/scams/scans/${scanId}`, options);
}

export interface ScamScanListItem {
  scan_id: string;
  status: ScanStatus;
  risk?: ScamRisk | null;
  risk_label?: string | null;
  risk_level?: RiskLevel | null;
  confidence?: number | null;
  message_preview?: string | null;
  indicator_count: number;
  created_at: string;
}

/** The caller's scam scans, newest first; null when the service is unreachable. */
export async function listScamScansApi(limit = 100): Promise<ScamScanListItem[] | null> {
  try {
    return await request<ScamScanListItem[]>('scam', `/api/v1/scams/scans?limit=${limit}`, {
      headers: authHeaders(),
    });
  } catch {
    return null;
  }
}

export async function deleteScamScan(scanId: string): Promise<boolean> {
  try {
    await request('scam', `/api/v1/scams/scans/${scanId}`, {
      method: 'DELETE',
      headers: authHeaders(),
    });
    return true;
  } catch {
    return false;
  }
}

// ---------------------------------------------------------------------------
// Module 3 — Image Check
// ---------------------------------------------------------------------------

export type ImageAssessment =
  | 'NO_AI_SIGNS'
  | 'UNCERTAIN'
  | 'LIKELY_AUTHENTIC'
  | 'POSSIBLE_MANIPULATION'
  | 'LIKELY_AI_GENERATED'
  | 'UNABLE_TO_ANALYZE';

export interface ForensicSignal {
  source: string;
  code: string;
  /** 'authentic' only on scans made before ImageAuth. */
  points_to: 'synthetic' | 'camera' | 'authentic' | 'neutral';
  weight: number;
  text: string;
  text_bn?: string | null;
  caveat?: string | null;
}

export interface ImageExplanation {
  headline: string;
  headline_bn: string;
  summary: string;
  findings: ForensicSignal[];
  model_note?: string | null;
  summary_bn?: string;
  /** Why this result is less reliable (small or heavily compressed image). */
  reliability_notes?: { code: string; text: string; text_bn: string }[];
  /** Set when the file's metadata names a generator but the model disagrees. */
  metadata_note?: string | null;
  metadata_note_bn?: string | null;
  about?: string;
  about_bn?: string;
  /** Shown with every result: AI-image detection is an unsolved problem. */
  standing_caveat: string;
  standing_caveat_bn: string;
  degraded?: string[];
  scoring?: Record<string, unknown>;
}

export interface ImageAnalysisRecord {
  id: number;
  file_name: string;
  file_type?: string | null;
  file_size?: number | null;
  width?: number | null;
  height?: number | null;
  ai_probability?: number | null;
  manipulation_probability?: number | null;
  image_metadata?: Record<string, any> | null;
  technical_signals?: Record<string, any> | null;
  /** False once the retention window has deleted the original bytes. */
  file_retained: boolean;
}

export interface ImageScanResponse {
  scan_id: string;
  user_id?: string | null;
  type: 'IMAGE';
  status: ScanStatus;
  is_terminal: boolean;
  is_degraded: boolean;

  assessment?: ImageAssessment | null;
  /** ImageAuth's answer; null when it gave none (status PARTIAL). */
  band?: 'Likely AI' | 'Uncertain' | 'Likely real' | null;
  /** 0..1, shown as "AI likelihood". */
  p_ai?: number | null;
  warnings?: string[];
  model_version?: string | null;
  score?: number | null;
  confidence?: number | null;
  confidence_display?: string | null;

  summary?: string | null;
  summary_bn?: string | null;
  explanation?: ImageExplanation | null;
  limitations?: string[] | null;
  detail?: Record<string, any> | null;
  signal_summary?: Record<string, any> | null;
  degraded_reason?: DegradationEntry[] | null;

  analysis?: ImageAnalysisRecord | null;
  model_runs: ModelRunRecord[];

  created_at: string;
  started_at?: string | null;
  completed_at?: string | null;
  duration_ms?: number | null;
}

export async function createImageScan(file: File, note?: string): Promise<ScanAccepted> {
  const form = new FormData();
  form.append('file', file);
  if (note) form.append('note', note);
  return request<ScanAccepted>(
    'image',
    '/api/v1/images/scans',
    { method: 'POST', body: form, headers: authHeaders() },
    60000,
  );
}

export async function getImageScan(scanId: string): Promise<ImageScanResponse> {
  return request<ImageScanResponse>('image', `/api/v1/images/scans/${scanId}`, {
    headers: authHeaders(),
  });
}

export async function pollImageScan(
  scanId: string,
  options: PollOptions = {},
): Promise<ImageScanResponse> {
  return pollScan<ImageScanResponse>('image', `/api/v1/images/scans/${scanId}`, options);
}

export interface ImageScanListItem {
  scan_id: string;
  status: ScanStatus;
  assessment?: ImageAssessment | null;
  confidence?: number | null;
  file_name?: string | null;
  created_at: string;
}

/** The caller's image scans, newest first; null when the service is unreachable. */
export async function listImageScansApi(limit = 100): Promise<ImageScanListItem[] | null> {
  try {
    return await request<ImageScanListItem[]>('image', `/api/v1/images/scans?limit=${limit}`, {
      headers: authHeaders(),
    });
  } catch {
    return null;
  }
}

export async function deleteImageScan(scanId: string): Promise<boolean> {
  try {
    await request('image', `/api/v1/images/scans/${scanId}`, {
      method: 'DELETE',
      headers: authHeaders(),
    });
    return true;
  } catch {
    return false;
  }
}

// ---------------------------------------------------------------------------
// Profile (Identity service)
// ---------------------------------------------------------------------------

export interface UserProfileResponse {
  id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: string;
  account_status: string;
  bio?: string;
  avatar_url?: string;
  phone?: string;
  organization?: string;
  designation?: string;
  location?: string;
  preferences?: Record<string, any>;
  created_at?: string;
  updated_at?: string;
}

export interface UpdateProfilePayload {
  full_name?: string;
  bio?: string;
  phone?: string;
  organization?: string;
  designation?: string;
  location?: string;
  preferences?: Record<string, any>;
}

// ---------------------------------------------------------------------------
// Saved evidence (Identity service, per user)
// ---------------------------------------------------------------------------

export type SavedItemType = 'CLAIM_EVIDENCE' | 'SCAM_SIGNAL' | 'IMAGE_SIGNAL';

export interface SavedEvidencePayload {
  client_key: string;
  scan_id?: string | null;
  item_type: SavedItemType;
  title: string;
  title_bn?: string | null;
  description?: string | null;
  description_bn?: string | null;
  relationship?: string | null;
  source_name?: string | null;
  source_type?: string | null;
  url?: string | null;
  confidence?: number | null;
  collection?: string | null;
}

export interface SavedEvidenceDto extends SavedEvidencePayload {
  id: string;
  created_at: string;
}

export interface EvidenceCollectionDto {
  id: string;
  name: string;
  count: number;
  created_at: string;
}

/** null when the identity service is unreachable or the user is signed out. */
export async function listSavedEvidenceApi(): Promise<SavedEvidenceDto[] | null> {
  try {
    return await request<SavedEvidenceDto[]>('identity', '/api/v1/profile/me/evidence', {
      headers: authHeaders(),
    });
  } catch {
    return null;
  }
}

export async function saveEvidenceApi(payload: SavedEvidencePayload): Promise<SavedEvidenceDto | null> {
  try {
    return await request<SavedEvidenceDto>('identity', '/api/v1/profile/me/evidence', {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload),
    });
  } catch {
    return null;
  }
}

export async function moveSavedEvidenceApi(key: string, collection: string | null): Promise<boolean> {
  try {
    await request('identity', `/api/v1/profile/me/evidence/${encodeURIComponent(key)}`, {
      method: 'PATCH',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({ collection }),
    });
    return true;
  } catch {
    return false;
  }
}

/** True when the server removed it, or it was not there to begin with. */
export async function deleteSavedEvidenceApi(key: string): Promise<boolean> {
  try {
    await request('identity', `/api/v1/profile/me/evidence/${encodeURIComponent(key)}`, {
      method: 'DELETE',
      headers: authHeaders(),
    });
    return true;
  } catch (error) {
    return error instanceof ApiError && error.status === 404;
  }
}

export async function listCollectionsApi(): Promise<EvidenceCollectionDto[] | null> {
  try {
    return await request<EvidenceCollectionDto[]>('identity', '/api/v1/profile/me/collections', {
      headers: authHeaders(),
    });
  } catch {
    return null;
  }
}

export async function createCollectionApi(name: string): Promise<EvidenceCollectionDto | null> {
  try {
    return await request<EvidenceCollectionDto>('identity', '/api/v1/profile/me/collections', {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({ name }),
    });
  } catch {
    return null;
  }
}

export async function getProfileApi(): Promise<UserProfileResponse | null> {
  try {
    return await request<UserProfileResponse>('identity', '/api/v1/profile/me', {
      headers: authHeaders(),
    });
  } catch {
    return null;
  }
}

export async function updateProfileApi(
  payload: UpdateProfilePayload,
): Promise<UserProfileResponse | null> {
  try {
    return await request<UserProfileResponse>('identity', '/api/v1/profile/me', {
      method: 'PATCH',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload),
    });
  } catch {
    return null;
  }
}

export async function uploadAvatarApi(file: File): Promise<{ avatar_url: string } | null> {
  const form = new FormData();
  // Must match the identity service's `avatar: UploadFile` parameter.
  form.append('avatar', file);
  try {
    return await request<{ avatar_url: string }>(
      'identity',
      '/api/v1/profile/me/avatar',
      { method: 'PUT', body: form, headers: authHeaders() },
      30000,
    );
  } catch {
    return null;
  }
}

// ---------------------------------------------------------------------------
// PDF dossier
// ---------------------------------------------------------------------------

export async function downloadScanPdf(scanId: string, filename?: string): Promise<boolean> {
  for (const url of candidates('rumour', `/api/v1/rumours/scans/${scanId}/report.pdf`)) {
    try {
      const response = await fetch(url, { headers: authHeaders() });
      if (!response.ok) continue;

      const blob = await response.blob();
      const objectUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = objectUrl;
      link.download = filename || `FactLens_Scan_Report_${scanId}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(objectUrl);
      return true;
    } catch (error) {
      console.warn(`[PDF Download] ${url} failed:`, error);
    }
  }
  return false;
}
