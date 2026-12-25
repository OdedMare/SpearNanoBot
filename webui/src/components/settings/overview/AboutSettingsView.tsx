import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { SettingsGroup, SettingsRow } from "@/components/settings/shared/SettingsControls";

export function AboutSettingsLayout({ version }: { version: ReactNode }) {
  return <div className="flex flex-col gap-5">
    <div className="flex flex-col items-center gap-2.5 pb-2 pt-2 text-center">
      <img src="/brand/nanobot_mark.svg" alt="" className="h-12 w-12 select-none" draggable={false} />
      <h1><img src="/brand/nanobot_wordmark.svg" alt="nanobot" width={800} height={164} className="h-auto w-32 select-none dark:brightness-150" draggable={false} /></h1>
    </div>
    {version}
  </div>;
}

export function AboutSettingsView({ version, commit }: { version?: string; commit?: string | null }) {
  const { t } = useTranslation();
  return <AboutSettingsLayout version={
    <SettingsGroup>
      <SettingsRow targetId="about:version" title={t("settings.about.version")}>
        <span className="break-all text-[13px] tabular-nums leading-5 text-muted-foreground" title={commit ?? undefined}>
          {version ? `v${version}` : "nanobot"}{commit ? ` (${commit.slice(0, 7)})` : ""}
        </span>
      </SettingsRow>
    </SettingsGroup>
  } />;
}
