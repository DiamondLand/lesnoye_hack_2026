export interface User {
  id: number;
  email: string;
  display_name: string | null;
  bio: string | null;
  home_region_code: string | null;
  has_avatar: boolean;
  telegram_id: number | null;
  has_password: boolean;
  created_at: string;
}
export interface Session {
  access_token: string;
  expires_at: string;
  user: User;
}
export interface Place {
  place_id: string | null;
  kind: 'region' | 'city' | 'landmark' | 'custom';
  name: string;
  latitude: number;
  longitude: number;
  region_code: string;
  city_id: string | null;
}
export interface Visit extends Place {
  id: number;
  visited_on: string;
  planned: boolean;
  trip_id: number | null;
  position: number;
  memory: string | null;
  emotions: string[];
  rating: number | null;
  photo_ids: number[];
  version: number;
}
export interface Trip {
  id: number;
  title: string;
  description: string | null;
  created_at: string;
  transport_modes: Record<string, TransportMode>;
}
export type TransportMode = 'auto' | 'car' | 'plane' | 'boat';
export interface RouteLeg {
  from_visit_id: number;
  to_visit_id: number;
  requested_mode: TransportMode;
  mode: Exclude<TransportMode, 'auto'>;
  status: 'routed' | 'planned' | 'suggested' | 'unavailable';
  message: string;
  distance_m: number | null;
  duration_s: number | null;
  sections: { mode: Exclude<TransportMode, 'auto'>; coordinates: [number, number][] }[];
}
export interface Route extends Trip {
  visits: Visit[];
}
export interface Region {
  region_code: string;
  name: string;
  district: string;
  visited: boolean;
  first_visit: string | null;
  color: string;
}
export interface MapData {
  regions: Region[];
  timeline: (Place & { id: number; visited_on: string; trip_id: number | null })[];
}
export interface Stats {
  visits: number;
  cities: number;
  regions: number;
  total_regions: number;
  landmarks: number;
  custom_places: number;
  country_percent: number;
  level: string;
  next_level_regions: number | null;
  districts: { name: string; visited: number; total: number; percent: number }[];
  years: { year: number; visits: number; new_regions: number }[];
}
export interface Achievement {
  key: string;
  name: string;
  description: string;
  current: number;
  target: number;
  unlocked: boolean;
  seen: boolean;
  unlocked_at: string | null;
}
export interface Collection {
  key: string;
  name: string;
  visited: number;
  total: number;
  completed: boolean;
  items: Place[];
  visited_ids: string[];
}
export interface Photo {
  id: number;
  visit_id: number | null;
  latitude: number | null;
  longitude: number | null;
  taken_at: string | null;
  suggestion: { region: Place | null; city: Place | null; landmark: Place | null } | null;
}
export interface Stamp {
  place: Place;
  opened_on: string;
}
export interface Settings {
  language: string;
  map_theme: 'dark' | 'light' | 'system';
  email_notifications: boolean;
  private_profile: boolean;
}
export interface AuthSession {
  id: number;
  current: boolean;
  user_agent: string | null;
  ip: string | null;
  created_at: string;
  last_used_at: string | null;
}
