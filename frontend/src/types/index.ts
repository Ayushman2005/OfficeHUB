export type ToolCategory =
  | 'pdf'
  | 'image'
  | 'document'
  | 'spreadsheet'
  | 'files'
  | 'media'
  | 'productivity'
  | 'ai';

export interface ToolDefinition {
  slug: string;
  category: ToolCategory;
  name: string;
  description: string;
  accepted_extensions: string[];
  supports_batch: boolean;
  supports_client_local: boolean;
  guest_allowed: boolean;
  experimental: boolean;
  limitation_note: string | null;
  related_slugs: string[];
  is_enabled: boolean;
  max_file_size_mb: number;
}

export interface UserPreferences {
  theme: 'light' | 'dark' | 'system';
  ai_consent_granted: boolean;
  default_ai_provider: string;
  retention_minutes: number;
  extra_settings: Record<string, unknown>;
}

export interface User {
  id: string;
  email: string;
  full_name: string;
  avatar_url?: string | null;
  role: 'user' | 'admin';
  auth_provider: string;
  email_verified: boolean;
  is_active: boolean;
  storage_used_bytes: number;
  created_at: string;
  preferences?: UserPreferences | null;
}

export interface UploadedFileItem {
  id: string;
  original_filename: string;
  mime_type: string;
  sha256_checksum: string;
  size_bytes: number;
  is_output: boolean;
  expires_at: string;
  created_at: string;
}

export type JobStatus = 'queued' | 'processing' | 'completed' | 'failed' | 'cancelled' | 'expired';

export interface ProcessingJob {
  id: string;
  tool_slug: string;
  category: string;
  status: JobStatus;
  progress: number;
  stage_message: string;
  input_file_ids: string[];
  output_file_ids: string[];
  output_files: UploadedFileItem[];
  result_metadata: Record<string, unknown>;
  engine_used: string;
  error_code?: string | null;
  error_message?: string | null;
  duration_ms?: number | null;
  expires_at: string;
  created_at: string;
  updated_at: string;
}

export interface FirebaseWebConfig {
  apiKey: string;
  authDomain: string;
  projectId: string;
  appId?: string;
  storageBucket?: string;
  messagingSenderId?: string;
}

export interface RuntimeCapabilities {
  libreoffice_available: boolean;
  office_pdf_engine: string;
  tesseract_available: boolean;
  ocr_engine: string;
  ffmpeg_available: boolean;
  ffmpeg_source: string;
  clamav_enabled: boolean;
  ai_module_enabled: boolean;
  ai_providers: string[];
  google_oauth_enabled: boolean;
  firebase_auth_enabled: boolean;
  firebase_web_config: FirebaseWebConfig | null;
  retention_minutes: number;
  max_upload_size_mb: number;
}

export interface DashboardSummary {
  active_storage_bytes: number;
  total_jobs: number;
  recent_files: Array<{
    id: string;
    original_filename: string;
    mime_type: string;
    size_bytes: number;
    is_output: boolean;
    expires_at: string;
    created_at: string;
  }>;
  activity_chart: Array<{ day: string; jobs: number }>;
  frequent_tools: Array<{ tool_slug: string; count: number }>;
}
