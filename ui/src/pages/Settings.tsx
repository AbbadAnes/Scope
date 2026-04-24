import { useState } from "react";
import type { SettingsTab } from "./settings/types";
import { SettingsSecretsTab } from "./settings/SettingsSecretsTab";
import { SettingsSocialAuthTab } from "./settings/SettingsSocialAuthTab";
import { SettingsSeedsTab } from "./settings/SettingsSeedsTab";
import { SettingsLlmTab } from "./settings/SettingsLlmTab";
import { SettingsExtractionTab } from "./settings/SettingsExtractionTab";

function Settings() {
  const [tab, setTab] = useState<SettingsTab>("secrets");

  return (
    <section className="panel">
      <h1>Settings</h1>
      <div className="tab-row">
        <button
          className={`tab ${tab === "secrets" ? "active" : ""}`}
          onClick={() => setTab("secrets")}
        >
          Secrets
        </button>
        <button
          className={`tab ${tab === "seeds" ? "active" : ""}`}
          onClick={() => setTab("seeds")}
        >
          Social Seeds
        </button>
        <button
          className={`tab ${tab === "xauth" ? "active" : ""}`}
          onClick={() => setTab("xauth")}
        >
          Social Auth
        </button>
        <button
          className={`tab ${tab === "llm" ? "active" : ""}`}
          onClick={() => setTab("llm")}
        >
          LLM
        </button>
        <button
          className={`tab ${tab === "extraction" ? "active" : ""}`}
          onClick={() => setTab("extraction")}
        >
          Extraction
        </button>
      </div>

      <div hidden={tab !== "secrets"}><SettingsSecretsTab /></div>
      <div hidden={tab !== "seeds"}><SettingsSeedsTab /></div>
      <div hidden={tab !== "xauth"}><SettingsSocialAuthTab /></div>
      <div hidden={tab !== "llm"}><SettingsLlmTab /></div>
      <div hidden={tab !== "extraction"}><SettingsExtractionTab /></div>
    </section>
  );
}

export default Settings;
