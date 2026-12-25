import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi, afterEach, beforeEach, describe } from "vitest";
import { AboutSettings } from "@/components/settings/overview/OverviewSettings";
import type { SettingsPayload, McpPresetInfo } from "@/lib/types";
import { DEFAULT_LOCAL_PREFS, LOCAL_PREFS_STORAGE_KEY, readLocalPreferences, writeLocalPreferences } from "@/lib/local-preferences";
import { jsonResponse, settingsPayload, renderSettingsView, installSettingsViewTestHooks, selectToolType, requestMutationMock } from "@/tests/settings-test-utils";
import { useState } from "react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { SettingsFeature } from "@/components/settings/shared/SettingsFeature";
import { SettingsTextEditor } from "@/components/settings/shared/SettingsTextEditor";
import i18n, { loadAllLocaleResources, setAppLanguage } from "@/i18n";
import { SharedProxyEditor } from "@/components/settings/shared/SharedProxyEditor";

describe("settings-overview", () => {
  const thirdPartyBrandNotice =
    "Product names, logos, and brands are property of their respective owners. Use is for identification only and does not imply endorsement.";

  function resetOverviewView() {
    cleanup();
    localStorage.removeItem(LOCAL_PREFS_STORAGE_KEY);
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => {})));
  }

  describe("Settings overview and appearance", () => {
    installSettingsViewTestHooks();

    it("shows the installed version on About without links or network checks", () => {
      resetOverviewView();
      const fetcher = vi.fn();
      vi.stubGlobal("fetch", fetcher);
      const payload = settingsPayload();
      render(<AboutSettings settings={{ ...payload, version: { current: "0.5.1", commit: "abcdef1234567890" } }} />);
      expect(screen.getByText("v0.5.1 (abcdef1)")).toBeVisible();
      expect(screen.queryByRole("link")).not.toBeInTheDocument();
      expect(fetcher).not.toHaveBeenCalled();
    });

    it("preserves independent notification preferences and local or cross-tab opt-outs", () => {
      writeLocalPreferences({ ...DEFAULT_LOCAL_PREFS, notificationSound: true });
      renderSettingsView({ initialSection: "appearance", initialSettings: settingsPayload(), showSidebar: true });
      fireEvent.click(screen.getByRole("button", { name: "Notifications" }));
      expect(screen.getByRole("switch", { name: "Browser notifications" })).toHaveAttribute("aria-checked", "false");
      const sound = screen.getByRole("switch", { name: "Completion sound" });
      expect(sound).toHaveAttribute("aria-checked", "true");
      fireEvent.click(sound);
      expect(readLocalPreferences()).toMatchObject({ browserNotifications: false, notificationSound: false });

      for (const source of ["local", "other tab"] as const) {
        resetOverviewView();
        writeLocalPreferences({ ...DEFAULT_LOCAL_PREFS, browserNotifications: true, notificationSound: true });
        renderSettingsView({ initialSection: "appearance", initialSettings: settingsPayload(), showSidebar: true });
        act(() => {
          const next = { ...readLocalPreferences(), browserNotifications: false };
          if (source === "local") writeLocalPreferences(next);
          else {
            localStorage.setItem(LOCAL_PREFS_STORAGE_KEY, JSON.stringify(next));
            window.dispatchEvent(new StorageEvent("storage", { key: LOCAL_PREFS_STORAGE_KEY }));
          }
        });
        fireEvent.click(screen.getByRole("switch", { name: "Code wrapping" }));
        expect(readLocalPreferences(), source).toMatchObject({ browserNotifications: false, notificationSound: true, codeWrap: false });
      }
    });

    it("keeps Appearance editable while gateway settings fail and surfaces explicit native restart errors", async () => {
      let rejectSettings!: (reason: Error) => void;
      const pendingSettings = new Promise<Response>((_, reject) => { rejectSettings = reject; });
      vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => String(input) === "/api/settings"
        ? pendingSettings : new Promise<Response>(() => {})));
      renderSettingsView({ initialSection: "appearance", initialSettings: null, showSidebar: true });
      const input = screen.getByRole("spinbutton", { name: "Custom text size" });
      fireEvent.focus(input);
      fireEvent.change(input, { target: { value: "22" } });
      await waitFor(() => expect(readLocalPreferences().customReadingTextSize).toBe(22));
      await act(async () => { rejectSettings(new Error("Gateway unavailable")); });
      expect(screen.getByRole("spinbutton", { name: "Custom text size" })).toBe(input);
      fireEvent.change(input, { target: { value: "24" } });
      await waitFor(() => expect(readLocalPreferences().customReadingTextSize).toBe(24));
      expect(screen.queryByText("Gateway unavailable")).not.toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Models" }));
      expect(await screen.findByText("Gateway unavailable")).toBeVisible();

      resetOverviewView();
      const restart = vi.fn().mockRejectedValue(new Error("Engine restart failed"));
      renderSettingsView({ initialSection: "appearance", showSidebar: true,
        initialSettings: { ...settingsPayload(), surface: "native", runtime_capabilities: { can_restart_engine: true, can_open_logs: false, can_export_diagnostics: false } },
        onNativeEngineRestart: restart });
      fireEvent.click(screen.getByRole("button", { name: "Restart" }));
      expect(await screen.findByText("Engine restart failed")).toBeVisible();
      expect(restart).toHaveBeenCalledTimes(1);
      expect(screen.getByRole("spinbutton", { name: "Custom text size" })).toBeEnabled();
    });

    it("persists reading size presets, custom size validation, keyboard editing, and cross-tab draft recovery", async () => {
      const previous = { ...DEFAULT_LOCAL_PREFS, codeWrap: false, brandLogos: false, notificationSound: true };
      writeLocalPreferences(previous);
      renderSettingsView({ initialSection: "appearance", initialSettings: settingsPayload() });
      expect(screen.getByRole("radio", { name: "Standard reading text" })).toBeChecked();
      fireEvent.click(screen.getByRole("radio", { name: "Large reading text" }));
      await waitFor(() => expect(readLocalPreferences()).toEqual({ ...previous, readingTextSize: "large" }));
      expect(screen.getByRole("radio", { name: "Large reading text" })).toBeChecked();

      resetOverviewView();
      writeLocalPreferences({ ...DEFAULT_LOCAL_PREFS, notificationSound: true, codeWrap: false });
      renderSettingsView({ initialSection: "appearance", initialSettings: settingsPayload() });
      fireEvent.focus(screen.getByRole("spinbutton", { name: "Custom text size" }));
      const input = screen.getByRole("spinbutton", { name: "Custom text size" });
      fireEvent.change(input, { target: { value: "" } });
      expect(readLocalPreferences().customReadingTextSize).toBe(18);
      fireEvent.change(input, { target: { value: "24" } });
      await waitFor(() => expect(readLocalPreferences()).toMatchObject({
        readingTextSize: "custom", customReadingTextSize: 24, notificationSound: true, codeWrap: false,
      }));
      fireEvent.click(screen.getByRole("radio", { name: "Standard reading text" }));
      fireEvent.focus(screen.getByRole("spinbutton", { name: "Custom text size" }));
      expect(screen.getByRole("spinbutton", { name: "Custom text size" })).toHaveValue(24);
      const currentInput = screen.getByRole("spinbutton", { name: "Custom text size" });
      fireEvent.change(currentInput, { target: { value: "21" } });
      expect(readLocalPreferences().customReadingTextSize).toBe(21);
      fireEvent.change(currentInput, { target: { value: "40" } });
      fireEvent.blur(currentInput);
      expect(currentInput).toHaveValue(40);
      expect(currentInput).toHaveAttribute("aria-invalid", "true");
      expect(readLocalPreferences().customReadingTextSize).toBe(21);
      const invalidAlert = await screen.findByRole("alert");
      expect(invalidAlert).toHaveTextContent("Your text remains at 21 px.");
      expect(currentInput.getAttribute("aria-describedby")).toContain(invalidAlert.id);
      fireEvent.change(currentInput, { target: { value: "22" } });
      expect(currentInput).not.toHaveAttribute("aria-invalid", "true");
      expect(readLocalPreferences().customReadingTextSize).toBe(22);

      resetOverviewView();
      writeLocalPreferences({ ...DEFAULT_LOCAL_PREFS, readingTextSize: "custom" });
      renderSettingsView({ initialSection: "appearance", initialSettings: settingsPayload() });
      const kbInput = screen.getByRole("spinbutton", { name: "Custom text size" });
      act(() => kbInput.focus());
      fireEvent.change(kbInput, { target: { value: "40" } });
      fireEvent.keyDown(kbInput, { key: "Enter" });
      expect(kbInput).toHaveFocus();
      expect(kbInput).toHaveAttribute("aria-invalid", "true");
      expect(await screen.findByRole("tooltip")).toHaveTextContent("Your text remains at 18 px.");
      expect(readLocalPreferences().customReadingTextSize).toBe(18);
      fireEvent.keyDown(kbInput, { key: "Escape" });
      expect(kbInput).toHaveValue(18);
      expect(kbInput).not.toHaveAttribute("aria-invalid", "true");
      fireEvent.change(kbInput, { target: { value: "22" } });
      fireEvent.keyDown(kbInput, { key: "Enter" });
      expect(kbInput).not.toHaveFocus();
      expect(readLocalPreferences().customReadingTextSize).toBe(22);

      for (const draft of ["", "40"]) {
        resetOverviewView();
        writeLocalPreferences({ ...DEFAULT_LOCAL_PREFS, readingTextSize: "custom", customReadingTextSize: 24 });
        renderSettingsView({ initialSection: "appearance", initialSettings: settingsPayload() });
        fireEvent.change(screen.getByRole("spinbutton", { name: "Custom text size" }), { target: { value: draft } });
        act(() => {
          localStorage.setItem(LOCAL_PREFS_STORAGE_KEY, JSON.stringify({ ...readLocalPreferences(), schemaVersion: 1, readingTextSize: "small" }));
          window.dispatchEvent(new StorageEvent("storage", { key: LOCAL_PREFS_STORAGE_KEY }));
        });
        await waitFor(() => expect(screen.getByRole("radio", { name: "Small reading text" })).toBeChecked());
        fireEvent.focus(screen.getByRole("spinbutton", { name: "Custom text size" }));
        expect(screen.getByRole("spinbutton", { name: "Custom text size" }), JSON.stringify(draft)).toHaveValue(24);
      }
    });

    it("persists edit preview mode, shows brand logo tooltip, publishes settings, and handles pending empty Apps catalog", async () => {
      renderSettingsView({ initialSection: "appearance", initialSettings: settingsPayload(), showSidebar: true });
      expect(screen.getByText("Edit preview")).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Diff" }));
      await waitFor(() => {
        const saved = JSON.parse(localStorage.getItem("nanobot-webui.settings-preferences") || "{}");
        expect(saved.fileEditDisplayMode).toBe("diff");
      });
      fireEvent.click(screen.getByRole("button", { name: "Brand logos" }));
      expect(await screen.findByRole("tooltip")).toHaveTextContent(thirdPartyBrandNotice);

      resetOverviewView();
      const payload = settingsPayload();
      const onSettingsChange = vi.fn();
      vi.stubGlobal(
        "fetch",
        vi.fn(async (input: RequestInfo | URL) => {
          const url = String(input);
          if (url === "/api/settings") return jsonResponse(payload);
          if (url === "/api/settings/cli-apps") {
            return jsonResponse({ apps: [], installed_count: 0, catalog_updated_at: null, catalog_refresh_pending: true });
          }
          if (url === "/api/settings/mcp-presets") {
            return jsonResponse({ presets: [], installed_count: 0 });
          }
          return { ok: false, status: 404, json: async () => ({}) } as Response;
        }),
      );

      renderSettingsView({ onSettingsChange });
      await waitFor(() => expect(onSettingsChange).toHaveBeenCalledWith(payload));
      expect(await screen.findByText("No tools available")).toBeInTheDocument();
      await selectToolType("MCP");
      expect(await screen.findByText("Add MCP")).toBeInTheDocument();
    });

    it("displays token activity, coalesces focus refreshes, and aligns activity days with configured timezone", async () => {
      const usagePayload: SettingsPayload = {
        ...settingsPayload(),
        usage: {
          days: [{
            date: new Date().toISOString().slice(0, 10),
            input_tokens: 1200,
            output_tokens: 300,
            cache_read_tokens: 500,
            cache_write_tokens: 0,
            cache_read_observed_input_tokens: 1200,
            cache_write_observed_input_tokens: 1200,
            total_tokens: 1500,
            requests: 2,
          }],
          total_tokens: 1500,
          total_tokens_30d: 1500,
          total_tokens_365d: 1500,
          peak_day_tokens: 1500,
          current_streak_days: 1,
          longest_streak_days: 1,
          active_days_30d: 1,
          requests_30d: 2,
          updated_at: "2026-06-03T00:00:00Z",
        },
      };
      vi.stubGlobal(
        "fetch",
        vi.fn(async (input: RequestInfo | URL) => {
          const url = String(input);
          if (url === "/api/settings") return jsonResponse(usagePayload);
          if (url === "/api/settings/usage") return jsonResponse(usagePayload.usage);
          if (url === "/api/settings/cli-apps") return jsonResponse({ apps: [], installed_count: 0 });
          if (url === "/api/settings/mcp-presets") return jsonResponse({ presets: [], installed_count: 0 });
          return { ok: false, status: 404, json: async () => ({}) } as Response;
        }),
      );
      renderSettingsView({ initialSection: "overview" });
      expect(await screen.findByLabelText("1,500 tokens in the last 30 days")).toBeInTheDocument();
      expect(screen.getByText("Token usage")).toBeInTheDocument();

      resetOverviewView();
      const emptyUsagePayload: SettingsPayload = {
        ...settingsPayload(),
        usage: {
          days: [],
          total_tokens: 0,
          total_tokens_30d: 0,
          total_tokens_365d: 0,
          peak_day_tokens: 0,
          current_streak_days: 0,
          longest_streak_days: 0,
          active_days_30d: 0,
          requests_30d: 0,
          updated_at: null,
        },
      };
      let resolveUsage!: (response: Response) => void;
      const pendingUsage = new Promise<Response>((resolve) => { resolveUsage = resolve; });
      const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/settings") return jsonResponse(emptyUsagePayload);
        if (url === "/api/settings/usage") return pendingUsage;
        return jsonResponse({});
      });
      vi.stubGlobal("fetch", fetchMock);
      renderSettingsView({ initialSection: "overview", initialSettings: emptyUsagePayload });
      await waitFor(() => {
        expect(fetchMock.mock.calls.filter(([input]) => String(input) === "/api/settings/usage")).toHaveLength(1);
      });
      window.dispatchEvent(new Event("focus"));
      window.dispatchEvent(new Event("focus"));
      expect(fetchMock.mock.calls.filter(([input]) => String(input) === "/api/settings/usage")).toHaveLength(1);
      await act(async () => {
        resolveUsage(jsonResponse(emptyUsagePayload.usage));
        await pendingUsage;
      });

      resetOverviewView();
      vi.useFakeTimers();
      vi.setSystemTime(new Date("2026-06-02T18:00:00Z"));
      const basePayload = settingsPayload();
      const tzPayload: SettingsPayload = {
        ...basePayload,
        agent: { ...basePayload.agent, timezone: "Asia/Shanghai" },
        usage: {
          days: [{
            date: "2026-06-03",
            input_tokens: 1200,
            output_tokens: 300,
            cache_read_tokens: 500,
            cache_write_tokens: 0,
            cache_read_observed_input_tokens: 1200,
            cache_write_observed_input_tokens: 1200,
            total_tokens: 1500,
            requests: 2,
          }],
          total_tokens: 1500,
          total_tokens_30d: 1500,
          total_tokens_365d: 1500,
          peak_day_tokens: 1500,
          current_streak_days: 1,
          longest_streak_days: 1,
          active_days_30d: 1,
          requests_30d: 2,
          updated_at: "2026-06-03T00:00:00Z",
        },
      };
      renderSettingsView({ initialSection: "overview", initialSettings: tzPayload });
      expect(screen.getByLabelText(/2026-06-03: 1,500 tokens, 2 requests/)).toBeInTheDocument();

      resetOverviewView();
      const studioMock = vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/settings") return jsonResponse(usagePayload);
        if (url.startsWith("/api/settings/usage")) return jsonResponse(usagePayload.usage);
        return jsonResponse({});
      });
      vi.stubGlobal("fetch", studioMock);
      renderSettingsView({ initialSection: "overview", initialSettings: usagePayload, showSidebar: true });
      fireEvent.click(screen.getByRole("button", { name: "View details" }));
      expect(await screen.findByTestId("token-usage-page")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Usage" })).toHaveAttribute("aria-current", "page");
      await waitFor(() => {
        expect(studioMock.mock.calls.some(([input]) => String(input) === "/api/settings/usage?details=true")).toBe(true);
      });
    });

    it("keeps Notifications editable on gateway load failure, supports Retry recovery, keeps inset focus rings, and renders inline reading size alerts", async () => {
      let attempts = 0;
      const loadedPayload = settingsPayload();
      vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/settings") {
          attempts += 1;
          if (attempts === 1) throw new Error("Gateway unavailable");
          return jsonResponse(loadedPayload);
        }
        return jsonResponse({});
      }));

      renderSettingsView({ initialSection: "notifications", initialSettings: null, showSidebar: true });
      const sound = screen.getByRole("switch", { name: "Completion sound" });
      expect(sound).toBeEnabled();
      fireEvent.click(sound);
      expect(readLocalPreferences().notificationSound).toBe(true);
      expect(screen.queryByText("Gateway unavailable")).not.toBeInTheDocument();

      fireEvent.click(screen.getByRole("button", { name: "Models" }));
      expect(await screen.findByRole("alert")).toHaveTextContent("Gateway unavailable");
      fireEvent.click(screen.getByRole("button", { name: "Retry" }));
      await waitFor(() => expect(attempts).toBe(2));
      await waitFor(() => expect(screen.queryByText("Gateway unavailable")).not.toBeInTheDocument());

      resetOverviewView();
      renderSettingsView({ initialSection: "overview", initialSettings: settingsPayload(), showSidebar: true });
      const overviewRow = screen.getAllByRole("button").find((item) => item.className.includes("focus-visible:ring-inset"))!;
      expect(overviewRow.className).toContain("focus-visible:ring-inset");
      fireEvent.click(screen.getByRole("button", { name: "About" }));
      expect(screen.queryByRole("link")).not.toBeInTheDocument();

      resetOverviewView();
      writeLocalPreferences({ ...DEFAULT_LOCAL_PREFS, readingTextSize: "custom", customReadingTextSize: 21 });
      renderSettingsView({ initialSection: "appearance", initialSettings: settingsPayload() });
      const sizeInput = screen.getByRole("spinbutton", { name: "Custom text size" });
      fireEvent.focus(sizeInput);
      fireEvent.change(sizeInput, { target: { value: "40" } });
      fireEvent.blur(sizeInput);
      const alert = screen.getByRole("alert");
      expect(alert).toHaveTextContent("Your text remains at 21 px.");
      expect(sizeInput.getAttribute("aria-describedby")).toContain(alert.id);
    });
  });
});

describe("settings-feature-focus", () => {
  function FeatureFixture({ saveOnClose = false }: { saveOnClose?: boolean }) {
    const [enabled, setEnabled] = useState(false);
    const [saving, setSaving] = useState(false);
    return <SettingsFeature title="Example feature" enabled={enabled} disabled={saving}
      onChange={setEnabled} onClose={() => { if (saveOnClose) setSaving(true); }}>
      <p>Configuration</p>
    </SettingsFeature>;
  }

  it.each(["title", "configure", "toggle"] as const)("returns Escape to the actual %s opener", async (opener) => {
    const user = userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
    render(<FeatureFixture />);
    const trigger = opener === "toggle" ? screen.getByRole("switch", { name: "Example feature" })
      : screen.getByRole("button", { name: opener === "title" ? "Example feature" : "Configure" });
    await user.click(trigger);
    await screen.findByRole("dialog");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it("returns Escape to Configure when saving disables the opening switch", async () => {
    const user = userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
    render(<FeatureFixture saveOnClose />);
    const toggle = screen.getByRole("switch", { name: "Example feature" });
    toggle.focus();
    await user.keyboard(" ");
    await screen.findByRole("dialog");
    expect(toggle).toBeChecked();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(toggle).toBeDisabled();
    await waitFor(() => expect(screen.getByRole("button", { name: "Configure" })).toHaveFocus());
  });
});

describe("settings-text-editor", () => {
  beforeEach(async () => { await i18n.changeLanguage("en"); });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); });

  describe("settings text editor copy", () => {
    it.each([undefined, "", "  ", "Headers", " Headers "])(
      "does not repeat its title as a description (%s)", async (description) => {
        const warning = vi.spyOn(console, "warn");
        render(<SettingsTextEditor title="Headers" description={description} value="{}" onSave={vi.fn()} />);
        fireEvent.click(screen.getByRole("button", { name: "Headers" }));
        const dialog = await screen.findByRole("dialog", { name: "Headers" });
        expect(within(dialog).getAllByText("Headers")).toHaveLength(1);
        expect(dialog).not.toHaveAttribute("aria-describedby");
        expect(dialog).toHaveAccessibleDescription("");
        expect(within(dialog).getByRole("textbox", { name: "Headers" })).toHaveValue("{}");
        expect(within(dialog).getByRole("textbox", { name: "Headers" })).toHaveFocus();
        expect(warning).not.toHaveBeenCalled();
      },
    );

    it("keeps meaningful help associated with the dialog and saves edited values", async () => {
      const warning = vi.spyOn(console, "warn");
      const save = vi.fn();
      const help = "Use a JSON object for additional request headers.";
      render(<SettingsTextEditor title="Headers" description={help} value="{}" onSave={save} />);
      fireEvent.click(screen.getByRole("button", { name: "Headers" }));
      const dialog = await screen.findByRole("dialog", { name: "Headers" });
      expect(dialog).toHaveAccessibleDescription(help);
      expect(within(dialog).getAllByText(help)).toHaveLength(1);
      fireEvent.change(within(dialog).getByRole("textbox", { name: "Headers" }), { target: { value: '{"Accept":"application/json"}' } });
      fireEvent.click(within(dialog).getByRole("button", { name: i18n.t("settings.actions.save") }));
      expect(save).toHaveBeenCalledWith('{"Accept":"application/json"}');
      await waitFor(() => expect(dialog).not.toBeInTheDocument());
      expect(warning).not.toHaveBeenCalled();
    });
  });
});

describe("settings-search", () => {
  function payloadWithRuntimeConfig() {
    return {
      ...settingsPayload(),
      runtime_config: {
        "agents.defaults.timezone_mode": "auto",
        "agents.defaults.timezone": "UTC",
        "agents.defaults.dream.enabled": false,
        "agents.defaults.session_ttl_minutes": 15,
        "tools.exec.enable": true,
        "tools.exec.timeout": 120,
        "tools.exec.sandbox": "",
        "tools.web.enable": false,
        "tools.web.use_proxy": false,
        "network.proxy": "http://127.0.0.1:7890",
        "gateway.host": "127.0.0.1",
        "gateway.port": 18790,
      },
    };
  }

  describe("Settings sidebar search", () => {
    installSettingsViewTestHooks();

    it("expands from the magnifying glass, shows a popup only when matches exist, and collapses on Escape or outside click", async () => {
      await setAppLanguage("en");
      const user = userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
      renderSettingsView({
        initialSection: "overview",
        showSidebar: true,
        initialSettings: payloadWithRuntimeConfig(),
      });

      const trigger = screen.getByRole("button", { name: "Search settings" });
      expect(screen.queryByRole("combobox", { name: "Search settings" })).not.toBeInTheDocument();
      expect(screen.queryByRole("listbox", { name: "Search settings" })).not.toBeInTheDocument();

      await user.click(trigger);
      const input = screen.getByRole("combobox", { name: "Search settings" });
      expect(input).toHaveFocus();
      expect(input).toHaveAttribute("aria-autocomplete", "list");
      expect(input).toHaveAttribute("aria-expanded", "false");
      expect(screen.queryByRole("listbox", { name: "Search settings" })).not.toBeInTheDocument();

      await user.type(input, "zzzz-no-such-setting");
      await waitFor(() => {
        expect(screen.queryByRole("listbox", { name: "Search settings" })).not.toBeInTheDocument();
      });

      await user.keyboard("{Escape}");
      expect(screen.queryByRole("combobox", { name: "Search settings" })).not.toBeInTheDocument();
      await waitFor(() => expect(screen.getByRole("button", { name: "Search settings" })).toHaveFocus());
    });

    it("jumps to the clicked setting across sections and collapses back to the icon", async () => {
      await setAppLanguage("en");
      const user = userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
      renderSettingsView({
        initialSection: "overview",
        showSidebar: true,
        initialSettings: payloadWithRuntimeConfig(),
      });

      await user.click(screen.getByRole("button", { name: "Search settings" }));
      const input = screen.getByRole("combobox", { name: "Search settings" });
      await user.type(input, "network.proxy");

      const list = await screen.findByRole("listbox", { name: "Search settings" });
      await user.click(within(list).getByRole("option", { name: /proxy/i }));

      expect(screen.queryByRole("combobox", { name: "Search settings" })).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Search settings" })).toBeVisible();

      const proxyInput = await screen.findByRole("textbox", { name: /proxy/i });
      await waitFor(() => expect(proxyInput).toHaveFocus());
    });

    it("does not offer settings for online features", async () => {
      await setAppLanguage("en");
      const user = userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
      renderSettingsView({ initialSection: "overview", showSidebar: true, initialSettings: payloadWithRuntimeConfig() });
      await user.click(screen.getByRole("button", { name: "Search settings" }));
      const input = screen.getByRole("combobox", { name: "Search settings" });
      for (const term of ["Jina reader", "Image generation", "Langfuse", "Transcription"]) {
        await user.clear(input);
        await user.type(input, term);
        await waitFor(() => expect(screen.queryByRole("listbox", { name: "Search settings" }), term).not.toBeInTheDocument());
      }
    });

    it("prevents desktop popover mouseDown on listbox padding or scrollbar from blurring the input", async () => {
      const user = userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
      renderSettingsView({
        initialSection: "overview",
        showSidebar: true,
        initialSettings: payloadWithRuntimeConfig(),
      });

      await user.click(screen.getByRole("button", { name: "Search settings" }));
      const input = await screen.findByRole("combobox", { name: "Search settings" });
      await user.type(input, "a");

      const listbox = await screen.findByRole("listbox", { name: "Search settings" });
      const downEvent = new MouseEvent("mousedown", { bubbles: true, cancelable: true });
      listbox.dispatchEvent(downEvent);
      expect(downEvent.defaultPrevented).toBe(true);
      expect(input).toHaveFocus();
      expect(listbox).toBeVisible();
    });

    it("supports Chinese aliases and English terms in zh-CN and works on mobile header", async () => {
      await loadAllLocaleResources();
      await setAppLanguage("zh-CN");
      try {
        vi.stubGlobal(
          "matchMedia",
          vi.fn((query: string) => ({
            matches: query === "(max-width: 1023px)",
            media: query,
            onchange: null,
            addEventListener: vi.fn(),
            removeEventListener: vi.fn(),
            addListener: vi.fn(),
            removeListener: vi.fn(),
            dispatchEvent: vi.fn(),
          })),
        );
        const user = userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
        renderSettingsView({
          initialSection: "overview",
          showSidebar: true,
          initialSettings: payloadWithRuntimeConfig(),
        });

        await user.click(screen.getByRole("button", { name: "搜索设置" }));
        const input = await screen.findByRole("combobox", { name: "搜索设置" });

        await user.type(input, "隔离命令");
        const list = await screen.findByRole("listbox", { name: "搜索设置" });
        expect(within(list).getByRole("option", { name: /命令沙箱/ })).toBeVisible();

        await user.clear(input);
        await user.type(input, "code wrap");
        const wrapOption = await within(await screen.findByRole("listbox", { name: "搜索设置" })).findByRole("option", {
          name: /代码换行/,
        });
        await user.click(wrapOption);

        const wrapSwitch = await screen.findByRole("switch", { name: "代码换行" });
        await waitFor(() => expect(wrapSwitch).toHaveFocus());
      } finally {
        cleanup();
        await act(async () => {
          await setAppLanguage("en");
        });
      }
    });

    it("wires combobox ARIA active descendant and scrolls active results on ArrowDown and ArrowUp", async () => {
      await setAppLanguage("en");
      const user = userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
      const scrollIntoView = vi.fn();
      const originalScrollIntoView = Element.prototype.scrollIntoView;
      Element.prototype.scrollIntoView = scrollIntoView;
      try {
        renderSettingsView({
          initialSection: "overview",
          showSidebar: true,
          initialSettings: payloadWithRuntimeConfig(),
        });

        await user.click(screen.getByRole("button", { name: "Search settings" }));
        const input = screen.getByRole("combobox", { name: "Search settings" });
        await user.type(input, "a");

        const list = await screen.findByRole("listbox", { name: "Search settings" });
        const options = within(list).getAllByRole("option");
        expect(options.length).toBeGreaterThan(1);
        expect(input).toHaveAttribute("aria-expanded", "true");
        expect(input).toHaveAttribute("aria-controls", list.id);
        expect(input).toHaveAttribute("aria-activedescendant", options[0].id);
        expect(options[0].parentElement).toHaveAttribute("role", "none");

        scrollIntoView.mockClear();
        await user.keyboard("{ArrowDown}");
        expect(input).toHaveAttribute("aria-activedescendant", options[1].id);
        expect(scrollIntoView).toHaveBeenCalledWith({ block: "nearest" });

        scrollIntoView.mockClear();
        await user.keyboard("{ArrowUp}");
        expect(input).toHaveAttribute("aria-activedescendant", options[0].id);
        expect(scrollIntoView).toHaveBeenCalledWith({ block: "nearest" });
      } finally {
        Element.prototype.scrollIntoView = originalScrollIntoView;
      }
    });
  });
});

describe("shared-proxy-editor", () => {
  function editor(initial: string) {
    let current = initial;
    function Harness() {
      const [value, setValue] = useState(initial);
      return <SharedProxyEditor value={value} onChange={(next) => { current = next; setValue(next); }} />;
    }
    render(<Harness />);
    return () => current;
  }

  describe("Shared proxy editor", () => {
    beforeEach(async () => { await i18n.changeLanguage("en"); });

    it("shows an existing URL password only in a masked password field", () => {
      const value = editor("http://user:p%40ss@proxy:8080");
      expect(screen.getByRole("textbox", { name: "Shared proxy" })).toHaveValue("http://proxy:8080");
      expect(screen.getByRole("textbox", { name: "Username" })).toHaveValue("user");
      expect(screen.getByLabelText("Password")).toHaveAttribute("type", "password");
      expect(screen.getByLabelText("Password")).toHaveValue("p@ss");
      fireEvent.change(screen.getByRole("textbox", { name: "Shared proxy" }), { target: { value: "http://new:8080" } });
      expect(value()).toBe("http://user:p%40ss@new:8080");
      fireEvent.click(screen.getByRole("button", { name: "Authentication (optional)" }));
      expect(value()).toBe("http://user:p%40ss@new:8080");
      expect(screen.queryByLabelText("Password")).not.toBeInTheDocument();
    });

    it("keeps pasted authentication out of the plain address and encodes credential edits", () => {
      const value = editor("");
      const address = screen.getByRole("textbox", { name: "Shared proxy" });
      fireEvent.change(address, { target: { value: "http://user:secret@proxy:8080" } });
      expect(address).toHaveValue("http://proxy:8080");
      expect(screen.getByLabelText("Password")).toHaveAttribute("type", "password");
      fireEvent.change(screen.getByLabelText("Username"), { target: { value: "new@user" } });
      fireEvent.change(screen.getByLabelText("Password"), { target: { value: "p:@ %密" } });
      expect(value()).toBe("http://new%40user:p%3A%40%20%25%E5%AF%86@proxy:8080");
      expect(address).toHaveValue("http://proxy:8080");
    });

    it("preserves whole-URL environment references and explains where authentication is set", () => {
      const value = editor("${FULL_PROXY}");
      fireEvent.click(screen.getByRole("button", { name: "Authentication (optional)" }));
      expect(screen.getByText("Set authentication in the referenced proxy URL.")).toBeVisible();
      expect(screen.queryByLabelText("Password")).not.toBeInTheDocument();
      expect(value()).toBe("${FULL_PROXY}");
    });
  });
});

describe("shared-proxy-setup", () => {
  const preset: McpPresetInfo = {
    name: "docs", display_name: "Docs MCP", category: "productivity", description: "Docs",
    docs_url: "https://example.com", transport: "streamableHttp", auth: null, requires: "", note: "",
    install_supported: true, installed: true, configured: true, available: true, status: "configured",
    runtime_status: "connected", required_fields: [], connection_summary: "https://example.com/mcp",
    tool_count: 2, tool_names: ["search_docs", "write_note"], enabled_tools: ["*"], source: "custom",
  };

  function installProxySettings() {
    const settings = { ...settingsPayload(), runtime_config: { "network.proxy": null } };
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/settings") return jsonResponse(settings);
      if (url === "/api/settings/cli-apps") return jsonResponse({ apps: [], installed_count: 0 });
      if (url === "/api/settings/mcp-presets") return jsonResponse({ presets: [preset], installed_count: 1 });
      return jsonResponse({});
    }));
    return { settings, saved: { ...settings, runtime_config: { "network.proxy": "http://127.0.0.1:7890" }, requires_restart: true } };
  }

  async function openMcpSetup() {
    await selectToolType("MCP");
    fireEvent.click(await screen.findByRole("button", { name: "Manage Docs MCP" }));
    const parent = await screen.findByRole("dialog", { name: "Docs MCP" });
    fireEvent.click(within(parent).getByRole("tab", { name: "Connection" }));
    fireEvent.click(within(parent).getByRole("button", { name: "Configure proxy" }));
    return { parent, setup: await screen.findByRole("dialog", { name: "Shared proxy" }) };
  }

  describe("Inline shared proxy setup", () => {
    installSettingsViewTestHooks();

    it("keeps custom Provider fields across cancel and successful setup without enabling proxy", async () => {
      const user = userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
      const { settings, saved } = installProxySettings();
      renderSettingsView({ initialSection: "models", initialSettings: settings });
      await user.click(await screen.findByRole("button", { name: "Manage providers" }));
      await user.click(screen.getByRole("button", { name: "Add provider" }));
      await user.click(await screen.findByRole("button", { name: "Custom" }));
      const parent = screen.getByRole("dialog", { name: "Custom" });
      const name = within(parent).getByPlaceholderText("My model provider");
      const url = within(parent).getByPlaceholderText("https://api.example.com/v1");
      const key = within(parent).getByPlaceholderText("Enter API key");
      await user.type(name, "Keep this draft");
      await user.click(url);
      await user.paste("https://gateway.example/v1");
      await user.click(key);
      await user.paste("draft-key");
      await user.click(within(parent).getByRole("button", { name: "Advanced options" }));
      await user.click(within(parent).getByRole("button", { name: "Configure proxy" }));
      let setup = await screen.findByRole("dialog", { name: "Shared proxy" });
      let proxy = within(setup).getByRole("textbox");
      await user.click(proxy);
      await user.paste("http://127.0.0.1:7890");
      expect(proxy).toHaveValue("http://127.0.0.1:7890");
      await user.click(within(setup).getByRole("button", { name: "Cancel" }));
      expect(name).toHaveValue("Keep this draft");
      expect(url).toHaveValue("https://gateway.example/v1");
      expect(key).toHaveValue("draft-key");
      expect(requestMutationMock).not.toHaveBeenCalled();
      await user.click(within(parent).getByRole("button", { name: "Configure proxy" }));
      setup = await screen.findByRole("dialog", { name: "Shared proxy" });
      proxy = within(setup).getByRole("textbox");
      expect(proxy).toHaveValue("");
      await user.click(proxy);
      await user.paste("http://127.0.0.1:7890");
      requestMutationMock.mockResolvedValueOnce(saved);
      await user.click(within(setup).getByRole("button", { name: "Save" }));
      await waitFor(() => expect(screen.queryByRole("dialog", { name: "Shared proxy" })).not.toBeInTheDocument());
      expect(await screen.findByRole("dialog", { name: "Custom" })).toBe(parent);
      expect(name).toHaveValue("Keep this draft");
      expect(url).toHaveValue("https://gateway.example/v1");
      expect(key).toHaveValue("draft-key");
      expect(within(parent).getByRole("switch", { name: "Use proxy" })).not.toBeChecked();
      expect(requestMutationMock).toHaveBeenCalledTimes(1);
      expect(requestMutationMock).toHaveBeenCalledWith("settings.runtime_config.update", { values: { "network.proxy": "http://127.0.0.1:7890" } }, 20_000);
    });

    it("saves optional credentials from inline setup without enabling the consumer", async () => {
      const { settings, saved } = installProxySettings();
      renderSettingsView({ initialSection: "apps", initialSettings: settings });
      const { parent, setup } = await openMcpSetup();
      fireEvent.change(within(setup).getByRole("textbox", { name: "Shared proxy" }), { target: { value: "socks5://proxy:1080" } });
      fireEvent.click(within(setup).getByRole("button", { name: "Authentication (optional)" }));
      fireEvent.change(within(setup).getByLabelText("Username"), { target: { value: "user@org" } });
      fireEvent.change(within(setup).getByLabelText("Password"), { target: { value: "p:a@ss" } });
      expect(within(setup).getByLabelText("Password")).toHaveAttribute("type", "password");
      const encoded = "socks5://user%40org:p%3Aa%40ss@proxy:1080";
      requestMutationMock.mockResolvedValueOnce({ ...saved, runtime_config: { "network.proxy": encoded } });
      fireEvent.click(within(setup).getByRole("button", { name: "Save" }));
      await waitFor(() => expect(screen.queryByRole("dialog", { name: "Shared proxy" })).not.toBeInTheDocument());
      expect(requestMutationMock).toHaveBeenCalledWith("settings.runtime_config.update", { values: { "network.proxy": encoded } }, 20_000);
      expect(within(parent).getByRole("switch", { name: "Use proxy" })).not.toBeChecked();
    });

    it("retains MCP tool selections when setup is cancelled", async () => {
      const { settings } = installProxySettings();
      renderSettingsView({ initialSection: "apps", initialSettings: settings });
      await selectToolType("MCP");
      fireEvent.click(await screen.findByRole("button", { name: "Manage Docs MCP" }));
      const parent = await screen.findByRole("dialog", { name: "Docs MCP" });
      fireEvent.click(within(parent).getByRole("tab", { name: "Tools" }));
      fireEvent.click(within(parent).getByRole("checkbox", { name: "write_note" }));
      expect(within(parent).getByRole("checkbox", { name: "write_note" })).not.toBeChecked();
      fireEvent.click(within(parent).getByRole("tab", { name: "Connection" }));
      fireEvent.click(within(parent).getByRole("button", { name: "Configure proxy" }));
      const setup = await screen.findByRole("dialog", { name: "Shared proxy" });
      fireEvent.click(within(setup).getByRole("button", { name: "Cancel" }));
      fireEvent.click(within(parent).getByRole("tab", { name: "Tools" }));
      expect(within(parent).getByRole("checkbox", { name: "write_note" })).not.toBeChecked();
      expect(within(parent).getByRole("button", { name: "Save changes" })).toBeEnabled();
      expect(requestMutationMock).not.toHaveBeenCalled();
    });

    it("keeps failed input and inline errors, blocks dismissal while saving and retries", async () => {
      const { settings, saved } = installProxySettings();
      renderSettingsView({ initialSection: "apps", initialSettings: settings });
      const { parent, setup } = await openMcpSetup();
      const input = within(setup).getByRole("textbox");
      const save = within(setup).getByRole("button", { name: "Save" });
      fireEvent.click(save);
      expect(input).toHaveAccessibleDescription("Enter a proxy address.");
      expect(requestMutationMock).not.toHaveBeenCalled();
      fireEvent.change(input, { target: { value: "bad-address" } });
      requestMutationMock.mockRejectedValueOnce(new Error("Unsupported proxy scheme"));
      fireEvent.click(save);
      expect(await within(setup).findByRole("alert")).toHaveTextContent("Unsupported proxy scheme");
      expect(input).toHaveValue("bad-address");
      await waitFor(() => expect(input).toHaveFocus());
      fireEvent.change(input, { target: { value: "http://127.0.0.1:7890" } });
      let resolveSave!: (value: typeof saved) => void;
      requestMutationMock.mockImplementationOnce(() => new Promise((resolve) => { resolveSave = resolve; }));
      fireEvent.click(save);
      expect(within(setup).getByRole("button", { name: "Cancel" })).toBeDisabled();
      expect(input).toBeDisabled();
      fireEvent.keyDown(setup, { key: "Escape" });
      expect(setup).toBeInTheDocument();
      await waitFor(() => expect(requestMutationMock).toHaveBeenCalledTimes(2));
      await act(async () => { resolveSave(saved); });
      await waitFor(() => expect(screen.queryByRole("dialog", { name: "Shared proxy" })).not.toBeInTheDocument());
      expect(screen.getByRole("dialog", { name: "Docs MCP" })).toBe(parent);
      expect(within(parent).getByRole("switch", { name: "Use proxy" })).not.toBeChecked();
      expect(requestMutationMock).toHaveBeenLastCalledWith("settings.runtime_config.update", { values: { "network.proxy": "http://127.0.0.1:7890" } }, 20_000);
    });
  });
});
