import { useState } from "react";
import { LoadingRing } from "@/components/ui/loading-ring";
import { RotateCcw } from "@/icons";
import { useTranslation } from "react-i18next";

import type { AgentSettingsDraft } from "@/components/settings/models/ModelsSettings";
import {
  ReadOnlyRow,
  SettingsGroup,
  SettingsRow,
  SettingsSectionTitle,
} from "@/components/settings/shared/SettingsControls";
import { Button } from "@/components/ui/button";
import { LocalToastViewport, ToastProvider, useToast } from "@/components/ui/toast";
import { useToastAttempt } from "@/hooks/useToastAttempt";
import { copyTextToClipboard } from "@/lib/clipboard";
import { getRuntimeHost, isNativeRuntime } from "@/lib/runtime";
import type { SettingsPayload } from "@/lib/types";

type RuntimeSettingsProps = {
  form: AgentSettingsDraft;
  settings: SettingsPayload;
  onRestart?: () => void;
  isRestarting?: boolean;
  requiresRestartPending: boolean;
};

export function RuntimeSettings(props: RuntimeSettingsProps) {
  const outerToast = useToast();
  if (outerToast) {
    return <RuntimeSettingsInner {...props} />;
  }
  return (
    <ToastProvider scopeKey="runtime">
      <LocalToastViewport surface="catalog" />
      <RuntimeSettingsInner {...props} />
    </ToastProvider>
  );
}

function RuntimeSettingsInner({
  form,
  settings,
  onRestart,
  isRestarting,
  requiresRestartPending,
}: RuntimeSettingsProps) {
  const { t } = useTranslation();
  const showToast = useToast();
  const tx = (key: string, fallback: string) => t(key, { defaultValue: fallback });
  const runtimeSurface = settings.surface ?? settings.runtime_surface;
  const beginHostAction = useToastAttempt(`${runtimeSurface}:${settings.runtime_capabilities?.can_open_logs}:${settings.runtime_capabilities?.can_export_diagnostics}`);
  const runtimeHost = getRuntimeHost(runtimeSurface, settings.runtime_capabilities);
  const openLogs = runtimeHost.openLogs;
  const exportDiagnostics = runtimeHost.exportDiagnostics;
  const isNativeHost = isNativeRuntime(runtimeSurface);
  const restartActionLabel = isNativeHost
    ? tx("app.system.restartEngine", "Restart engine")
    : t("app.system.restart");
  const restartingActionLabel = isNativeHost
    ? tx("app.system.restartingEngine", "Restarting engine...")
    : t("app.system.restarting");
  const [hostActionBusy, setHostActionBusy] =
    useState<"logs" | "diagnostics" | null>(null);

  const engineState = isRestarting
    ? tx("settings.values.restartingEngine", "Restarting")
    : settings.apply_state?.status === "pending"
      ? tx("settings.values.pending", "Pending")
      : tx("settings.values.ready", "Ready");
  const copyExportedPath = (exportedPath: string) => {
    void copyTextToClipboard(exportedPath).then((copied) => {
      if (!showToast) return;
      if (copied) {
        showToast({
          tone: "success",
          message: tx("fileActions.copied", "Copied"),
          dedupeKey: "settings:runtime:diagnostics:copy",
        });
      } else {
        showToast({
          tone: "error",
          message: tx("fileActions.failed", "Could not copy. Please try again."),
          dedupeKey: "settings:runtime:diagnostics:copy",
          action: {
            label: t("common.retry"),
            run: () => copyExportedPath(exportedPath),
          },
        });
      }
    });
  };
  const runHostAction = async (
    target: "logs" | "diagnostics",
    action: (() => Promise<string | void>) | undefined,
    buildSuccessNotice: (result: string | void) => {
      message: string;
      action?: { label: string; run: () => void };
    },
    failureMessage: string,
  ) => {
    const attempt = beginHostAction();
    if (!action) {
      attempt.show?.({
        tone: "error",
        message: tx(
          "settings.status.hostApiUnavailable",
          "These actions are only available in the desktop app.",
        ),
        dedupeKey: `settings:runtime:${target}`,
      });
      return;
    }
    setHostActionBusy(target);
    try {
      const result = await action();
      if (!attempt.current()) return;
      const notice = buildSuccessNotice(result);
      attempt.show?.({
        tone: "success",
        message: notice.message,
        action: notice.action,
        dedupeKey: `settings:runtime:${target}`,
      });
    } catch {
      if (!attempt.current()) return;
      attempt.show?.({
        tone: "error",
        message: failureMessage,
        dedupeKey: `settings:runtime:${target}`,
        action: {
          label: t("common.retry"),
          run: () => void runHostAction(target, action, buildSuccessNotice, failureMessage),
        },
      });
    } finally {
      setHostActionBusy(null);
    }
  };
  return (
    <div className="settings-stack">
      {isNativeHost ? (
        <section>
          <SettingsSectionTitle>{tx("settings.sections.nativeHost", "Native host")}</SettingsSectionTitle>
          <SettingsGroup>
            <ReadOnlyRow title={tx("settings.rows.engine", "Engine")} value={engineState} />
            {settings.runtime_capabilities?.can_open_logs ? (
              <SettingsRow title={tx("settings.rows.logs", "Logs")}>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    void runHostAction(
                      "logs",
                      openLogs,
                      () => ({ message: tx("settings.status.logsOpened", "Opened logs folder.") }),
                      tx("settings.status.logsOpenFailed", "Could not open logs folder."),
                    )
                  }
                  disabled={hostActionBusy !== null}
                  className="rounded-full"
                >
                  {hostActionBusy === "logs"
                    ? tx("settings.actions.opening", "Opening...")
                    : tx("settings.actions.open", "Open")}
                </Button>
              </SettingsRow>
            ) : null}
            {settings.runtime_capabilities?.can_export_diagnostics ? (
              <SettingsRow title={tx("settings.rows.diagnostics", "Diagnostics")}>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    void runHostAction(
                      "diagnostics",
                      exportDiagnostics,
                      (path) => {
                        const exportedPath = String(path ?? "").trim();
                        return {
                          message: t("settings.status.diagnosticsExported", {
                            path: exportedPath,
                            defaultValue: "Diagnostics exported to {{path}}.",
                          }),
                          action: exportedPath
                            ? {
                                label: tx("settings.actions.copyPath", "Copy path"),
                                run: () => copyExportedPath(exportedPath),
                              }
                            : undefined,
                        };
                      },
                      tx("settings.status.diagnosticsExportFailed", "Could not export diagnostics."),
                    )
                  }
                  disabled={hostActionBusy !== null}
                  className="rounded-full"
                >
                  {hostActionBusy === "diagnostics"
                    ? tx("settings.actions.exporting", "Exporting...")
                    : tx("settings.actions.export", "Export")}
                </Button>
              </SettingsRow>
            ) : null}
          </SettingsGroup>
        </section>
      ) : null}

      <section>
        <SettingsSectionTitle>{t("settings.sections.system")}</SettingsSectionTitle>
        <SettingsGroup>
          {!isNativeHost ? (
            <ReadOnlyRow
              targetId="runtime:gateway"
              title={tx("settings.rows.gateway", "Gateway")}
              value={`${settings.runtime.gateway_host}:${settings.runtime.gateway_port}`}
            />
          ) : null}
          <ReadOnlyRow targetId="runtime:config-path" title={t("settings.rows.configPath")} value={settings.runtime.config_path} />
          {!settings.runtime_config ? (
            <ReadOnlyRow title={tx("settings.rows.workspacePath", "Default workspace")} value={settings.runtime.workspace_path} />
          ) : null}
          {!settings.runtime_config ? (
            <ReadOnlyRow title={tx("settings.rows.timezone", "Timezone")} value={form.timezone} />
          ) : null}
          {onRestart ? (
            <SettingsRow
              title={t("settings.rows.restart")}
              description={
                requiresRestartPending
                  ? tx("settings.status.savedRestartApply", "Changes take effect after restart")
                  : undefined
              }
            >
              <Button
                size="sm"
                variant="outline"
                onClick={onRestart}
                disabled={isRestarting}
                className="rounded-full"
              >
                {isRestarting ? (
                  <LoadingRing className="mr-1.5 h-3.5 w-3.5" />
                ) : (
                  <RotateCcw className="mr-1.5 h-3.5 w-3.5" aria-hidden />
                )}
                {isRestarting ? restartingActionLabel : restartActionLabel}
              </Button>
            </SettingsRow>
          ) : null}
        </SettingsGroup>
      </section>
    </div>
  );
}
