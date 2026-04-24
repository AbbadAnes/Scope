#!/usr/bin/env python3

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import stat
import subprocess
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


APP_SUPPORT_DIR = Path.home() / "Library/Application Support/Scope/glm-service"
MODELS_DIR = Path.home() / "Library/Application Support/Scope/models"
LAUNCH_AGENTS_DIR = Path.home() / "Library/LaunchAgents"
LOG_DIR = Path.home() / "Library/Logs/Scope"
CONTROL_HOST = os.environ.get("GLM_CONTROL_HOST", "127.0.0.1")
CONTROL_PORT = int(os.environ.get("GLM_CONTROL_PORT", "11436"))
RUNNER_FILENAME = "run_llm_server.sh"
RUNNER_PATH = APP_SUPPORT_DIR / RUNNER_FILENAME
SOURCE_RUNNER_PATH = Path(__file__).with_name(RUNNER_FILENAME)
LEGACY_GLM_CONFIG_PATH = APP_SUPPORT_DIR / "glm47flash.launchd.env"


@dataclass(frozen=True, slots=True)
class ManagedService:
    key: str
    label: str
    launchd_label: str
    config_filename: str
    default_alias: str
    default_port: int
    default_model_filename: str
    default_ctx_size: int
    default_gpu_layers: int
    default_chat_template_kwargs: str = ""
    enable_jinja: bool = True


@dataclass(slots=True)
class RuntimeConfig:
    service_name: str
    host: str
    port: int
    alias: str
    model_path: str
    ctx_size: int
    parallel: int
    batch_size: int
    ubatch_size: int
    gpu_layers: int
    reasoning_budget: int
    chat_template_kwargs: str
    enable_jinja: bool
    no_warmup: bool
    extra_args: str
    llama_server_bin: str


SERVICES: tuple[ManagedService, ...] = (
    ManagedService(
        key="glm_47_flash",
        label="GLM-4.7 Flash",
        launchd_label="com.scope.glm47flash",
        config_filename="glm47flash.launchd.env",
        default_alias="glm47flash-iq1",
        default_port=11435,
        default_model_filename="GLM-4.7-Flash-UD-IQ1_S.gguf",
        default_ctx_size=2048,
        default_gpu_layers=36,
        default_chat_template_kwargs='{"enable_thinking": false}',
        enable_jinja=True,
    ),
    ManagedService(
        key="qwen3_4b_instruct_2507",
        label="Qwen3 4B Instruct 2507",
        launchd_label="com.scope.qwen3_4b_instruct_2507",
        config_filename="qwen3_4b_instruct_2507.launchd.env",
        default_alias="qwen3-4b-instruct-2507",
        default_port=11437,
        default_model_filename="Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
        default_ctx_size=4096,
        default_gpu_layers=99,
        enable_jinja=True,
    ),
    ManagedService(
        key="phi_4_mini_instruct",
        label="Phi-4 Mini Instruct",
        launchd_label="com.scope.phi_4_mini_instruct",
        config_filename="phi_4_mini_instruct.launchd.env",
        default_alias="phi-4-mini-instruct",
        default_port=11438,
        default_model_filename="microsoft_Phi-4-mini-instruct-Q4_K_M.gguf",
        default_ctx_size=4096,
        default_gpu_layers=99,
        enable_jinja=True,
    ),
)
SERVICE_INDEX = {service.key: service for service in SERVICES}


def _run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(cmd, capture_output=True, text=True)
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout).strip() or "command failed"
        raise RuntimeError(f"{' '.join(cmd)}: {detail}")
    return result


def _gui_domain() -> str:
    return f"gui/{os.getuid()}"


def _launch_agent_path(service: ManagedService) -> Path:
    return LAUNCH_AGENTS_DIR / f"{service.launchd_label}.plist"


def _config_path(service: ManagedService) -> Path:
    return APP_SUPPORT_DIR / service.config_filename


def _service_from_key(service_key: str) -> ManagedService:
    service = SERVICE_INDEX.get(service_key)
    if service is None:
        allowed = ", ".join(service.key for service in SERVICES)
        raise KeyError(f"Unknown service '{service_key}'. Allowed values: {allowed}")
    return service


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        cleaned = value.strip()
        if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {"'", '"'}:
            cleaned = cleaned[1:-1]
        values[key.strip()] = cleaned
    return values


def _parse_int(value: str | None, default: int) -> int:
    try:
        return int(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _default_runtime_config(service: ManagedService) -> RuntimeConfig:
    return RuntimeConfig(
        service_name=service.label,
        host="127.0.0.1",
        port=service.default_port,
        alias=service.default_alias,
        model_path=str(MODELS_DIR / service.default_model_filename),
        ctx_size=service.default_ctx_size,
        parallel=1,
        batch_size=512,
        ubatch_size=256,
        gpu_layers=service.default_gpu_layers,
        reasoning_budget=0,
        chat_template_kwargs=service.default_chat_template_kwargs,
        enable_jinja=service.enable_jinja,
        no_warmup=True,
        extra_args="",
        llama_server_bin="",
    )


def _load_runtime_config(service: ManagedService) -> RuntimeConfig:
    path = _config_path(service)
    if service.key == "glm_47_flash" and not path.exists() and LEGACY_GLM_CONFIG_PATH.exists():
        path = LEGACY_GLM_CONFIG_PATH
    values = _parse_env_file(path)
    defaults = _default_runtime_config(service)

    return RuntimeConfig(
        service_name=values.get("LLM_SERVICE_NAME") or defaults.service_name,
        host=values.get("LLM_HOST") or values.get("GLM_HOST") or defaults.host,
        port=_parse_int(values.get("LLM_PORT") or values.get("GLM_PORT"), defaults.port),
        alias=values.get("LLM_ALIAS") or values.get("GLM_ALIAS") or defaults.alias,
        model_path=values.get("LLM_MODEL_PATH") or values.get("GLM_MODEL_PATH") or defaults.model_path,
        ctx_size=_parse_int(values.get("LLM_CTX_SIZE") or values.get("GLM_CTX_SIZE"), defaults.ctx_size),
        parallel=_parse_int(values.get("LLM_PARALLEL") or values.get("GLM_PARALLEL"), defaults.parallel),
        batch_size=_parse_int(values.get("LLM_BATCH_SIZE") or values.get("GLM_BATCH_SIZE"), defaults.batch_size),
        ubatch_size=_parse_int(values.get("LLM_UBATCH_SIZE") or values.get("GLM_UBATCH_SIZE"), defaults.ubatch_size),
        gpu_layers=_parse_int(values.get("LLM_GPU_LAYERS") or values.get("GLM_GPU_LAYERS"), defaults.gpu_layers),
        reasoning_budget=_parse_int(
            values.get("LLM_REASONING_BUDGET") or values.get("GLM_REASONING_BUDGET"),
            defaults.reasoning_budget,
        ),
        chat_template_kwargs=values.get("LLM_CHAT_TEMPLATE_KWARGS")
        or values.get("GLM_CHAT_TEMPLATE_KWARGS")
        or defaults.chat_template_kwargs,
        enable_jinja=_parse_bool(values.get("LLM_ENABLE_JINJA"), defaults.enable_jinja),
        no_warmup=_parse_bool(values.get("LLM_NO_WARMUP"), defaults.no_warmup),
        extra_args=values.get("LLM_EXTRA_ARGS") or values.get("GLM_EXTRA_ARGS") or defaults.extra_args,
        llama_server_bin=values.get("LLAMA_SERVER_BIN") or defaults.llama_server_bin,
    )


def _shell_quote(value: str) -> str:
    return "'" + value.replace("'", "'\\''") + "'"


def _save_runtime_config(service: ManagedService, config: RuntimeConfig) -> None:
    APP_SUPPORT_DIR.mkdir(parents=True, exist_ok=True)
    config_path = _config_path(service)
    lines = [
        f"LLM_SERVICE_NAME={_shell_quote(config.service_name)}",
        f"LLAMA_SERVER_BIN={_shell_quote(config.llama_server_bin)}",
        f"LLM_MODEL_PATH={_shell_quote(config.model_path)}",
        f"LLM_HOST={_shell_quote(config.host)}",
        f"LLM_PORT={_shell_quote(str(config.port))}",
        f"LLM_ALIAS={_shell_quote(config.alias)}",
        f"LLM_CTX_SIZE={_shell_quote(str(config.ctx_size))}",
        f"LLM_PARALLEL={_shell_quote(str(config.parallel))}",
        f"LLM_BATCH_SIZE={_shell_quote(str(config.batch_size))}",
        f"LLM_UBATCH_SIZE={_shell_quote(str(config.ubatch_size))}",
        f"LLM_GPU_LAYERS={_shell_quote(str(config.gpu_layers))}",
        f"LLM_REASONING_BUDGET={_shell_quote(str(config.reasoning_budget))}",
        f"LLM_CHAT_TEMPLATE_KWARGS={_shell_quote(config.chat_template_kwargs)}",
        f"LLM_ENABLE_JINJA={_shell_quote('true' if config.enable_jinja else 'false')}",
        f"LLM_NO_WARMUP={_shell_quote('true' if config.no_warmup else 'false')}",
        f"LLM_EXTRA_ARGS={_shell_quote(config.extra_args)}",
    ]
    if service.key == "glm_47_flash":
        lines.extend(
            [
                f"GLM_MODEL_PATH={_shell_quote(config.model_path)}",
                f"GLM_HOST={_shell_quote(config.host)}",
                f"GLM_PORT={_shell_quote(str(config.port))}",
                f"GLM_ALIAS={_shell_quote(config.alias)}",
                f"GLM_CTX_SIZE={_shell_quote(str(config.ctx_size))}",
                f"GLM_PARALLEL={_shell_quote(str(config.parallel))}",
                f"GLM_BATCH_SIZE={_shell_quote(str(config.batch_size))}",
                f"GLM_UBATCH_SIZE={_shell_quote(str(config.ubatch_size))}",
                f"GLM_GPU_LAYERS={_shell_quote(str(config.gpu_layers))}",
                f"GLM_REASONING_BUDGET={_shell_quote(str(config.reasoning_budget))}",
                f"GLM_CHAT_TEMPLATE_KWARGS={_shell_quote(config.chat_template_kwargs)}",
            ]
        )
    config_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _ensure_default_config(service: ManagedService) -> None:
    config_path = _config_path(service)
    if config_path.exists():
        return
    _save_runtime_config(service, _default_runtime_config(service))


def _ensure_runner_installed() -> None:
    APP_SUPPORT_DIR.mkdir(parents=True, exist_ok=True)
    source_path = SOURCE_RUNNER_PATH
    if not source_path.exists():
        raise FileNotFoundError(f"Missing runtime runner: {source_path}")
    if not RUNNER_PATH.exists() or RUNNER_PATH.read_text(encoding="utf-8") != source_path.read_text(encoding="utf-8"):
        shutil.copy2(source_path, RUNNER_PATH)
        current_mode = RUNNER_PATH.stat().st_mode
        RUNNER_PATH.chmod(current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_launch_agent(service: ManagedService) -> Path:
    _ensure_runner_installed()
    LAUNCH_AGENTS_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    plist_path = _launch_agent_path(service)
    stdout_log = LOG_DIR / f"{service.launchd_label}.log"
    stderr_log = LOG_DIR / f"{service.launchd_label}.error.log"
    config_path = _config_path(service)

    plist_path.write_text(
        f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>{service.launchd_label}</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/zsh</string>
    <string>{RUNNER_PATH}</string>
    <string>{config_path}</string>
  </array>
  <key>WorkingDirectory</key>
  <string>{APP_SUPPORT_DIR}</string>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>ProcessType</key>
  <string>Background</string>
  <key>StandardOutPath</key>
  <string>{stdout_log}</string>
  <key>StandardErrorPath</key>
  <string>{stderr_log}</string>
</dict>
</plist>
""",
        encoding="utf-8",
    )
    return plist_path


def _is_disabled(label: str) -> bool:
    result = _run(["launchctl", "print-disabled", _gui_domain()], check=False)
    output = f"{result.stdout}\n{result.stderr}"
    disabled_pattern = re.compile(rf'"{re.escape(label)}"\s*=>\s*disabled')
    return bool(disabled_pattern.search(output))


def _service_print(label: str) -> subprocess.CompletedProcess[str]:
    return _run(["launchctl", "print", f"{_gui_domain()}/{label}"], check=False)


def _parse_print_value(output: str, pattern: str) -> int | None:
    match = re.search(pattern, output, flags=re.MULTILINE)
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def _can_connect(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def _kill_listener_on_port(port: int) -> None:
    result = _run(["lsof", "-tiTCP:" + str(port), "-sTCP:LISTEN"], check=False)
    pids = [pid.strip() for pid in result.stdout.splitlines() if pid.strip()]
    for pid in pids:
        command_line = _run(["ps", "-p", pid, "-o", "command="], check=False).stdout.strip()
        if "llama-server" not in command_line:
            continue
        _run(["kill", pid], check=False)


def _relocate_model_if_needed(service: ManagedService, config: RuntimeConfig) -> RuntimeConfig:
    if not config.model_path:
        return config
    source_path = Path(config.model_path).expanduser()
    if not source_path.exists():
        return config

    home = Path.home()
    restricted_prefixes = (home / "Documents", home / "Desktop", home / "Downloads")
    if not any(source_path.is_relative_to(prefix) for prefix in restricted_prefixes if prefix.exists()):
        return config

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    target_path = MODELS_DIR / source_path.name
    if source_path != target_path:
        if not target_path.exists():
            shutil.move(str(source_path), str(target_path))
        config.model_path = str(target_path)
        _save_runtime_config(service, config)
    return config


def get_service_status(service_key: str) -> dict[str, Any]:
    service = _service_from_key(service_key)
    _ensure_default_config(service)
    config = _load_runtime_config(service)
    plist_path = _launch_agent_path(service)

    installed = plist_path.exists()
    enabled = installed and not _is_disabled(service.launchd_label)
    model_available = bool(config.model_path and Path(config.model_path).expanduser().is_file())

    service_state = "not_installed"
    pid: int | None = None
    last_exit_code: int | None = None
    detail: str | None = None
    active = False

    if installed:
        result = _service_print(service.launchd_label)
        output = f"{result.stdout}\n{result.stderr}"
        if result.returncode == 0:
            pid = _parse_print_value(output, r"^\s*pid = (\d+)\s*$")
            last_exit_code = _parse_print_value(output, r"^\s*last exit code = (\d+)\s*$")
            active = pid is not None
            if active:
                service_state = "running"
            else:
                service_state = "enabled" if enabled else "disabled"
        else:
            detail = None if not enabled else (result.stderr or result.stdout).strip() or None
            service_state = "disabled" if not enabled else "stopped"

    listening = _can_connect(config.host, config.port)
    if active and not listening:
        service_state = "starting"
    elif not active and not model_available and config.model_path:
        service_state = "missing_model"
        if detail is None:
            detail = f"Model file not found: {config.model_path}"
    elif not active and not config.model_path:
        service_state = "missing_model"
        if detail is None:
            detail = "Model path is not configured"
    elif installed and not enabled:
        service_state = "disabled"

    return {
        "service_key": service.key,
        "service_name": service.label,
        "service_label": service.launchd_label,
        "installed": installed,
        "enabled": enabled,
        "active": active,
        "listening": listening,
        "state": service_state,
        "pid": pid,
        "host": config.host,
        "port": config.port,
        "model_alias": config.alias,
        "model_path": config.model_path,
        "model_available": model_available,
        "config_path": str(_config_path(service)),
        "runner_path": str(RUNNER_PATH),
        "ctx_size": config.ctx_size,
        "parallel": config.parallel,
        "batch_size": config.batch_size,
        "ubatch_size": config.ubatch_size,
        "gpu_layers": config.gpu_layers,
        "reasoning_budget": config.reasoning_budget,
        "chat_template_kwargs": config.chat_template_kwargs,
        "enable_jinja": config.enable_jinja,
        "no_warmup": config.no_warmup,
        "extra_args": config.extra_args,
        "last_exit_code": last_exit_code,
        "detail": detail,
    }


def _wait_for_status(service_key: str, timeout_seconds: float = 20.0) -> dict[str, Any]:
    deadline = time.time() + timeout_seconds
    last_status = get_service_status(service_key)
    while time.time() < deadline:
        status = get_service_status(service_key)
        last_status = status
        if status["state"] in {"running", "disabled", "stopped", "missing_model"}:
            return status
        time.sleep(0.5)
    return last_status


def update_service_config(service_key: str, payload: dict[str, Any]) -> dict[str, Any]:
    service = _service_from_key(service_key)
    _ensure_default_config(service)
    config = _load_runtime_config(service)

    if "model_path" in payload:
        config.model_path = str(payload["model_path"] or "").strip()
    if "host" in payload:
        config.host = str(payload["host"] or "").strip() or "127.0.0.1"
    if "port" in payload:
        config.port = _parse_int(str(payload["port"]), config.port)
    if "model_alias" in payload:
        config.alias = str(payload["model_alias"] or "").strip() or config.alias
    if "ctx_size" in payload:
        config.ctx_size = _parse_int(str(payload["ctx_size"]), config.ctx_size)
    if "parallel" in payload:
        config.parallel = _parse_int(str(payload["parallel"]), config.parallel)
    if "batch_size" in payload:
        config.batch_size = _parse_int(str(payload["batch_size"]), config.batch_size)
    if "ubatch_size" in payload:
        config.ubatch_size = _parse_int(str(payload["ubatch_size"]), config.ubatch_size)
    if "gpu_layers" in payload:
        config.gpu_layers = _parse_int(str(payload["gpu_layers"]), config.gpu_layers)
    if "reasoning_budget" in payload:
        config.reasoning_budget = _parse_int(str(payload["reasoning_budget"]), config.reasoning_budget)
    if "chat_template_kwargs" in payload:
        config.chat_template_kwargs = str(payload["chat_template_kwargs"] or "")
    if "enable_jinja" in payload:
        config.enable_jinja = bool(payload["enable_jinja"])
    if "no_warmup" in payload:
        config.no_warmup = bool(payload["no_warmup"])
    if "extra_args" in payload:
        config.extra_args = str(payload["extra_args"] or "")
    if "llama_server_bin" in payload:
        config.llama_server_bin = str(payload["llama_server_bin"] or "").strip()

    if config.port < 1 or config.port > 65535:
        raise ValueError("Port must be between 1 and 65535")
    if config.ctx_size < 256:
        raise ValueError("Context size must be at least 256")
    if config.parallel < 1:
        raise ValueError("Parallel must be at least 1")
    if config.batch_size < 1 or config.ubatch_size < 1:
        raise ValueError("Batch sizes must be positive integers")

    _save_runtime_config(service, config)
    return get_service_status(service_key)


def start_service(service_key: str) -> dict[str, Any]:
    service = _service_from_key(service_key)
    _ensure_default_config(service)
    config = _relocate_model_if_needed(service, _load_runtime_config(service))
    if not config.model_path:
        raise FileNotFoundError("Model path is not configured")
    if not Path(config.model_path).expanduser().is_file():
        raise FileNotFoundError(f"Model file not found: {config.model_path}")

    plist_path = _write_launch_agent(service)
    domain = _gui_domain()
    _kill_listener_on_port(config.port)
    _run(["launchctl", "enable", f"{domain}/{service.launchd_label}"], check=False)
    _run(["launchctl", "bootout", f"{domain}/{service.launchd_label}"], check=False)
    _run(["launchctl", "bootstrap", domain, str(plist_path)])
    _run(["launchctl", "kickstart", "-k", f"{domain}/{service.launchd_label}"])
    return _wait_for_status(service_key)


def stop_service(service_key: str) -> dict[str, Any]:
    service = _service_from_key(service_key)
    domain = _gui_domain()
    _run(["launchctl", "bootout", f"{domain}/{service.launchd_label}"], check=False)
    _run(["launchctl", "disable", f"{domain}/{service.launchd_label}"], check=False)
    return _wait_for_status(service_key, timeout_seconds=5.0)


def list_service_statuses() -> dict[str, Any]:
    return {
        "services": {
            service.key: get_service_status(service.key)
            for service in SERVICES
        }
    }


def _read_json_body(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    length = int(handler.headers.get("Content-Length", "0") or "0")
    if length <= 0:
        return {}
    raw_body = handler.rfile.read(length)
    if not raw_body:
        return {}
    parsed = json.loads(raw_body.decode("utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("JSON body must be an object")
    return parsed


class Handler(BaseHTTPRequestHandler):
    server_version = "LlmControl/2.0"

    def end_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        super().end_headers()

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"{self.address_string()} - {fmt % args}")

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.end_headers()

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        try:
            if path in {"/healthz", "/api/healthz"}:
                self._write_json(200, {"status": "ok"})
                return
            if path in {"/status", "/api/status"}:
                self._write_json(200, get_service_status("glm_47_flash"))
                return
            if path in {"/services", "/api/services"}:
                self._write_json(200, list_service_statuses())
                return
            service_key, action = self._parse_service_path(path)
            if service_key and action in {"status", "config", ""}:
                self._write_json(200, get_service_status(service_key))
                return
        except KeyError as exc:
            self._write_json(404, {"detail": str(exc)})
            return
        except Exception as exc:  # noqa: BLE001
            self._write_json(500, {"detail": str(exc)})
            return
        self._write_json(404, {"detail": "Not found"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            if path in {"/start", "/api/start"}:
                self._write_json(200, start_service("glm_47_flash"))
                return
            if path in {"/stop", "/api/stop"}:
                self._write_json(200, stop_service("glm_47_flash"))
                return
            service_key, action = self._parse_service_path(path)
            if service_key and action == "start":
                self._write_json(200, start_service(service_key))
                return
            if service_key and action == "stop":
                self._write_json(200, stop_service(service_key))
                return
            if service_key and action == "config":
                payload = _read_json_body(self)
                self._write_json(200, update_service_config(service_key, payload))
                return
        except FileNotFoundError as exc:
            self._write_json(400, {"detail": str(exc)})
            return
        except ValueError as exc:
            self._write_json(400, {"detail": str(exc)})
            return
        except KeyError as exc:
            self._write_json(404, {"detail": str(exc)})
            return
        except RuntimeError as exc:
            self._write_json(500, {"detail": str(exc)})
            return
        except json.JSONDecodeError as exc:
            self._write_json(400, {"detail": f"Invalid JSON body: {exc}"})
            return
        self._write_json(404, {"detail": "Not found"})

    def _parse_service_path(self, path: str) -> tuple[str | None, str]:
        normalized = path.removeprefix("/api")
        parts = [part for part in normalized.split("/") if part]
        if not parts or parts[0] != "services" or len(parts) < 2:
            return None, ""
        service_key = parts[1]
        action = parts[2] if len(parts) > 2 else ""
        return service_key, action

    def _write_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    APP_SUPPORT_DIR.mkdir(parents=True, exist_ok=True)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for service in SERVICES:
        _ensure_default_config(service)
    server = ThreadingHTTPServer((CONTROL_HOST, CONTROL_PORT), Handler)
    print(f"LLM control service listening on http://{CONTROL_HOST}:{CONTROL_PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
