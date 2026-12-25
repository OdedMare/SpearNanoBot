export interface RuntimeConfigField {
  group: string;
  path: string;
  kind: "toggle" | "text" | "nullable" | "number" | "duration" | "boolean" | "select" | "list" | "idle-compaction";
  options?: string[];
  when?: { path: string; value: string | boolean | string[] };
  manual?: boolean;
  min?: number;
  max?: number;
}

export type RuntimeConfigPage = "memory" | "runtime" | "advanced";

export const RUNTIME_CONFIG_GROUPS: { id: string; page: RuntimeConfigPage; enabledBy?: string }[] = [
  { id: "identity", page: "runtime" },
  { id: "memory", page: "memory" },
  { id: "chat", page: "advanced" },
  { id: "execution", page: "advanced" },
  { id: "sessions", page: "runtime" },
  { id: "tools", page: "runtime" },
  { id: "shell", page: "advanced", enabledBy: "tools.exec.enable" },
  { id: "proxy", page: "advanced" },
  { id: "safety", page: "advanced" },
  { id: "gateway", page: "advanced" },
];

export const SANDBOX_LAUNCHER_GROUP = "sandbox-launcher";

export const RUNTIME_CONFIG_FIELDS: RuntimeConfigField[] = [
  { group: "identity", path: "agents.defaults.timezone_mode", kind: "toggle", options: ["manual", "auto"] },
  { group: "identity", path: "agents.defaults.timezone", kind: "text", when: { path: "agents.defaults.timezone_mode", value: "manual" } },
  { group: "memory", path: "agents.defaults.dream.enabled", kind: "boolean" },
  { group: "execution", path: "agents.defaults.provider_retry_mode", kind: "toggle", options: ["standard", "persistent"] },
  { group: "execution", path: "agents.defaults.max_tool_iterations", kind: "number", min: 1 },
  { group: "execution", path: "agents.defaults.max_concurrent_subagents", kind: "number", min: 1 },
  { group: "execution", path: "agents.defaults.max_tool_result_chars", kind: "number", min: 1 },
  { group: "execution", path: "agents.defaults.tool_hint_max_length", kind: "number", min: 20, max: 500 },
  { group: "execution", path: "tools.max_session_messages_per_minute", kind: "number", min: 1 },
  { group: "sessions", path: "agents.defaults.session_ttl_minutes", kind: "idle-compaction", manual: true },
  { group: "tools", path: "tools.exec.enable", kind: "boolean" },
  { group: "tools", path: "tools.file.enable", kind: "boolean" },
  { group: "shell", path: "tools.exec.timeout", kind: "duration", min: 0 },
  { group: "shell", path: "tools.exec.path_prepend", kind: "text" },
  { group: "shell", path: "tools.exec.path_append", kind: "text" },
  { group: "shell", path: "tools.exec.sandbox", kind: "select", options: ["", "bwrap", "seatbelt"] },
  { group: SANDBOX_LAUNCHER_GROUP, path: "tools.exec.sandbox_launcher", kind: "text", manual: true },
  { group: "shell", path: "tools.exec.sandbox_ro_binds", kind: "list", when: { path: "tools.exec.sandbox", value: ["bwrap", "seatbelt"] } },
  { group: "shell", path: "tools.exec.sandbox_rw_binds", kind: "list", when: { path: "tools.exec.sandbox", value: ["bwrap", "seatbelt"] } },
  { group: "shell", path: "tools.exec.allowed_env_keys", kind: "list" },
  { group: "shell", path: "tools.exec.allow_patterns", kind: "list" },
  { group: "shell", path: "tools.exec.deny_patterns", kind: "list" },
  { group: "proxy", path: "network.proxy", kind: "nullable", manual: true },
  { group: "safety", path: "tools.restrict_to_workspace", kind: "boolean" },
  { group: "safety", path: "tools.webui_allow_remote_package_install", kind: "boolean" },
  { group: "safety", path: "tools.ssrf_whitelist", kind: "list" },
  { group: "gateway", path: "gateway.host", kind: "text", manual: true },
  { group: "gateway", path: "gateway.port", kind: "number", min: 1, max: 65535, manual: true },
  { group: "gateway", path: "gateway.restart_mode", kind: "select", options: ["auto", "exec", "spawn", "exit"] },
];
