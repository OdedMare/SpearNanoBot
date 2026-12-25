import {
  ChevronRight,
  ModelsIcon,
  type IconComponent,
} from "@/icons";
import { type Dispatch, type ReactNode, type SetStateAction } from "react";
import { useTranslation } from "react-i18next";

import { AboutSettingsView } from "./AboutSettingsView";
import { AppearanceSettingsView } from "./AppearanceSettingsView";
import type { SettingsSectionKey } from "@/components/settings/contracts";
import { settingsProviderConfigured } from "@/components/settings/shared/ModelControls";
import {
  SettingsGroup,
  SettingsSectionTitle,
} from "@/components/settings/shared/SettingsControls";
import { TokenUsageCard } from "@/components/settings/TokenUsageCard";
import { ProviderValueLogo } from "@/components/settings/shared/ProviderIcon";
import type { ThemePreference } from "@/hooks/useTheme";
import type {
  LocalPreferences,
} from "@/lib/local-preferences";
import { providerDisplayLabel } from "@/lib/provider-brand";
import type { SettingsPayload } from "@/lib/types";

export function OverviewSettings({
  settings,
  onSelectSection,
  showBrandLogos,
  usageCard,
}: {
  settings: SettingsPayload;
  onSelectSection: (section: SettingsSectionKey) => void;
  showBrandLogos: boolean;
  usageCard?: ReactNode;
}) {
  const { t } = useTranslation();
  const tx = (key: string, fallback: string) => t(key, { defaultValue: fallback });
  const activePresetName = settings.agent.model_preset;
  const activePreset =
    activePresetName && activePresetName !== "default"
      ? settings.model_presets.find((preset) => preset.name === activePresetName)?.name ??
        activePresetName
      : null;
  const activeProvider = settings.agent.resolved_provider ?? settings.agent.provider;
  const activeProviderConfigured = settingsProviderConfigured(settings, activeProvider);
  const activeProviderLabel = providerDisplayLabel(settings.providers, activeProvider);
  const activeModelValue = activeProviderConfigured
    ? settings.agent.model
    : tx("settings.values.notConfigured", "Not configured");
  const activeModelCaption = activeProviderConfigured
    ? [activeProvider, activePreset].filter(Boolean).join(" ")
    : activeProviderLabel || settings.agent.model
      ? [activeProviderLabel, settings.agent.model].filter(Boolean).join(" ")
      : tx("settings.byok.noConfiguredProviders", "No configured providers");
  return (
    <div className="settings-stack select-none">
      <section className="rounded-panel">
        {usageCard ?? (
          <TokenUsageCard
            usage={settings.usage}
            timeZone={settings.agent.timezone}
            onOpenUsagePage={() => onSelectSection("usage")}
          />
        )}
      </section>

      <section>
        <SettingsSectionTitle>{tx("settings.sections.ai", "AI")}</SettingsSectionTitle>
        <SettingsGroup>
          <OverviewListRow
            icon={ModelsIcon}
            valueLogoProvider={activeProvider}
            title={tx("settings.overview.model", "Current model")}
            value={activeModelValue}
            caption={activeModelCaption}
            showBrandLogos={showBrandLogos}
            onClick={() => onSelectSection("models")}
          />
        </SettingsGroup>
      </section>


    </div>
  );
}

export function AboutSettings({ settings }: { settings: SettingsPayload }) {
  return <AboutSettingsView version={settings.version?.current} commit={settings.version?.commit} />;
}

export function AppearanceSettings({ themePreference, onChangeTheme, localPrefs, onChangeLocalPrefs }: {
  themePreference: ThemePreference;
  onChangeTheme: (value: ThemePreference) => void;
  localPrefs: LocalPreferences;
  onChangeLocalPrefs: Dispatch<SetStateAction<LocalPreferences>>;
}) {
  return <AppearanceSettingsView themePreference={themePreference} onChangeTheme={onChangeTheme}
    localPrefs={localPrefs} onChangeLocalPrefs={onChangeLocalPrefs} />;
}

function OverviewRowIcon({
  icon: Icon,
}: {
  icon: IconComponent;
}) {
  return (
    <span className="grid h-9 w-9 shrink-0 place-items-center rounded-control bg-muted text-foreground/82 transition-colors dark:bg-muted/70">
      <Icon className="h-4 w-4" aria-hidden />
    </span>
  );
}

function OverviewListRow({
  icon: Icon,
  valueLogoProvider,
  title,
  value,
  caption,
  showBrandLogos = false,
  onClick,
}: {
  icon: IconComponent;
  valueLogoProvider?: string | null;
  title: string;
  value: string;
  caption?: string;
  showBrandLogos?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="group flex min-h-[68px] w-full select-none items-center gap-3 px-4 py-3.5 text-left transition-[background-color,transform] duration-150 settings-hover first:rounded-t-panel last:rounded-b-panel focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring motion-safe:active:scale-[0.995] sm:px-5"
    >
      <OverviewRowIcon icon={Icon} />
      <span className="min-w-0 flex-1">
        <span className="block text-[14px] font-medium leading-5 text-foreground">{title}</span>
        {caption ? <span className="sr-only">{caption}</span> : null}
      </span>
      <span className="ml-auto flex min-w-0 max-w-[48%] items-center gap-2">
        {showBrandLogos && <ProviderValueLogo provider={valueLogoProvider} surface="overview" />}
        <span className="truncate text-right text-[13px] leading-5 text-muted-foreground">
          {value}
        </span>
        <ChevronRight
          className="h-4 w-4 shrink-0 text-muted-foreground/60 transition-transform duration-150 group-hover:translate-x-0.5 motion-reduce:transition-none"
          aria-hidden
        />
      </span>
    </button>
  );
}
