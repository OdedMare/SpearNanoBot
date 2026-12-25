import { useCallback, useEffect, useId, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { IconSearchField, useSettledSearch } from "@/components/ui/search";
import { configureSkillHub, fetchSkillHub, installHubSkill } from "@/lib/api";
import { notifySkillsChanged } from "@/lib/skill-events";
import type { SkillHubPayload } from "@/lib/types";
import { useClient } from "@/providers/ClientProvider";

const message = (cause: unknown) => (cause instanceof Error ? cause.message : String(cause));

/** Connects to the organization's own SkillHub server and installs skills from it. */
export function SkillHubPanel() {
  const { client, getToken } = useClient();
  const { t } = useTranslation();
  const fieldId = useId();
  const [hub, setHub] = useState<SkillHubPayload | null>(null);
  const [loadError, setLoadError] = useState("");
  const [query, setQuery] = useState("");
  const search = useSettledSearch(query);
  const [refresh, setRefresh] = useState(0);
  const [editing, setEditing] = useState(false);
  const [url, setUrl] = useState("");
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState("");
  const [actionError, setActionError] = useState("");

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const next = await fetchSkillHub(await getToken(), search.query);
        if (cancelled) return;
        setHub(next);
        setLoadError(next.error ?? "");
      } catch (cause) {
        if (!cancelled) setLoadError(message(cause));
      }
    })();
    return () => { cancelled = true; };
  }, [getToken, search.query, refresh]);

  const edit = useCallback(() => {
    setUrl(hub?.url ?? "");
    setToken("");
    setActionError("");
    setEditing(true);
  }, [hub?.url]);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setBusy("save");
    setActionError("");
    try {
      await configureSkillHub(client, url, token.trim() || undefined);
      setEditing(false);
      setHub(null);
      setQuery("");
      setRefresh((value) => value + 1);
    } catch (cause) {
      setActionError(message(cause));
    } finally {
      setBusy("");
    }
  };

  const install = async (slug: string) => {
    setBusy(slug);
    setActionError("");
    try {
      notifySkillsChanged(await installHubSkill(client, slug));
      setRefresh((value) => value + 1);
    } catch (cause) {
      setActionError(message(cause));
    } finally {
      setBusy("");
    }
  };

  const error = actionError || (editing ? "" : loadError);
  const skills = hub?.skills ?? [];
  return (
    <section aria-label="SkillHub" className="mb-4 space-y-3 rounded-panel bg-settings-surface p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-[14px] font-semibold leading-5">SkillHub</h2>
          <p className="truncate text-[12px] leading-5 text-muted-foreground">
            {hub?.url ? <bdi dir="ltr">{hub.url}</bdi> : t("settings.skillhub.description")}
          </p>
        </div>
        {!editing && (hub || loadError) ? (
          <Button type="button" variant="outline" size="sm" className="shrink-0" onClick={edit}>
            {t(hub?.url ? "settings.skillhub.edit" : "settings.skillhub.connect")}
          </Button>
        ) : null}
      </div>
      {error ? <p role="alert" className="text-[13px] text-destructive">{error}</p> : null}
      {editing ? (
        <form onSubmit={(event) => void save(event)} className="space-y-3">
          <div className="space-y-1">
            <label htmlFor={`${fieldId}-url`} className="text-[12px] font-medium">{t("settings.skillhub.url")}</label>
            <Input id={`${fieldId}-url`} dir="ltr" value={url} autoFocus spellCheck={false}
              placeholder="https://skillhub.company.local" onChange={(event) => setUrl(event.target.value)} />
          </div>
          <div className="space-y-1">
            <label htmlFor={`${fieldId}-token`} className="text-[12px] font-medium">{t("settings.skillhub.token")}</label>
            <Input id={`${fieldId}-token`} dir="ltr" type="password" autoComplete="off" value={token}
              placeholder={hub?.token_set ? "••••••••" : ""}
              onChange={(event) => setToken(event.target.value)} />
            <p className="text-[12px] text-muted-foreground">{t("settings.skillhub.tokenHelp")}</p>
          </div>
          <div className="flex gap-2">
            <Button type="submit" size="sm" disabled={busy === "save"}>{t("settings.skillhub.save")}</Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => { setEditing(false); setActionError(""); }}>
              {t("common.cancel")}
            </Button>
          </div>
        </form>
      ) : hub?.url ? (
        <>
          <IconSearchField {...search.inputProps} value={query} placeholder={t("settings.skills.marketplaceSearchPlaceholder")}
            aria-label={t("settings.skills.marketplaceSearchPlaceholder")}
            onChange={(event) => setQuery(event.target.value)} onClear={() => setQuery("")} />
          {skills.length ? (
            <ul className="max-h-96 space-y-1 overflow-y-auto">
              {skills.map((skill) => (
                <li key={skill.slug} className="flex items-center gap-3 rounded-control px-2 py-2">
                  <div className="min-w-0 flex-1">
                    <h3 className="truncate text-[13px] font-semibold leading-5">
                      {skill.name}{" "}
                      {skill.version ? <bdi className="text-[11px] font-normal text-muted-foreground">{skill.version}</bdi> : null}
                    </h3>
                    <p className="line-clamp-1 text-[12px] leading-5 text-muted-foreground" title={skill.summary}>{skill.summary}</p>
                  </div>
                  {skill.status === "available" ? (
                    <Button type="button" size="sm" variant="outline" disabled={busy !== ""}
                      aria-label={`${t("settings.skills.marketplaceInstall")}: ${skill.name}`}
                      onClick={() => void install(skill.slug)}>
                      {t(busy === skill.slug ? "settings.skills.marketplaceInstalling" : "settings.skills.marketplaceInstall")}
                    </Button>
                  ) : (
                    <span className="shrink-0 text-[12px] text-muted-foreground">
                      {t(skill.status === "installed" ? "settings.skills.marketplaceInstalled" : "settings.skills.marketplaceNameConflict")}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          ) : !loadError && !search.pending ? (
            <p className="py-4 text-center text-[13px] text-muted-foreground">
              {hub.query ? t("settings.skills.marketplaceEmpty", { query: hub.query }) : t("settings.skillhub.empty")}
            </p>
          ) : null}
        </>
      ) : null}
    </section>
  );
}
