import { FormEvent, useEffect, useState } from "react";
import { fetchJson } from "../../lib/api";
import {
  buildAnnotationAiForm,
  buildDefaultAnnotationAiForm,
  buildRuntimeForm,
  fetchLlmControl,
  getLlmRuntimeLabel,
  getLlmRuntimeTone,
} from "./constants";
import type {
  AnnotationAiFormProfile,
  AnnotationAiFormState,
  AnnotationAiSettings,
  LlmRuntimeForm,
  LlmRuntimeListResponse,
  LlmRuntimeStatus,
} from "./types";

export function SettingsLlmTab() {
  const [annotationAiSettings, setAnnotationAiSettings] = useState<AnnotationAiSettings | null>(null);
  const [annotationAiSaving, setAnnotationAiSaving] = useState(false);
  const [annotationAiError, setAnnotationAiError] = useState<string | null>(null);
  const [annotationAiMessage, setAnnotationAiMessage] = useState<string | null>(null);
  const [llmRuntimeStatuses, setLlmRuntimeStatuses] = useState<Record<string, LlmRuntimeStatus>>({});
  const [llmRuntimeError, setLlmRuntimeError] = useState<string | null>(null);
  const [llmRuntimeLoading, setLlmRuntimeLoading] = useState(false);
  const [llmRuntimeActionLoading, setLlmRuntimeActionLoading] = useState<Record<string, boolean>>({});
  const [llmRuntimeSaving, setLlmRuntimeSaving] = useState<Record<string, boolean>>({});
  const [llmRuntimeMessages, setLlmRuntimeMessages] = useState<Record<string, string | null>>({});
  const [llmRuntimeForms, setLlmRuntimeForms] = useState<Record<string, LlmRuntimeForm>>({});
  const [annotationAiEditorKey, setAnnotationAiEditorKey] = useState("glm_47_flash");
  const [annotationAiForm, setAnnotationAiForm] = useState<AnnotationAiFormState>(
    buildDefaultAnnotationAiForm
  );

  const loadAnnotationAiSettings = () => {
    setAnnotationAiError(null);
    return fetchJson<AnnotationAiSettings>("/api/settings/annotation-ai")
      .then((payload) => {
        setAnnotationAiSettings(payload);
        setAnnotationAiForm(buildAnnotationAiForm(payload));
        setAnnotationAiEditorKey(payload.active_model_key);
      })
      .catch((err: Error) => setAnnotationAiError(err.message));
  };

  const loadLlmRuntimeStatuses = (resetForms = false) => {
    setLlmRuntimeLoading(true);
    setLlmRuntimeError(null);
    return fetchLlmControl<LlmRuntimeListResponse>("/services")
      .then((payload) => {
        setLlmRuntimeStatuses(payload.services);
        setLlmRuntimeForms((previous) => {
          if (resetForms || Object.keys(previous).length === 0) {
            return Object.fromEntries(
              Object.entries(payload.services).map(([key, status]) => [key, buildRuntimeForm(status)])
            );
          }
          const next = { ...previous };
          for (const [key, status] of Object.entries(payload.services)) {
            if (!next[key]) {
              next[key] = buildRuntimeForm(status);
            }
          }
          return next;
        });
      })
      .catch((err: Error) => {
        setLlmRuntimeStatuses({});
        setLlmRuntimeError(err.message);
      })
      .finally(() => setLlmRuntimeLoading(false));
  };

  useEffect(() => {
    loadAnnotationAiSettings();
    loadLlmRuntimeStatuses(true);
    const intervalId = window.setInterval(() => {
      loadLlmRuntimeStatuses();
    }, 10000);
    return () => window.clearInterval(intervalId);
  }, []);

  const handleAnnotationAiSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setAnnotationAiSaving(true);
    setAnnotationAiError(null);
    setAnnotationAiMessage(null);
    try {
      const categories = annotationAiForm.categoriesText
        .split(/\r?\n|,/)
        .map((value) => value.trim())
        .filter(Boolean);
      const payload = await fetchJson<AnnotationAiSettings>("/api/settings/annotation-ai", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          categories,
          active_model_key: annotationAiForm.activeModelKey,
          profiles: Object.fromEntries(
            Object.entries(annotationAiForm.profiles).map(([key, profile]) => [
              key,
              {
                base_url: profile.baseUrl.trim() || null,
                model_name: profile.modelName.trim(),
                timeout_seconds: Number(profile.timeoutSeconds || "60"),
              },
            ])
          ),
        }),
      });
      setAnnotationAiSettings(payload);
      setAnnotationAiForm(buildAnnotationAiForm(payload));
      setAnnotationAiEditorKey(payload.active_model_key);
      setAnnotationAiMessage("LLM settings saved.");
    } catch (err) {
      setAnnotationAiError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setAnnotationAiSaving(false);
    }
  };

  const handleLlmRuntimeToggle = async (serviceKey: string) => {
    const status = llmRuntimeStatuses[serviceKey];
    const nextPath =
      status?.active || status?.enabled
        ? `/services/${serviceKey}/stop`
        : `/services/${serviceKey}/start`;
    setLlmRuntimeActionLoading((previous) => ({ ...previous, [serviceKey]: true }));
    setLlmRuntimeMessages((previous) => ({ ...previous, [serviceKey]: null }));
    setLlmRuntimeError(null);
    try {
      const payload = await fetchLlmControl<LlmRuntimeStatus>(nextPath, {
        method: "POST",
      });
      setLlmRuntimeStatuses((previous) => ({ ...previous, [serviceKey]: payload }));
      setLlmRuntimeForms((previous) => ({ ...previous, [serviceKey]: buildRuntimeForm(payload) }));
      setLlmRuntimeMessages((previous) => ({
        ...previous,
        [serviceKey]: payload.active || payload.enabled ? "Runtime enabled." : "Runtime disabled.",
      }));
    } catch (err) {
      setLlmRuntimeMessages((previous) => ({
        ...previous,
        [serviceKey]: `Error: ${err instanceof Error ? err.message : "Unknown error"}`,
      }));
    } finally {
      setLlmRuntimeActionLoading((previous) => ({ ...previous, [serviceKey]: false }));
    }
  };

  const handleLlmRuntimeSave = async (serviceKey: string) => {
    const runtimeForm = llmRuntimeForms[serviceKey];
    if (!runtimeForm) {
      return;
    }
    setLlmRuntimeSaving((previous) => ({ ...previous, [serviceKey]: true }));
    setLlmRuntimeMessages((previous) => ({ ...previous, [serviceKey]: null }));
    setLlmRuntimeError(null);
    try {
      const payload = await fetchLlmControl<LlmRuntimeStatus>(`/services/${serviceKey}/config`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          model_path: runtimeForm.modelPath.trim(),
          host: runtimeForm.host.trim() || "127.0.0.1",
          port: Number(runtimeForm.port || "0"),
          model_alias: runtimeForm.modelAlias.trim(),
          ctx_size: Number(runtimeForm.ctxSize || "0"),
          gpu_layers: Number(runtimeForm.gpuLayers || "0"),
        }),
      });
      setLlmRuntimeStatuses((previous) => ({ ...previous, [serviceKey]: payload }));
      setLlmRuntimeForms((previous) => ({ ...previous, [serviceKey]: buildRuntimeForm(payload) }));
      setLlmRuntimeMessages((previous) => ({ ...previous, [serviceKey]: "Runtime config saved." }));
    } catch (err) {
      setLlmRuntimeMessages((previous) => ({
        ...previous,
        [serviceKey]: `Error: ${err instanceof Error ? err.message : "Unknown error"}`,
      }));
    } finally {
      setLlmRuntimeSaving((previous) => ({ ...previous, [serviceKey]: false }));
    }
  };

  const syncPresetWithRuntime = (serviceKey: string) => {
    const status = llmRuntimeStatuses[serviceKey];
    const form = llmRuntimeForms[serviceKey];
    if (!status || !form) {
      return;
    }
    setAnnotationAiForm((previous) => ({
      ...previous,
      profiles: {
        ...previous.profiles,
        [serviceKey]: {
          ...(previous.profiles[serviceKey] ?? {
            baseUrl: "",
            modelName: "",
            timeoutSeconds: "60",
          }),
          baseUrl: `http://host.docker.internal:${form.port || status.port}/v1`,
          modelName: form.modelAlias || status.model_alias || previous.profiles[serviceKey]?.modelName || "",
          timeoutSeconds: previous.profiles[serviceKey]?.timeoutSeconds ?? "60",
        },
      },
    }));
    setAnnotationAiEditorKey(serviceKey);
    setLlmRuntimeMessages((previous) => ({
      ...previous,
      [serviceKey]: "Preset synced with local runtime endpoint.",
    }));
  };

  const updateAnnotationAiProfile = (
    modelKey: string,
    patch: Partial<AnnotationAiFormProfile>
  ) => {
    setAnnotationAiForm((previous) => ({
      ...previous,
      profiles: {
        ...previous.profiles,
        [modelKey]: {
          baseUrl: previous.profiles[modelKey]?.baseUrl ?? "",
          modelName: previous.profiles[modelKey]?.modelName ?? "",
          timeoutSeconds: previous.profiles[modelKey]?.timeoutSeconds ?? "60",
          ...patch,
        },
      },
    }));
  };

  const updateLlmRuntimeForm = (serviceKey: string, patch: Partial<LlmRuntimeForm>) => {
    setLlmRuntimeForms((previous) => ({
      ...previous,
      [serviceKey]: {
        modelPath: previous[serviceKey]?.modelPath ?? "",
        host: previous[serviceKey]?.host ?? "127.0.0.1",
        port: previous[serviceKey]?.port ?? "",
        modelAlias: previous[serviceKey]?.modelAlias ?? "",
        ctxSize: previous[serviceKey]?.ctxSize ?? "4096",
        gpuLayers: previous[serviceKey]?.gpuLayers ?? "99",
        ...patch,
      },
    }));
  };

  const availableLlmModels = annotationAiSettings?.available_models ?? [];
  const editingLlmModel =
    availableLlmModels.find((model) => model.key === annotationAiEditorKey) ?? null;
  const editingLlmProfile = annotationAiForm.profiles[annotationAiEditorKey] ?? {
    baseUrl: "",
    modelName: "",
    timeoutSeconds: "60",
  };

  const activeLlmModel =
    availableLlmModels.find((model) => model.key === annotationAiForm.activeModelKey) ?? null;
  const activeLlmProfile = annotationAiForm.profiles[annotationAiForm.activeModelKey] ?? null;
  const runningRuntimes = Object.values(llmRuntimeStatuses).filter(
    (status) => status.state === "running" || status.state === "starting"
  );

  return (
    <>
      <div className="settings-hero">
        <div className="card settings-card settings-card-accent">
          <div className="settings-card-header">
            <div>
              <div className="label">Default model</div>
              <h2 className="settings-title">Annotation routing</h2>
            </div>
            <span
              className={`status-pill ${annotationAiSettings?.configured ? "ok" : "neutral"}`}
            >
              {annotationAiSettings?.configured ? "Configured" : "Not configured"}
            </span>
          </div>
          <p className="muted">
            The annotations page uses the active preset below. Each preset can now point either to
            its dedicated local runtime or to another OpenAI-compatible endpoint.
          </p>
          <div className="settings-inline-note">
            <span className="muted small">
              Active preset:{" "}
              <span className="mono">
                {activeLlmModel?.label || annotationAiSettings?.active_model_label || "Loading..."}
              </span>
            </span>
            <span className="muted small">
              <span className="mono">
                {activeLlmProfile?.baseUrl || "No endpoint configured"}
              </span>
            </span>
          </div>
        </div>

        <div className="card settings-card settings-side-card">
          <div className="label">Local runtimes</div>
          <div className="settings-mini-list">
            <div className="settings-mini-item">
              Control API: <span className="mono">127.0.0.1:11436</span>
            </div>
            <div className="settings-mini-item">
              Running now:{" "}
              <span className="mono">
                {runningRuntimes.length > 0
                  ? runningRuntimes.map((runtime) => runtime.service_name).join(", ")
                  : "None"}
              </span>
            </div>
            <div className="settings-mini-item">
              Local runtime count: <span className="mono">{availableLlmModels.length}</span>
            </div>
            <div className="settings-mini-item">
              Preferred Docker host alias:{" "}
              <span className="mono">
                host.docker.internal
              </span>
            </div>
          </div>
        </div>
      </div>

      <div className="card settings-card">
        <div className="settings-card-header">
          <div>
            <div className="label">Managed runtimes</div>
            <h2 className="settings-title">Local llama-server services</h2>
          </div>
          <span className={`status-pill ${llmRuntimeLoading ? "neutral" : "ok"}`}>
            {llmRuntimeLoading ? "Checking..." : "Ready"}
          </span>
        </div>
        <p className="muted small">
          Each built-in model now has its own launchd-managed runtime. Save the local runtime
          config, then enable or disable the service independently.
        </p>
        {llmRuntimeError ? <div className="error-text">Error: {llmRuntimeError}</div> : null}
        <div className="settings-mini-list">
          {availableLlmModels.map((model) => {
            const runtime = llmRuntimeStatuses[model.key] ?? null;
            const runtimeForm = llmRuntimeForms[model.key] ?? {
              modelPath: "",
              host: "127.0.0.1",
              port: model.endpoint_hint.match(/:(\d+)\//)?.[1] ?? "",
              modelAlias: model.default_model_name,
              ctxSize: "4096",
              gpuLayers: "99",
            };
            const isRunning = runtime?.state === "running" || runtime?.state === "starting";
            const actionLoading = llmRuntimeActionLoading[model.key] ?? false;
            const savingRuntime = llmRuntimeSaving[model.key] ?? false;
            const runtimeMessage = llmRuntimeMessages[model.key];
            const runtimeMeta = runtime
              ? runtime.active && runtime.pid
                ? `PID ${runtime.pid}`
                : runtime.installed
                  ? `LaunchAgent ${runtime.enabled ? "installed" : "disabled"}`
                  : "LaunchAgent not installed"
              : llmRuntimeLoading
                ? "Checking local service..."
                : "Status unavailable";
            return (
              <div className="settings-mini-item" key={model.key}>
                <div className="settings-card-header">
                  <div>
                    <div className="label">
                      {model.provider} · {model.size_label}
                    </div>
                    <div className="settings-title" style={{ fontSize: "1rem" }}>
                      {model.label}
                    </div>
                  </div>
                  <span className={`status-pill ${getLlmRuntimeTone(runtime)}`}>
                    {llmRuntimeLoading && !runtime ? "Checking..." : getLlmRuntimeLabel(runtime)}
                  </span>
                </div>
                <div className="muted small">{model.description}</div>
                <div className="muted small">
                  Runtime: <span className="mono">{runtimeMeta}</span>
                </div>
                <div className="muted small">
                  Endpoint:{" "}
                  <span className="mono">
                    {runtime ? `${runtime.host}:${runtime.port}` : model.endpoint_hint.replace(/^https?:\/\//, "").replace(/\/v1$/, "")}
                  </span>
                </div>
                <div className="muted small">
                  {runtime?.detail
                    ? runtime.detail
                    : runtime?.model_available
                      ? "Model file detected."
                      : "Point this runtime to a local GGUF model file before enabling it."}
                </div>
                <div className="settings-inline-editor">
                  <label className="field">
                    <span>Model file</span>
                    <input
                      className="input"
                      value={runtimeForm.modelPath}
                      onChange={(event) =>
                        updateLlmRuntimeForm(model.key, {
                          modelPath: event.target.value,
                        })
                      }
                      placeholder={`/Users/anesabbad/Library/Application Support/Scope/models/${model.default_model_name}.gguf`}
                    />
                  </label>
                  <label className="field">
                    <span>Host</span>
                    <input
                      className="input"
                      value={runtimeForm.host}
                      onChange={(event) =>
                        updateLlmRuntimeForm(model.key, {
                          host: event.target.value,
                        })
                      }
                      placeholder="127.0.0.1"
                    />
                  </label>
                  <label className="field">
                    <span>Port</span>
                    <input
                      className="input"
                      type="number"
                      min={1}
                      max={65535}
                      value={runtimeForm.port}
                      onChange={(event) =>
                        updateLlmRuntimeForm(model.key, {
                          port: event.target.value,
                        })
                      }
                    />
                  </label>
                  <label className="field">
                    <span>Alias</span>
                    <input
                      className="input"
                      value={runtimeForm.modelAlias}
                      onChange={(event) =>
                        updateLlmRuntimeForm(model.key, {
                          modelAlias: event.target.value,
                        })
                      }
                      placeholder={model.default_model_name}
                    />
                  </label>
                  <label className="field">
                    <span>Context</span>
                    <input
                      className="input"
                      type="number"
                      min={256}
                      value={runtimeForm.ctxSize}
                      onChange={(event) =>
                        updateLlmRuntimeForm(model.key, {
                          ctxSize: event.target.value,
                        })
                      }
                    />
                  </label>
                  <label className="field">
                    <span>GPU layers</span>
                    <input
                      className="input"
                      type="number"
                      min={0}
                      value={runtimeForm.gpuLayers}
                      onChange={(event) =>
                        updateLlmRuntimeForm(model.key, {
                          gpuLayers: event.target.value,
                        })
                      }
                    />
                  </label>
                </div>
                <div className="form-actions-inline">
                  <button
                    className={`button ${isRunning ? "danger" : ""}`}
                    type="button"
                    disabled={actionLoading || savingRuntime || llmRuntimeLoading}
                    onClick={() => handleLlmRuntimeToggle(model.key)}
                  >
                    {actionLoading ? "Applying..." : isRunning ? "Disable service" : "Enable service"}
                  </button>
                  <button
                    className="button secondary"
                    type="button"
                    disabled={savingRuntime || actionLoading}
                    onClick={() => handleLlmRuntimeSave(model.key)}
                  >
                    {savingRuntime ? "Saving..." : "Save runtime"}
                  </button>
                  <button
                    className="button secondary"
                    type="button"
                    disabled={savingRuntime || actionLoading}
                    onClick={() => syncPresetWithRuntime(model.key)}
                  >
                    Use in preset
                  </button>
                  <button
                    className="button secondary"
                    type="button"
                    disabled={savingRuntime || actionLoading || llmRuntimeLoading}
                    onClick={() => loadLlmRuntimeStatuses()}
                  >
                    Refresh
                  </button>
                </div>
                <div className="settings-inline-note">
                  <span className="muted small">
                    Config: <span className="mono">{runtime?.config_path || "Loading..."}</span>
                  </span>
                  <span className="muted small">
                    Runner: <span className="mono">{runtime?.runner_path || "Loading..."}</span>
                  </span>
                </div>
                {runtimeMessage ? (
                  <div
                    className={
                      runtimeMessage.startsWith("Error:") ? "error-text small" : "success small"
                    }
                  >
                    {runtimeMessage}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      </div>

      <div className="card settings-card">
        <div className="settings-card-header">
          <div>
            <div className="label">Integrated models</div>
            <h2 className="settings-title">LLM presets</h2>
          </div>
          <span
            className={`status-pill ${
              annotationAiSettings?.configured ? "ok" : "neutral"
            }`}
          >
            {annotationAiSettings?.configured ? "Active profile ready" : "Active profile incomplete"}
          </span>
        </div>
        <p className="muted small">
          Choose the default model used by the Annotations page. You can bind each preset to its
          managed local runtime with the `Use in preset` button above.
        </p>
        <div className="settings-mini-list">
          {availableLlmModels.map((model) => {
            const profile = annotationAiForm.profiles[model.key] ?? {
              baseUrl: "",
              modelName: model.default_model_name,
              timeoutSeconds: "60",
            };
            const isActive = annotationAiForm.activeModelKey === model.key;
            const isEditing = annotationAiEditorKey === model.key;
            const isConfigured = Boolean(profile.baseUrl.trim() && profile.modelName.trim());
            return (
              <div className="settings-mini-item" key={`preset-${model.key}`}>
                <div className="settings-card-header">
                  <div>
                    <div className="label">
                      {model.provider} · {model.size_label}
                    </div>
                    <div className="settings-title" style={{ fontSize: "1rem" }}>
                      {model.label}
                    </div>
                  </div>
                  <span className={`status-pill ${isActive ? "ok" : isConfigured ? "neutral" : "danger"}`}>
                    {isActive ? "Default" : isConfigured ? "Configured" : "Not configured"}
                  </span>
                </div>
                <div className="muted small">
                  Current endpoint: <span className="mono">{profile.baseUrl || "Not configured"}</span>
                </div>
                <div className="muted small">
                  Served model: <span className="mono">{profile.modelName || model.default_model_name}</span>
                </div>
                <div className="form-actions-inline">
                  <button
                    className={`button secondary ${isEditing ? "active" : ""}`}
                    type="button"
                    onClick={() => setAnnotationAiEditorKey(model.key)}
                  >
                    {isEditing ? "Editing" : "Edit preset"}
                  </button>
                  <button
                    className="button"
                    type="button"
                    disabled={isActive}
                    onClick={() =>
                      setAnnotationAiForm((previous) => ({
                        ...previous,
                        activeModelKey: model.key,
                      }))
                    }
                  >
                    {isActive ? "Default model" : "Use by default"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div className="card settings-card">
        <div className="settings-card-header">
          <div>
            <div className="label">Annotation AI</div>
            <h2 className="settings-title">LLM classification settings</h2>
          </div>
          <span className={`status-pill ${annotationAiSettings?.configured ? "ok" : "neutral"}`}>
            {annotationAiSettings?.configured ? "Configured" : "Not configured"}
          </span>
        </div>
        <p className="muted small">
          The active profile sends page text plus OCR to the selected model and expects exactly
          one configured category plus a short explanation.
        </p>
        <form className="compact-form" onSubmit={handleAnnotationAiSave}>
          <div className="settings-inline-note">
            <span className="muted small">
              Editing preset:{" "}
              <span className="mono">{editingLlmModel?.label || annotationAiEditorKey}</span>
            </span>
            <span className="muted small">
              Default model for annotations:{" "}
              <span className="mono">
                {activeLlmModel?.label || annotationAiSettings?.active_model_label || annotationAiForm.activeModelKey}
              </span>
            </span>
          </div>
          <label className="field">
            <span>LLM API base URL</span>
            <input
              className="input"
              value={editingLlmProfile.baseUrl}
              onChange={(event) =>
                updateAnnotationAiProfile(annotationAiEditorKey, {
                  baseUrl: event.target.value,
                })
              }
              placeholder={editingLlmModel?.endpoint_hint || "http://host.docker.internal:11435/v1"}
            />
          </label>
          <label className="field">
            <span>Served model name</span>
            <input
              className="input"
              value={editingLlmProfile.modelName}
              onChange={(event) =>
                updateAnnotationAiProfile(annotationAiEditorKey, {
                  modelName: event.target.value,
                })
              }
              placeholder={editingLlmModel?.default_model_name || "glm47flash-iq1"}
            />
          </label>
          <label className="field">
            <span>Timeout (seconds)</span>
            <input
              className="input"
              type="number"
              min={5}
              max={300}
              value={editingLlmProfile.timeoutSeconds}
              onChange={(event) =>
                updateAnnotationAiProfile(annotationAiEditorKey, {
                  timeoutSeconds: event.target.value,
                })
              }
            />
          </label>
          <label className="field auth-upload-field">
            <span>Categories</span>
            <textarea
              className="input"
              rows={6}
              value={annotationAiForm.categoriesText}
              onChange={(event) =>
                setAnnotationAiForm({
                  ...annotationAiForm,
                  categoriesText: event.target.value,
                })
              }
              placeholder={"scam\nnot_scam\nunknown"}
            />
            <div className="muted small">
              One category per line. They are reused by manual annotation, CSV import and LLM
              suggestions.
            </div>
          </label>
          <div className="form-actions-inline">
            <button className="button" type="submit" disabled={annotationAiSaving}>
              {annotationAiSaving ? "Saving..." : "Save LLM settings"}
            </button>
            <button
              className="button secondary"
              type="button"
              disabled={annotationAiSaving}
              onClick={() => loadAnnotationAiSettings()}
            >
              Reload
            </button>
          </div>
        </form>
        <div className="settings-inline-note">
          <span className="muted small">
            If the API runs in Docker and the LLM server runs on your Mac host, use
            <span className="mono"> host.docker.internal </span>
            in the URL.
          </span>
          <span className="muted small">
            Active categories: {annotationAiSettings?.categories.join(", ") || "Loading..."}
          </span>
          <span className="muted small">
            If a local model file sits in `Downloads`, the runtime will move it into
            <span className="mono"> ~/Library/Application Support/Scope/models </span>
            on first start to avoid macOS permission issues.
          </span>
        </div>
        {annotationAiMessage ? <div className="success">{annotationAiMessage}</div> : null}
        {annotationAiError ? <div className="error-text">Error: {annotationAiError}</div> : null}
      </div>
    </>
  );
}

export default SettingsLlmTab;
