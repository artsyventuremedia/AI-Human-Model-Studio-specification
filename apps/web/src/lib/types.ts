/** Domain types mirroring services/api/app/serializers.py (responses are untyped in the OpenAPI spec). */

export interface Timestamped {
  id: string;
  created_at: string;
  updated_at: string;
}

export interface OrgMembership {
  id: string;
  name: string;
  slug: string;
  role: "owner" | "admin" | "member" | "viewer";
  plan: string;
  is_personal: boolean;
}

export interface UserSettingsData {
  theme: "dark" | "light";
  default_candidates: number;
  default_resolution: string;
  advanced_mode: boolean;
  preferences: Record<string, unknown>;
}

export interface User extends Timestamped {
  email: string;
  full_name: string;
  is_active: boolean;
  is_suspended: boolean;
  suspension_reason: string | null;
  roles: string[];
  permissions?: string[];
  settings?: UserSettingsData;
  organizations?: OrgMembership[];
  active_org_id?: string;
  org_role?: string;
  mfa_enabled?: boolean;
  last_login_at?: string | null;
}

export interface AuthResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user: User;
  org_id?: string;
}

export type JobStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled" | "blocked";

export interface ImageQuality {
  nsfw_score?: number;
  identity_similarity?: number;
  garment?: { delta_e?: number; ssim?: number; passed?: boolean };
  flags?: string[];
  [k: string]: unknown;
}

export interface ImageAsset extends Timestamped {
  job_id: string | null;
  model_id: string | null;
  project_id: string | null;
  parent_image_id: string | null;
  url: string;
  thumbnail_url: string;
  storage_key: string;
  width: number;
  height: number;
  size_bytes: number;
  seed: number | null;
  kind: "image";
  review_status?: "unreviewed" | "approved" | "rejected";
  is_favorite: boolean;
  ai_generated: boolean;
  quality: ImageQuality;
  tags: string[];
  meta: Record<string, unknown>;
}

export interface JobParameters {
  prompt: string;
  negative_prompt: string;
  user_prompt: string;
  width: number;
  height: number;
  steps: number;
  guidance_scale: number;
  seed: number | null;
  num_images: number;
  strength: number | null;
  attributes: Record<string, unknown>;
  extra: Record<string, unknown>;
}

export interface Job extends Timestamped {
  job_type: string;
  status: JobStatus;
  priority: number;
  progress: number;
  message: string;
  error: string | null;
  worker_id: string | null;
  attempts: number;
  owner_id: string;
  project_id: string | null;
  model_id: string | null;
  photoshoot_id: string | null;
  started_at: string | null;
  finished_at: string | null;
  result: Record<string, unknown>;
  parameters: JobParameters | null;
  images?: ImageAsset[];
  pool?: string;
  execution_mode?: string;
  edit_id?: string;
}

export interface Category extends Timestamped {
  slug: string;
  name: string;
  description: string;
  is_builtin: boolean;
  prompt_template: string;
  negative_prompt: string;
  default_attributes: Record<string, string>;
}

export interface Reference extends Timestamped {
  url: string;
  storage_key: string;
  view: string;
  expression: string;
  is_primary: boolean;
  approved: boolean;
  source: string;
  real_person: boolean;
  consent_id: string | null;
}

export interface ModelVersion extends Timestamped {
  version: number;
  snapshot: Record<string, unknown>;
  note: string;
}

export interface ModelProfile extends Timestamped {
  model_code: string;
  name: string;
  gender: "female" | "male";
  status: "draft" | "active" | "archived";
  category_id: string | null;
  project_id: string | null;
  attributes: Record<string, unknown>;
  base_prompt: string;
  negative_prompt: string;
  seed: number | null;
  identity_strength: number;
  has_lora: boolean;
  auto_train?: boolean;
  reference_candidates?: number;
  lora_trigger: string | null;
  lora_scale: number;
  current_version: number;
  tags: string[];
  duplicated_from_id: string | null;
  cover_url: string | null;
  references?: Reference[];
  versions?: ModelVersion[];
  identity_report?: Record<string, number | string>;
  is_favorite?: boolean;
}

export interface Consent extends Timestamped {
  subject_name: string;
  subject_is_adult: boolean;
  scope: string;
  has_document: boolean;
  verified: boolean;
  revoked: boolean;
  expires_at: string | null;
  owner_id: string;
}

export interface Project extends Timestamped {
  name: string;
  description: string;
  archived: boolean;
  saved_settings: Record<string, unknown>;
  tags: string[];
  revision: number;
  revision_log: { rev: number; action: string; by?: string; at: string }[];
  asset_count?: number;
  image_count?: number;
  model_count?: number;
  folders?: Folder[];
}

export interface Folder {
  id: string;
  name: string;
  parent_id: string | null;
}

export interface ProjectAsset {
  id: string;
  folder_id: string | null;
  kind: string;
  tags: string[];
  note: string;
  created_at: string;
  image: ImageAsset | null;
  upload_url: string | null;
}

export interface Product extends Timestamped {
  name: string;
  sku: string | null;
  category: string;
  image_url: string;
  cutout_url: string | null;
  image_key: string;
  cutout_key: string | null;
  extra_views: Record<string, string>;
  color_profile: { dominant?: { rgb: number[]; share: number }[] };
  description: string;
  tags: string[];
  project_id: string | null;
  visuals?: ImageAsset[];
  cutout_job_id?: string | null;
}

export interface Outfit {
  id: string;
  name: string;
  description: string;
  product_ids: string[];
  style_tags: string[];
  created_at?: string;
}

export interface Photoshoot extends Timestamped {
  name: string;
  scene: string;
  settings: Record<string, unknown>;
  status: string;
  model_id: string | null;
  project_id: string | null;
  campaign_id: string | null;
  jobs?: Job[];
  images?: ImageAsset[];
}

export interface Influencer extends Timestamped {
  name: string;
  handle: string | null;
  bio: string;
  personality: { tone?: string; emoji_level?: string; traits?: string; voice?: string };
  brand_positioning: string;
  visual_style: Record<string, string>;
  content_themes: string[];
  hashtags: string[];
  disclosure_text: string;
  model_id: string | null;
  kind?: "influencer" | "ambassador";
  brand_id?: string | null;
  model?: ModelProfile | null;
  images?: ImageAsset[];
  campaigns?: Campaign[];
  calendar?: CalendarEntry[];
}

export interface Campaign extends Timestamped {
  name: string;
  brand: string;
  objective: string;
  status: "planning" | "active" | "completed" | "paused";
  influencer_id: string | null;
  project_id: string | null;
  start_date: string | null;
  end_date: string | null;
  image_ids: string[];
  notes: string;
  brand_id?: string | null;
  images?: ImageAsset[];
  photoshoots?: Photoshoot[];
}

export interface CalendarEntry extends Timestamped {
  influencer_id: string;
  campaign_id: string | null;
  scheduled_for: string;
  platform: string;
  title: string;
  caption: string;
  hashtags: string[];
  image_ids: string[];
  status: "draft" | "ready" | "published";
}

export interface Brand {
  id: string;
  name: string;
  description: string;
  guidelines: { palette?: string[]; tone?: string; dos?: string[]; donts?: string[]; styling?: string; disclosure?: string };
  logo_url: string | null;
  created_at: string;
  ambassador_count?: number;
  campaign_count?: number;
  model_count?: number;
  ambassadors?: Influencer[];
  campaigns?: Campaign[];
  models?: ModelProfile[];
}

export interface Presets {
  scenes: Record<string, string>;
  poses: Record<string, string>;
  camera_angles: Record<string, string>;
  framings: Record<string, string>;
  lenses: Record<string, string>;
  lighting: Record<string, string>;
  depth_of_field: Record<string, string>;
  compositions: Record<string, string>;
  photography_styles: Record<string, string>;
}

export interface Paged<T> {
  items: T[];
  total: number;
}

export interface NotificationItem {
  id: string;
  kind: string;
  title: string;
  body: string;
  link: string | null;
  read: boolean;
  created_at: string;
}
