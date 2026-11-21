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
  speaker: 'driver' | 'engineer';
  priority: 'critical' | 'tactical' | 'coaching' | 'chat';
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
  latest_corners: CornerMetrics[];
  completed_laps: LapSummary[];
  track_path: TrackPoint[];
  ptt_active: boolean;
  radio_events?: RadioEvent[];
}
