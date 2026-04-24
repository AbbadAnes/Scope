import type {
  AnnotationAiBuiltinModel,
  AnnotationAiFormProfile,
  AnnotationAiFormState,
  AnnotationAiSettings,
  LlmRuntimeForm,
  LlmRuntimeStatus,
  SocialAuthPlatformConfig,
} from "./types";

export const GLM_CONTROL_BASE_URL = "http://127.0.0.1:11436";

export const DEFAULT_ANNOTATION_AI_PROFILES: Record<string, AnnotationAiFormProfile> = {
  glm_47_flash: {
    baseUrl: "",
    modelName: "glm47flash-iq1",
    timeoutSeconds: "60",
  },
  qwen3_4b_instruct_2507: {
    baseUrl: "",
    modelName: "qwen3-4b-instruct-2507",
    timeoutSeconds: "60",
  },
  phi_4_mini_instruct: {
    baseUrl: "",
    modelName: "phi-4-mini-instruct",
    timeoutSeconds: "60",
  },
};

export const SOCIAL_AUTH_PLATFORM_CONFIGS: Record<string, SocialAuthPlatformConfig> = {
  x: {
    id: "x",
    label: "X",
    loginUrl: "https://x.com/login",
    outputPath: "crawler/x_state.json",
    cookieHint: "Requis : auth_token=...; ct0=...; kdt=...; twid=u%3D...",
  },
  facebook: {
    id: "facebook",
    label: "Facebook",
    loginUrl: "https://www.facebook.com/accounts/login/",
    outputPath: "crawler/facebook_state.json",
    cookieHint: "Requis : c_user=...; xs=...; datr=...; fr=...",
  },
  linkedin: {
    id: "linkedin",
    label: "LinkedIn",
    loginUrl: "https://www.linkedin.com/login",
    outputPath: "crawler/linkedin_state.json",
    cookieHint: "Requis : li_at=...; JSESSIONID=\"ajax:...\"",
  },
  tiktok: {
    id: "tiktok",
    label: "TikTok",
    loginUrl: "https://www.tiktok.com/login",
    outputPath: "crawler/tiktok_state.json",
    cookieHint: "Requis : sessionid=...; tt_csrf_token=...; uid_tt=...; sid_tt=...",
  },
  instagram: {
    id: "instagram",
    label: "Instagram",
    loginUrl: "https://www.instagram.com/accounts/login/",
    outputPath: "crawler/instagram_state.json",
    cookieHint: "Requis : sessionid=...; csrftoken=...; ds_user_id=...; rur=\"...\""  ,
  },
  youtube: {
    id: "youtube",
    label: "YouTube",
    loginUrl: "https://accounts.google.com/ServiceLogin?service=youtube",
    outputPath: "crawler/youtube_state.json",
    cookieHint: "Requis : SAPISID=...; SID=...; HSID=...; SSID=...; APISID=...",
  },
};

export const SECONDARY_SOCIAL_AUTH_PLATFORMS = [
  SOCIAL_AUTH_PLATFORM_CONFIGS.x,
  SOCIAL_AUTH_PLATFORM_CONFIGS.facebook,
  SOCIAL_AUTH_PLATFORM_CONFIGS.linkedin,
  SOCIAL_AUTH_PLATFORM_CONFIGS.tiktok,
  SOCIAL_AUTH_PLATFORM_CONFIGS.instagram,
  SOCIAL_AUTH_PLATFORM_CONFIGS.youtube,
];

export async function fetchLlmControl<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers ?? undefined);
  if (init?.method && init.method !== "GET" && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(`${GLM_CONTROL_BASE_URL}${path}`, {
    ...init,
    headers,
  });
  if (!res.ok) {
    const payload = await res.json().catch(async () => ({ detail: await res.text().catch(() => "") }));
    throw new Error(payload.detail || `Local GLM control request failed (${res.status})`);
  }
  return (await res.json()) as T;
}

export function hasConfiguredSession(status?: { storage_state: boolean; cookie_header: boolean } | null): boolean {
  return Boolean(status && (status.storage_state || status.cookie_header));
}

export function getSessionSourceLabel(status?: { storage_state: boolean; cookie_header: boolean } | null): string {
  if (!status) return "No credentials";
  if (status.storage_state && status.cookie_header) return "Storage + Cookie";
  if (status.storage_state) return "Storage JSON";
  if (status.cookie_header) return "Cookie header";
  return "No credentials";
}

export function getHealthLabel(status?: string | null): string {
  if (status === "valid") return "Valid";
  if (status === "invalid") return "Invalid";
  if (status === "error") return "Error";
  return "Unknown";
}

export function getHealthTone(status?: string | null): "ok" | "danger" | "neutral" {
  if (status === "valid") return "ok";
  if (status === "invalid" || status === "error") return "danger";
  return "neutral";
}

export function formatLastCheck(value?: string | null): string | null {
  if (!value) return null;
  return new Date(value).toLocaleString();
}

export function buildSocialAuthCommand(platformId: string): string {
  const platform = SOCIAL_AUTH_PLATFORM_CONFIGS[platformId] ?? SOCIAL_AUTH_PLATFORM_CONFIGS.x;
  return [
    "python crawler/scripts/save_x_state.py",
    "--browser firefox",
    `--platform ${platform.id}`,
    `--url "${platform.loginUrl}"`,
    `--output ${platform.outputPath}`,
  ].join(" ");
}

export function getLlmRuntimeTone(status?: LlmRuntimeStatus | null): "ok" | "danger" | "neutral" {
  if (!status) return "neutral";
  if (status.state === "running") return "ok";
  if (status.state === "missing_model" || status.state === "not_installed") return "danger";
  return "neutral";
}

export function getLlmRuntimeLabel(status?: LlmRuntimeStatus | null): string {
  if (!status) return "Unknown";
  if (status.state === "running") return "Active";
  if (status.state === "starting") return "Starting";
  if (status.state === "disabled") return "Disabled";
  if (status.state === "missing_model") return "Model missing";
  if (status.state === "not_installed") return "Not installed";
  return "Inactive";
}

export function buildRuntimeForm(status: LlmRuntimeStatus): LlmRuntimeForm {
  return {
    modelPath: status.model_path ?? "",
    host: status.host,
    port: String(status.port),
    modelAlias: status.model_alias ?? "",
    ctxSize: String(status.ctx_size),
    gpuLayers: String(status.gpu_layers),
  };
}

export function buildDefaultAnnotationAiForm(): AnnotationAiFormState {
  return {
    categoriesText: "scam\nnot_scam\nunknown",
    activeModelKey: "glm_47_flash",
    profiles: { ...DEFAULT_ANNOTATION_AI_PROFILES },
  };
}

export function buildAnnotationAiForm(payload: AnnotationAiSettings): AnnotationAiFormState {
  const profiles: Record<string, AnnotationAiFormProfile> = { ...DEFAULT_ANNOTATION_AI_PROFILES };
  for (const model of payload.available_models) {
    profiles[model.key] = {
      baseUrl: payload.profiles[model.key]?.base_url ?? "",
      modelName: payload.profiles[model.key]?.model_name ?? model.default_model_name,
      timeoutSeconds: String(payload.profiles[model.key]?.timeout_seconds ?? 60),
    };
  }
  for (const [key, profile] of Object.entries(payload.profiles)) {
    profiles[key] = {
      baseUrl: profile.base_url ?? profiles[key]?.baseUrl ?? "",
      modelName: profile.model_name,
      timeoutSeconds: String(profile.timeout_seconds),
    };
  }
  return {
    categoriesText: payload.categories.join("\n"),
    activeModelKey: payload.active_model_key,
    profiles,
  };
}

export function seedKindLabel(kind: string): string {
  if (kind === "person") return "NOM_PERSONNE";
  if (kind === "orga") return "NOM_ORGA";
  if (kind === "key") return "KEY";
  return kind;
}
