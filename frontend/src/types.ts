export interface WheelArray {
  fl: number;
  fr: number;
  rl: number;
  rr: number;
}

export interface TelemetryFrame {
  timestamp: number;
  track_name: string;
  layout_name: string;
  car_name: string;
  lap_number: number;
  completed_laps: number;
  lap_time_current: number;
  lap_time_previous: number;
  lap_time_best: number;
  time_delta_best: number;
  track_length: number;
  lap_distance: number;
  lap_distance_fraction: number;
  pos_x: number;
  pos_z: number;
  car_speed_kph: number;
  throttle: number;
  brake: number;
  steer_input: number;
  gear: number;
  rpm: number;
  max_rpm: number;
  abs_active: boolean;
  tc_active: boolean;
  lat_g: number;
  long_g: number;
  tire_temp_center: WheelArray;
  tire_temp_optimal: WheelArray;
  tire_temp_hot: WheelArray;
  tire_wear: WheelArray;
  brake_temp: WheelArray;
  fuel_left: number;
  fuel_capacity: number;
  fuel_per_lap: number;
  position: number;
  num_cars: number;
  time_delta_front: number;
  time_delta_behind: number;
  player_name?: string;
  position_class?: number;
  track_sector?: number;
  pit_limiter?: boolean;
  tire_wear_available?: boolean;
}

export type StrategyMode = 'PUSH' | 'MANAGE' | 'CONSERVE' | 'BOX';

export interface StrategyState {
  mode: StrategyMode;
  headline: string;
  reasons: string[];
  fuel_left_l: number;
  fuel_per_lap_l: number;
  laps_remaining_on_fuel: number;
  fuel_save_target_l_per_lap: number;
  tire_wear_pct: WheelArray;
  tire_deg_pct_per_lap: WheelArray;
  tire_temp_status: Record<string, string>;
  gap_front_s: number | null;
  gap_front_trend_s_per_lap: number | null;
  gap_behind_s: number | null;
  gap_behind_trend_s_per_lap: number | null;
}

export interface RivalCar {
  slot_id: number;
  driver_name: string;
  car_number: number;
  class_id: number;
  position: number;
  position_class: number;
  is_player: boolean;
  same_class: boolean;
  completed_laps: number;
  lap_distance_m: number;
  pos_x: number;
  pos_z: number;
  speed_kph: number;
  gap_to_player_s: number | null;
  gap_to_leader_s: number | null;
  gap_mode: 'on_track_race' | 'leaderboard_best_lap' | 'distance_estimate';
  closing_rate_s_per_lap: number | null;
  gap_trend: 'closing' | 'opening' | 'steady' | 'unknown';
  est_laps_to_catch: number | null;
  relative_distance_m: number;
  last_lap_s: number | null;
  best_lap_s: number | null;
  pace_delta_vs_player_s: number | null;
  tire_compound_front: string;
  tire_compound_rear: string;
  in_pitlane: boolean;
  num_pitstops: number;
  has_penalty: boolean;
  penalty_label: string | null;
  lapped_relation: 'same_lap' | 'lapping_player' | 'lapped_by_player';
}

export interface RivalsSummary {
  total_cars: number;
  class_cars: number;
  player_slot_id: number;
  player_position: number;
  player_position_class: number;
  session_gap_mode: 'on_track_race' | 'leaderboard_best_lap' | 'distance_estimate';
  gap_to_leader_s: number | null;
  gap_to_class_leader_s: number | null;
  car_ahead: RivalCar | null;
  car_behind: RivalCar | null;
  battle_status: 'clear' | 'hunting' | 'under_pressure' | 'side_by_side' | 'blue_flag_traffic';
  battle_headline: string | null;
  nearby_traffic: RivalCar[];
  relative_cars: RivalCar[];
  standings: RivalCar[];
}

export interface FlagState {
  green: boolean;
  yellow: boolean;
  sector_yellows: boolean[];
  closest_yellow_dist_m: number | null;
  blue: boolean;
  white: boolean;
  black: boolean;
  black_and_white: number;
  black_and_white_reason: string | null;
  checkered: boolean;
}

export interface WeatherConditionsState {
  telemetry_weather_available: boolean;
  sensor_availability: Record<string, boolean>;
  air_temp_c: number | null;
  track_temp_c: number | null;
  rain_intensity: number | null;
  wind_kph: number | null;
  thermal_proxy_summary: string;
  vision_lighting: 'bright_day' | 'overcast' | 'low_sun' | 'dim' | 'unknown';
  vision_visibility: 'clear' | 'glare' | 'hazy' | 'unknown';
  vision_surface_cue: string | null;
  vision_summary: string | null;
  vision_updated_at: number | null;
  provenance: 'telemetry_only' | 'telemetry_plus_vision' | 'unavailable';
}

export interface SessionConditions {
  session_type: string;
  session_phase: string;
  session_length_format: string;
  session_time_remaining_s: number | null;
  laps_total: number | null;
  laps_remaining: number | null;
  estimated_laps_remaining: number | null;
  flags: FlagState;
  pit_window_status: string;
  pit_speed_limit_kph: number | null;
  pit_limiter_active: boolean;
  cut_track_warnings: number;
  incident_points: number | null;
  max_incident_points: number | null;
  lap_valid_state: string;
  active_penalties: string[];
  active_penalty: string | null;
  brake_water_left_l: number | null;
  player_tire_compound_front: string;
  player_tire_compound_rear: string;
  wheel_surface: Record<string, string>;
  off_track_wheels: number;
  damage_pct: Record<string, number | null>;
  headlights: string;
  weather: WeatherConditionsState;
}

export type VisionGuardState =
  | 'disabled'
  | 'active_raceroom'
  | 'paused_not_raceroom'
  | 'raceroom_not_running'
  | 'raceroom_minimized'
  | 'raceroom_cloaked'
  | 'window_too_small'
  | 'process_query_failed'
  | 'paused_in_menus'
  | 'paused_not_driving'
  | 'focus_lost_mid_capture'
  | 'capture_black_frame_hint_borderless'
  | 'capture_vr_monitor_view_off'
  | 'capture_failed'
  | 'unsupported_platform';

export interface VisionConfig {
  enabled: boolean;
  passive_enabled: boolean;
  passive_interval_s: number;
  passive_on_track_only: boolean;
  min_speed_kph: number;
  model: string;
  require_foreground: boolean;
  speak_passive_insights: boolean;
}

export interface VisionAuditEntry {
  timestamp: number;
  trigger: 'passive' | 'manual' | 'radio';
  allowed: boolean;
  state: VisionGuardState;
  reason: string;
  verified_process: string | null;
  latency_ms: number | null;
}

export interface VisionStatus {
  guard_state: VisionGuardState;
  guard_reason: string;
  capture_allowed: boolean;
  verified_process: string | null;
  analyzing: boolean;
  ollama_online: boolean;
  ollama_vision_ready: boolean;
  model_supports_vision: boolean | null;
  available_vision_models: string[];
  last_capture_at: number | null;
  last_error: string | null;
  audit_log: VisionAuditEntry[];
  config: VisionConfig;
}

export interface VisionEvaluation {
  id: string;
  timestamp: number;
  trigger: 'passive' | 'manual' | 'radio';
  lap_number: number;
  lap_distance_m: number;
  corner_name: string | null;
  driving_score: number | null;
  driving_line_rating: string;
  apex_verdict: string;
  entry_line: string;
  apex_note: string;
  exit_usage: string;
  curb_usage: string;
  track_limits_status: string;
  track_limits_note: string;
  traffic_assessment: string;
  consistency_note: string;
  coaching_tip: string;
  visual_lighting: string;
  visual_visibility: string;
  observed_conditions: string | null;
  confidence: number;
  model: string;
  latency_ms: number;
  verified_process: string;
}

export interface CornerMetrics {
  corner_id: number;
  name: string;
  lap_number: number;
  entry_speed_kph: number;
  min_speed_kph: number;
  exit_speed_kph: number;
  brake_point_m: number | null;
  peak_brake_pct: number;
  trail_brake_score: number;
  delta_vs_best_s: number;
  entry_delta_s: number;
  mid_delta_s: number;
  exit_delta_s: number;
  brake_point_diff_m: number | null;
  min_speed_diff_kph: number;
  front_lockup: boolean;
  rear_wheelspin: boolean;
  oversteer_corrections: number;
}

export interface LapSummary {
  session_id: string;
  lap_number: number;
  lap_time_s: number;
  valid: boolean;
  is_best: boolean;
  fuel_used_l: number;
  avg_tire_temp_c: WheelArray;
  end_tire_wear_pct: WheelArray;
  corners: CornerMetrics[];
}

export interface RadioEvent {
  id: string;
  timestamp: number;
  speaker: 'driver' | 'engineer' | 'system';
  priority: 'critical' | 'tactical' | 'coaching' | 'chat';
  category?: 'strategy' | 'coaching' | 'rival' | 'conditions' | 'vision' | 'chat';
  text: string;
  lap_number: number;
}

export interface DistanceSample {
  dist_m: number;
  elapsed_s: number;
  speed_kph: number;
  throttle: number;
  brake: number;
  steer: number;
  gear: number;
  lat_g: number;
  long_g: number;
  pos_x: number;
  pos_z: number;
  delta_s: number;
}

export interface TrackPoint {
  x: number;
  z: number;
  d: number;
}

export interface LiveSnapshot {
  session_id: string | null;
  source_status?: { source: string; connected: boolean };
  frame: TelemetryFrame | null;
  strategy: StrategyState;
  rivals?: RivalsSummary;
  conditions?: SessionConditions;
  vision_status?: VisionStatus;
  vision_history?: VisionEvaluation[];
  latest_corners: CornerMetrics[];
  completed_laps: LapSummary[];
  live_trace?: DistanceSample[];
  ref_trace?: DistanceSample[];
  track_path: TrackPoint[];
  ptt_active: boolean;
  radio_events?: RadioEvent[];
}
