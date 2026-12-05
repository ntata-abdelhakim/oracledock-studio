export interface ContainerState {
  name: string;
  id?: string | null;
  exists: boolean;
  status: string;
  health: string;
  started_at: string | null;
  uptime_seconds: number | null;
  image: string | null;
  error: string | null;
}

export interface VolumeState {
  name: string;
  exists: boolean;
  mountpoint: string | null;
}

export interface LegacyContainer {
  name: string;
  status: string;
  exit_code: number | null;
  oom: boolean;
}

export interface TableInfo {
  name: string;
  rows: number | null;
  columns: number;
  size_bytes: number;
}

export interface DatabaseInfo {
  connected: boolean;
  version: string | null;
  schema: string;
  tables: TableInfo[];
  total_rows: number;
  schema_size_bytes: number;
  active_sessions: number | null;
  quota: { tablespace: string; bytes: number; max_bytes: number }[];
  latency_ms: number;
  error: string | null;
}

export interface Status {
  generated_at: string;
  app: { name: string; version: string; time: string };
  container: ContainerState;
  database: DatabaseInfo;
  volume: VolumeState;
  legacy: LegacyContainer[];
  disk: { free_bytes: number; total_bytes: number; free_gb: number };
  endpoint: { host: string; port: number; service: string };
  errors: string[];
}

export interface AuditEvent {
  id: number;
  ts: string;
  action: string;
  status: string;
  detail: string;
  prev_hash: string | null;
  hash: string | null;
  sig?: string | null;
  key_id?: string | null;
}

export interface AuditPage {
  events: AuditEvent[];
  total: number;
  limit: number;
  offset: number;
  filters: { action: string | null; status: string | null; since: string | null };
  actions: string[];
  statuses: string[];
}

export interface AuditVerification {
  valid: boolean;
  checked: number;
  legacy: number;
  anchored: boolean;
  anchor: { seq: number; ts: string; hash: string } | null;
  chain_head: string | null;
  broken_at: number | null;
  reason: string | null;
  generated_at: string;
  note: string;
  chain_valid?: boolean;
  signed?: number;
  unsigned?: number;
  unsigned_after_signed_from?: number;
  signed_from?: number | null;
  signatures_valid?: boolean;
  signing_available?: boolean;
  signing_error?: string | null;
  signature_broken_at?: number | null;
  signature_reason?: string | null;
  policy_error?: string | null;
  key_id?: string | null;
  key_fingerprint?: string | null;
}

export type JobStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled" | "interrupted";

export interface RestoreTableProof {
  name: string;
  source_rows: number | null;
  target_rows: number | null;
  match: boolean;
}

export interface RestoreManifest {
  format: string;
  derived_from?: string | null;
  ok: boolean;
  source: string | null;
  target: string | null;
  dump: string | null;
  replace: boolean | null;
  verified_at: string | null;
  source_tables: number | null;
  target_tables: number | null;
  verified_tables: number | null;
  source_rows: number | null;
  target_rows: number | null;
  rows_matched: boolean | null;
  missing_tables: string[];
  extra_tables: string[];
  row_mismatches: string[];
  tables: RestoreTableProof[];
  log?: string | null;
  error?: string | null;
}

export interface JobResult {
  type: string;
  ok: boolean;
  status?: JobStatus;
  summary?: string;
  timed_out?: boolean;
  duration_ms?: number;
  exit_code?: number | null;
  dump?: {
    name: string | null;
    bytes: number | null;
    checksum: string | null;
    log: string | null;
  };
  manifest?: RestoreManifest | null;
  target?: string | null;
}

export interface Job {
  id: string;
  kind: string;
  params: Record<string, unknown>;
  status: JobStatus;
  exit_code: number | null;
  output: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  result: JobResult | null;
}

export type ChecksumState = "verified" | "mismatch" | "missing" | "unreadable";

export interface Dump {
  name: string;
  size_bytes: number;
  modified: string;
  checksum: string | null;
  checksum_verified: boolean | null;
  checksum_state: ChecksumState;
  download_url: string;
}

export interface RestoreLog {
  name: string;
  size_bytes: number;
  modified: string;
  summary: string;
  ok: boolean;
  source: string;
  manifest: RestoreManifest | null;
}

export type ScheduleKind = "interval" | "daily" | "weekly";
export type CatchUpMode = "run" | "skip";

export interface BackupSchedule {
  id: number;
  name: string;
  kind: ScheduleKind;
  interval_hours: number;
  run_at: string | null;
  days_of_week: number[];
  enabled: boolean;
  retention_keep: number;
  history_keep: number | null;
  auto_prune: boolean;
  catch_up: CatchUpMode;
  next_run_at: string | null;
  last_run_at: string | null;
  last_finished_at: string | null;
  last_status: string | null;
  last_job_id: string | null;
  last_summary: string | null;
  created_at: string;
  updated_at: string;
}

export interface SchedulePayload {
  name?: string;
  kind?: ScheduleKind;
  interval_hours?: number;
  run_at?: string | null;
  days_of_week?: number[];
  enabled?: boolean;
  retention_keep?: number;
  history_keep?: number | null;
  auto_prune?: boolean;
  catch_up?: CatchUpMode;
  next_run_at?: string | null;
}

export interface SchedulerState {
  running: boolean;
  pending_jobs: { job_id: string; schedule_id: number; schedule: string }[];
  pending_job_id: string | null;
  lock_contended: boolean;
  last_error: string | null;
}

export interface DiskGuard {
  ok: boolean;
  free_gb: number | null;
  min_free_gb: number;
}

export interface RetentionHistoryPlan {
  restore_logs: {
    total: number;
    keep: number;
    delete: {
      name: string;
      size_bytes: number;
      modified: string;
      manifest: string | null;
    }[];
    delete_bytes: number;
  };
  jobs: { finished: number; keep: number; delete_count: number };
}

export interface RetentionHistoryResult {
  restore_logs_deleted: string[];
  restore_logs_deleted_count: number;
  jobs_deleted: number;
  freed_bytes: number;
  errors: string[];
}

export interface RetentionPreview {
  keep: number;
  directory: string;
  total_dumps: number;
  verified: number;
  protected: { name: string; reason: string; size_bytes: number }[];
  keep_names: string[];
  delete: { name: string; size_bytes: number; modified: string; checksum: string | null }[];
  delete_bytes: number;
  safe: boolean;
  history?: RetentionHistoryPlan | null;
}

export interface RetentionApply extends Omit<RetentionPreview, "history"> {
  deleted: string[];
  deleted_count: number;
  trashed_count?: number;
  trash_dir?: string | null;
  trash_purged?: { removed: number; freed_bytes: number; days: number };
  errors: string[];
  freed_bytes: number;
  history?: RetentionHistoryResult | null;
}


export interface AcceptanceItem {
  id: string;
  label: string;
  status: "pass" | "pending" | "fail";
  detail: string;
}

export interface Acceptance {
  items: AcceptanceItem[];
  summary: { passed: number; total: number };
  test_source: string | null;
  dumps: number;
}

export interface TableColumn {
  name: string;
  type: string;
  length: number | null;
  precision: number | null;
  scale: number | null;
  nullable: boolean;
  default: string | null;
  position: number;
}

export interface TableConstraint {
  name: string;
  type: string;
  status: string;
  condition: string | null;
  referenced_constraint: string | null;
  columns: string[];
}

export interface TableIndex {
  name: string;
  unique: boolean;
  status: string;
  type: string;
  columns: string[];
}

export interface TableDetail {
  table: TableInfo;
  columns: TableColumn[];
  constraints: TableConstraint[];
  indexes: TableIndex[];
}

export interface DataColumn {
  name: string;
  type: string;
}

export interface DataPage {
  table: string;
  columns: DataColumn[];
  rows: Record<string, unknown>[];
  page: number;
  page_size: number;
  total: number;
  pages: number;
  order_by: string;
  order_dir: "asc" | "desc";
}

export interface SqlResult {
  sql: string;
  columns: DataColumn[];
  rows: Record<string, unknown>[];
  row_count: number;
  truncated: boolean;
  duration_ms: number;
  max_rows: number;
}

export interface QueryHistory {
  id: number;
  ts: string;
  sql_text: string;
  duration_ms: number;
  row_count: number;
  status: string;
  error: string | null;
}

export interface SettingsInfo {
  app: { name: string; version: string };
  connection: {
    host: string;
    port: number;
    service: string;
    schema: string;
    password_configured: boolean;
  };
  environment: { key: string; value: string; secret: boolean }[];
  paths: Record<string, string>;
  safety: string[];
}

export type HealthStatus = "pass" | "warn" | "fail" | "unknown";

export interface HealthCheck {
  id: string;
  label: string;
  status: HealthStatus;
  detail: string;
  source: string;
  duration_ms: number | null;
  checked_at: string;
  data: Record<string, unknown>;
}

export interface HealthSnapshot {
  generated_at: string;
  overall: HealthStatus;
  summary: {
    pass: number;
    warn: number;
    fail: number;
    unknown: number;
    total: number;
  };
  checks: HealthCheck[];
  environment: {
    docker_available: boolean;
    docker_server_version: string | null;
    database_connected: boolean;
    database_pdb: string | null;
    database_version: string | null;
    schema: string;
  };
  duration_ms: number;
}

export interface FingerprintModule {
  path: string;
  bytes: number;
  sha256: string;
}

export interface Fingerprint {
  generated_at: string;
  fingerprint_id: string;
  host: {
    system: string;
    node: string;
    release: string;
    version: string;
    machine: string;
    python: string;
    python_implementation: string;
    processor: string | null;
  };
  project: {
    root: string;
    app_name: string;
    app_version: string;
  };
  image: {
    reference: string | null;
    digest: string | null;
    pinned: boolean;
    error: string | null;
  };
  docker: {
    engine_available: boolean;
    server_version: string | null;
    engine_error: string | null;
    compose_version: string | null;
    compose_error: string | null;
    container: {
      name: string;
      id: string | null;
      image: string | null;
      status: string | null;
      health?: string | null;
    };
    volume: {
      name: string;
      exists: boolean;
      mountpoint: string | null;
    };
    snapshot_error: string | null;
  };
  oracle: {
    connected: boolean;
    version: string | null;
    pdb: string | null;
    db_name: string | null;
    schema: string;
    tables: number | null;
    error: string | null;
  };
  git: {
    available: boolean;
    branch: string | null;
    commit: string | null;
    commit_short: string | null;
    dirty: boolean | null;
    changed_files: number | null;
    error: string | null;
  };
  initialization: {
    count: number;
    combined_sha256: string | null;
    modules: FingerprintModule[];
    error?: string | null;
  };
  config: {
    env_file: boolean;
    env_example: boolean;
    compose: boolean;
    password_configured: boolean;
    loopback_bind: boolean;
  };
  endpoint: {
    host: string;
    port: number;
    service: string;
    schema: string;
  };
  duration_ms: number;
}

export interface LogPayload {
  source: string;
  name?: string;
  lines: string[];
  error: string | null;
}

export interface PingResult {
  ok: boolean;
  latency_ms: number;
  dsn: string;
  schema: string;
}
