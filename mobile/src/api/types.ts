export interface PairRequest {
  code: string;
  name: string;
  platform: string;
  push_token?: string;
  cf_access_client_id?: string;
  cf_access_client_secret?: string;
}

export interface PairResponse {
  device_id: string;
  device_secret: string;
  access_token: string;
  expires_in: number;
}

export interface RefreshRequest {
  device_id: string;
  device_secret: string;
}

export interface RefreshResponse {
  access_token: string;
  expires_in: number;
}

export interface MeResponse {
  device_id: string;
  name: string;
}

export interface BotListResponse {
  groups: BotGroup[];
}

export interface BotGroup {
  id: string;
  label: string;
  bots: Bot[];
}

export interface Bot {
  slug: string;
  display_name: string;
  position: string;
  department: string;
  enabled: boolean;
  score: number | null;
  grade: string;
  look?: { body: string; color: string } | null;
}

export interface BotCardResponse {
  slug: string;
  display_name: string;
  role_title: string;
  position: string;
  department: string;
  group: string;
  group_label: string;
  reports_to: string;
  created_at: string;
  started_at: string;
  lifecycle: string;
  enabled: boolean;
  source: string;
  tier: number;
  tools: string[];
  memory_namespace: string;
  calls: number;
  errors: number;
  thumbs_up: number;
  thumbs_down: number;
  avg_latency_ms: number;
  last_active_at: string;
  score: number | null;
  grade: string;
  settings: Record<string, unknown>;
}

export interface StatusResponse {
  slos: SLO[];
  pending_approvals: number;
}

export interface SLO {
  slo: string;
  target: number;
  sli: number;
  events: number;
  bad: number;
  budget_remaining: number;
  status: 'ok' | 'breached' | 'no-data';
}

export interface ApprovalsResponse {
  requests: ApprovalRequest[];
}

export interface RuleOffer {
  action: string;
  address: string;
  days: number;
  daily_cap: number;
}

export interface ApprovalRequest {
  request_id: string;
  tier: number;
  action: string;
  summary: string;
  requester: string;
  created_at: string;
  /** Present when this is a send/share to one exact address that a standing rule could cover. */
  rule_offer?: RuleOffer;
}

export interface RespondRequest {
  approve: boolean;
  confirm?: string;
  allow_rule?: boolean;
}

export interface StandingRule {
  id: number;
  action: string;
  address: string;
  description: string;
  expires_at: number;
  daily_cap: number;
  uses_total: number;
  uses_today: number;
  last_used: number | null;
  active: boolean;
}

export interface OperatorRun {
  started: number;
  ms: number;
  ok: number;
  error: string;
  output: string;
}

export interface OperatorItem {
  id: string;
  name: string;
  enabled: boolean;
  schedule?: string;
  bot?: string;
  deliver?: string;
  paused?: boolean;
  paused_reason?: string | null;
  failures?: number;
  last_run?: OperatorRun | null;
  error?: string;
}

export interface DigestItem {
  id: number;
  kind: 'morning' | 'evening' | string;
  created_at: string;
  language: 'english' | 'hinglish' | 'hindi' | string;
  text: string;
  read_at: string | null;
}

export interface DigestSettings {
  language: 'english' | 'hinglish' | 'hindi';
  morning_enabled: boolean;
  morning_time: string;
  evening_enabled: boolean;
  evening_time: string;
}

export interface DigestResponse {
  latest: DigestItem | null;
  history: { id: number; kind: string; created_at: string; read_at: string | null; preview: string }[];
  settings: DigestSettings;
}

export interface IndexSource {
  last_run_s_ago: number | null;
  error: string | null;
  documents: number;
  backfill_done?: boolean;
}

export interface IndexStatus {
  enabled: boolean;
  sources: Record<string, IndexSource>;
  total_documents: number;
  chunks: number;
  size_mb: number;
  retention_days: number;
  backfill_days: number;
  encryption: string;
}

export interface RespondResponse {
  resolved: boolean;
  rule?: StandingRule | null;
}

export interface CommsThreadsResponse {
  threads: CommsThread[];
}

export interface CommsThread {
  thread: string;
  from_slug: string;
  to_slug: string;
  kind: string;
  preview: string;
  ts: string;
  n: number;
}

export interface CommsThreadMessagesResponse {
  messages: CommsMessage[];
}

export interface CommsMessage {
  id: number;
  ts: string;
  from_slug: string;
  to_slug: string;
  kind: 'ask' | 'reply' | 'tool' | 'result' | 'message' | 'conclusion';
  text: string;
}

export interface NotificationsResponse {
  unread: number | null;
}

export interface JasperEvent {
  id: string;
  kind: 'notification' | 'approval';
  type: string;
  title: string;
  body: string;
  created_at: string;
  tier?: number; // approvals only
}

export interface EventsResponse {
  events: JasperEvent[];
  cursor: string;
}

export interface FeatureCard {
  id: string;
  task: string;
  group?: string;
  status?: string;
  merge?: string | null;
  branch?: string;
  files: number;
  added: number;
  removed: number;
}

export interface FeatureDetail extends FeatureCard {
  report: string;
  files_changed: { path: string; added: number; removed: number }[];
  diff: string;
  diff_cut: boolean;
}

export interface PairedDevice {
  id: string;
  name: string;
  platform: string;
  created_at: string;
  last_seen: string | null;
  current: boolean;
}

export interface HealthCheck {
  name: string;
  label: string;
  ok: boolean | null;
  detail: string;
  fails: number;
  since: number;
  announced: boolean;
}

export interface HealthProblem {
  time: string;
  level: 'warning' | 'error';
  message: string;
  count: number;
}

export interface BoundaryFlow {
  id: string;
  name: string;
  destination: string;
  data: string;
  when: string;
  status: 'active' | 'configured' | 'off';
  risk: 'info' | 'notice' | 'warn';
  how_to_disable: string;
  detail: string;
}

export interface BoundaryReport {
  schema: number;
  summary: { flows: number; sending_now: number; warnings: number };
  flows: BoundaryFlow[];
}

export interface DiagnosticsResponse {
  checks: HealthCheck[];
  problems: HealthProblem[];
}

export interface ChatStreamRequest {
  text: string;
  slug: string;
  history: ChatHistoryItem[];
  attachments: Attachment[];
}

export interface ChatHistoryItem {
  role: 'user' | 'assistant';
  content: string;
}

export interface Attachment {
  name: string;
  mime: string;
  text?: string;
  uri?: string;
}

export interface VoiceTranscribeResponse {
  text: string;
}

export interface PushRegisterRequest {
  token: string;
}

export interface PushRegisterResponse {
  ok: true;
}

export type ChatEvent =
  | { t: 'speaker'; slug: string }
  | { t: 'delta'; slug: string; text: string }
  | { t: 'tool'; slug: string; name: string; label: string; status: 'running' | 'ok' | 'error'; result?: unknown; untrusted?: boolean }
  | { t: 'ui'; slug: string; kind: 'credentials' | 'oauth' | 'suggestions' | 'approval'; connector: string; items?: { name: string; why: string; status: string }[] }
  | { t: 'phase'; text: string }
  | { t: 'route'; slugs: string[]; source: string; confidence: number }
  | { t: 'done'; slug: string; usage: Record<string, unknown> }
  | { t: 'error'; slug?: string; message: string }
  | { t: string; [k: string]: unknown };

export interface StoredCredentials {
  baseUrl: string;
  deviceId: string;
  deviceSecret: string;
  cfAccessClientId?: string;
  cfAccessClientSecret?: string;
}

export interface ConnectorItem {
  id: string;
  name: string;
  description: string;
  category: string;
  logo_key: string;
  connected: boolean;
  status: 'added' | 'available' | 'needs_attention';
  tier_summary: 'read' | 'read_write' | 'sensitive';
}

export interface ConnectorsResponse {
  featured: ConnectorItem[];
  team: ConnectorItem[];
  all: ConnectorItem[];
}

export interface HandsEvent {
  t: number;
  kind: string;
  text: string;
}

export interface HandsRunInfo {
  id?: string;
  task: string;
  state: 'starting' | 'running' | 'done' | 'stopped' | 'failed' | 'awaiting_approval' | string;
  status?: string;
  summary?: string;
  error?: string | null;
  actions?: number;
  turns?: number;
  awaiting?: { line: string; reason: string } | null;
  events?: HandsEvent[];
}

/** Computer control ("Control my PC"): what the phone may see and do. Turning it on is desktop-only. */
export interface HandsStatus {
  available: boolean;
  unavailable_reason: string;
  enabled: boolean;
  phone_start: boolean;
  ready_to_start: boolean;
  screen_goes_to: string | null;
  runs_today: number;
  daily_cap: number;
  run: HandsRunInfo | null;
  pending: HandsRunInfo | null;
  last: HandsRunInfo | null;
}
