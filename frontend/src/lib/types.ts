/** Kiểu dữ liệu khớp 1-1 với schemas backend (app/schemas/itinerary.py, weather.py). */

export type SessionName = "MORNING" | "AFTERNOON" | "EVENING";
export type PlaceCategory = "ATTRACTION" | "RESTAURANT" | "CAFE" | "NIGHTLIFE";
export type WeatherTag = "INDOOR" | "OUTDOOR" | "COVERED";
export type CostTier = "FREE" | "BUDGET" | "MODERATE" | "LUXURY";
export type TravelGroupType = "SOLO" | "COUPLE" | "FAMILY" | "FRIENDS";
export type Pace = "relaxed" | "balanced" | "packed";
export type TransitMode = "WALK" | "MOTORBIKE" | "TAXI";
export type BudgetStatus = "WITHIN" | "TIGHT" | "OVER";
export type GeneratedBy = "AI" | "FALLBACK";
export type RecalcMode = "ai" | "fast";

export interface Destination {
  slug: string;
  name: string;
  center_lat: number;
  center_lng: number;
  default_daily_transit_vnd: number;
  place_count: number;
}

export interface SessionWeather {
  session: SessionName;
  start: string;
  end: string;
  hours_count: number;
  avg_temperature_c: number | null;
  min_temperature_c: number | null;
  max_temperature_c: number | null;
  avg_precipitation_probability: number | null;
  max_precipitation_probability: number | null;
  worst_weather_code: number | null;
  prefer_indoor: boolean;
}

export interface DailyWeather {
  date: string;
  status: "FORECAST" | "UNAVAILABLE";
  sessions: SessionWeather[];
}

export interface TransitFromPrev {
  mode: TransitMode;
  distance_km: number;
  duration_mins: number;
  vehicles: number;
  cost_vnd: number;
}

export interface Activity {
  slot_id: string;
  order: number;
  session: SessionName;
  start_time: string;
  end_time: string;
  duration_mins: number;
  place_id: string;
  name: string;
  category: PlaceCategory;
  weather_tag: WeatherTag;
  is_indoor: boolean;
  lat: number;
  lng: number;
  address: string | null;
  rating: number | null;
  cost_tier: CostTier;
  cost_per_person_vnd: number;
  cost_total_vnd: number;
  reason_to_visit: string;
  is_locked: boolean;
  maps_url: string;
  transit_from_prev: TransitFromPrev | null;
}

export interface Day {
  day_index: number;
  date: string;
  weekday: string;
  theme: string;
  weather_forecast: DailyWeather;
  activities: Activity[];
  activities_total_vnd: number;
  transit_total_vnd: number;
  day_total_vnd: number;
}

export interface CostBreakdown {
  activities_vnd: number;
  food_vnd: number;
  tickets_vnd: number;
  transit_vnd: number;
  accommodation_vnd: number;
  total_vnd: number;
}

export interface TripSummary {
  destination: { slug: string; name: string };
  start_date: string;
  end_date: string;
  num_days: number;
  num_travelers: number;
  travel_group_type: TravelGroupType;
  pace: Pace;
  accommodation_per_room_night_vnd: number;
  budget_target_vnd: number;
  estimated_total_vnd: number;
  per_person_vnd: number;
  remaining_vnd: number;
  budget_status: BudgetStatus;
  cost_breakdown: CostBreakdown;
  generated_by: GeneratedBy;
  model_name: string | null;
  prompt_version: string;
  pricing_version: string;
  general_tips: string[];
}

export interface PlanWarning {
  code: string;
  message: string;
  date: string | null;
  slot_id: string | null;
}

export interface BudgetAdjustment {
  level: number;
  action: string;
  date: string;
  session: SessionName;
  before: string;
  after: string;
  saving_vnd: number;
}

export interface Itinerary {
  share_code: string;
  share_url: string;
  owner_token: string | null;
  forked_from: string | null;
  trip_summary: TripSummary;
  days: Day[];
  budget_adjustments: BudgetAdjustment[];
  warnings: PlanWarning[];
  created_at: string;
  updated_at: string | null;
}

export interface GenerateRequest {
  destination_slug: string;
  start_date: string;
  end_date: string;
  num_travelers: number;
  travel_group_type: TravelGroupType;
  budget_target_vnd: number;
  accommodation_per_room_night_vnd: number;
  pace: Pace;
}

export interface SlotReplacement {
  slot_id: string;
  place_id: string;
}

export interface RecalculateRequest {
  budget_target_vnd?: number | null;
  locked_slot_ids?: string[] | null;
  replacements?: SlotReplacement[];
  mode?: RecalcMode;
  keep_unlocked?: boolean;
}

export interface Alternative {
  place_id: string;
  name: string;
  category: PlaceCategory;
  weather_tag: WeatherTag;
  is_indoor: boolean;
  lat: number;
  lng: number;
  address: string | null;
  rating: number | null;
  cost_tier: CostTier;
  cost_per_person_vnd: number;
  cost_delta_total_vnd: number;
  distance_km: number;
  avg_duration_mins: number;
  short_description: string | null;
  maps_url: string;
}

export interface AlternativesResponse {
  share_code: string;
  slot_id: string;
  date: string;
  session: SessionName;
  current_place_id: string;
  radius_km: number;
  alternatives: Alternative[];
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
    request_id?: string;
  };
}
