export type SecretStatus = {
  configured: boolean;
};

export type XAuthStatus = {
  storage_state: boolean;
  cookie_header: boolean;
};

export type SocialAuthStatusMap = Record<string, XAuthStatus>;
export type SocialAuthHealth = {
  status: string;
  message?: string | null;
  last_checked_at?: string | null;
  last_ok_at?: string | null;
};

export type SocialAuthHealthMap = Record<string, SocialAuthHealth>;
export type SocialAuthPlatformConfig = {
  id: string;
  label: string;
  loginUrl: string;
  outputPath: string;
  cookieHint?: string;
};

export type ComplianceMode = {
  mode: string;
};

export type AnnotationAiBuiltinModel = {
  key: string;
  label: string;
  provider: string;
  size_label: string;
  description: string;
  default_model_name: string;
  endpoint_hint: string;
  supports_local_service: boolean;
};

export type AnnotationAiProfile = {
  key: string;
  label: string;
  provider: string;
  size_label: string;
  description: string;
  base_url?: string | null;
  model_name: string;
  timeout_seconds: number;
  configured: boolean;
  supports_local_service: boolean;
};

export type AnnotationAiSettings = {
  categories: string[];
  active_model_key: string;
  active_model_label: string;
  profiles: Record<string, AnnotationAiProfile>;
  available_models: AnnotationAiBuiltinModel[];
  configured: boolean;
};

export type AnnotationAiFormProfile = {
  baseUrl: string;
  modelName: string;
  timeoutSeconds: string;
};

export type AnnotationAiFormState = {
  categoriesText: string;
  activeModelKey: string;
  profiles: Record<string, AnnotationAiFormProfile>;
};

export type LlmRuntimeStatus = {
  service_key: string;
  service_name: string;
  service_label: string;
  installed: boolean;
  enabled: boolean;
  active: boolean;
  listening: boolean;
  state: string;
  pid?: number | null;
  host: string;
  port: number;
  model_alias?: string | null;
  model_path?: string | null;
  model_available: boolean;
  config_path: string;
  runner_path: string;
  ctx_size: number;
  parallel: number;
  batch_size: number;
  ubatch_size: number;
  gpu_layers: number;
  reasoning_budget: number;
  chat_template_kwargs?: string | null;
  enable_jinja: boolean;
  no_warmup: boolean;
  extra_args?: string | null;
  last_exit_code?: number | null;
  detail?: string | null;
};

export type LlmRuntimeListResponse = {
  services: Record<string, LlmRuntimeStatus>;
};

export type LlmRuntimeForm = {
  modelPath: string;
  host: string;
  port: string;
  modelAlias: string;
  ctxSize: string;
  gpuLayers: string;
};

export type SocialSubmode = {
  mode: string;
};

export type SocialSeed = {
  id: number;
  url: string;
  platform?: string | null;
  priority?: number | null;
  enabled: boolean;
};

export type SeedKeyword = {
  id: number;
  kind: string;
  value: string;
  weight?: number | null;
  enabled: boolean;
};

export type SeedAlias = {
  id: number;
  kind: string;
  value: string;
  canonical?: string | null;
  weight?: number | null;
  enabled: boolean;
  is_candidate: boolean;
  source?: string | null;
};

export type SettingsTab = "secrets" | "seeds" | "xauth" | "llm" | "extraction";
export type SeedView = "keywords" | "aliases" | "urls";
export type AliasView = "approved" | "candidates";
