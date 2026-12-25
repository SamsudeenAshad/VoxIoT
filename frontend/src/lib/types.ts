export type PipelineStage =
  | "sleeping"
  | "idle"
  | "listening"
  | "transcribing"
  | "retrieving"
  | "thinking"
  | "synthesizing"
  | "speaking"
  | "error";

export type AudioRouteMode = "laptop_bridge" | "hybrid_esp32_spk" | "esp32_i2s";

export interface ModuleInfo {
  id: string;
  name: string;
  kind: string;
  attached: boolean;
  enabled: boolean;
  status: "online" | "offline" | "not_attached" | "disabled" | "error";
  details?: Record<string, unknown>;
}

export interface DeviceInfo {
  id: string;
  name: string;
  kind: string;
  status: string;
  enabled: boolean;
  firmware_version?: string;
  transport?: string;
  last_seen?: string;
  metrics?: Record<string, unknown>;
  modules: ModuleInfo[];
}

export interface PipelineStatus {
  stage: PipelineStage;
  turn_id?: string;
  detail?: string;
  updated_at: string;
  latency_ms?: Record<string, number>;
  active_clients: number;
}

export interface Citation {
  source_type: string;
  concept_id: string;
  title: string;
  snippet?: string;
  score?: number;
}

export interface TurnRecord {
  turn_id: string;
  session_id: string;
  role: "user" | "assistant";
  text: string;
  source?: string;
  citations?: Citation[];
  latency_ms?: Record<string, number>;
  created_at: string;
}

export interface StateSnapshot {
  audio_route_mode: AudioRouteMode;
  pipeline: PipelineStatus;
  devices: DeviceInfo[];
  recent_turns: TurnRecord[];
}

export interface Envelope<T = Record<string, unknown>> {
  type: string;
  ts: string;
  source?: string;
  session_id?: string;
  turn_id?: string;
  payload: T;
}

export interface OKFFileNode {
  path: string;
  concept_id: string;
  reserved: boolean;
  type: string;
  title: string;
  description: string;
  tags: string[];
  links: string[];
}

export interface OKFTreeSummary {
  root: string;
  valid: boolean;
  issue_count: number;
  issues: { path: string; severity: string; message: string }[];
  files: OKFFileNode[];
}
