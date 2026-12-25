import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ConnectionBadge } from "@/components/ConnectionBadge";
import { LanguageSwitcher } from "@/components/LanguageSwitcher";
import { HostSwitcherSheetView, HostSwitcherView } from "@/components/remote/HostSwitcherView";
import type { HostPicker } from "@/components/remote/host-navigation";
import { Button } from "@/components/ui/button";
import { WebSocketIcon } from "../../../../nanobot/channels/websocket/webui/WebSocketIcon";
import type { ConnectionStatus } from "@/lib/types";
import { StatePicker, type ComponentExample } from "./example";
import { useGalleryTranslation } from "./i18n";

function ConnectionPreview() {
  const { t } = useGalleryTranslation();
  const [status, setStatus] = useState<ConnectionStatus>("open");
  return <><StatePicker label={t("previews.connectionBadge.state")} value={status} options={["idle", "connecting", "open", "reconnecting", "closed", "error"]} onChange={setStatus} />
    <div className="flex items-center gap-3"><ConnectionBadge status={status} /><span className="text-sm">{t(`previews.connectionBadge.${status}`)}</span></div></>;
}

function HostPickerPreview() {
  const { t } = useTranslation();
  const { t: g } = useGalleryTranslation();
  const [mode, setMode] = useState<"ready" | "pending" | "reconnecting" | "offline" | "searchable" | "collapsed">("ready");
  const [currentId, setCurrentId] = useState<string | null>(null);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [action, setAction] = useState("");
  const baseProfiles: HostPicker["profiles"] = [
    { id: "gallery-development", name: "开发主机", host: "developer@dev.example", state: "open" },
    { id: "gallery-build", name: "构建主机", host: "builder@build.example", state: "closed" },
  ];
  const profiles: HostPicker["profiles"] = mode === "searchable" ? [
    ...baseProfiles,
    { id: "gallery-staging", name: "预发布主机", host: "deploy@staging.example", state: "open" },
    { id: "gallery-gpu", name: "推理节点", host: "ml@gpu.example", state: "connecting" },
    { id: "gallery-sandbox", name: "沙盒节点", host: "runner@sandbox.example", state: "open" },
    { id: "gallery-archive", name: "归档主机", host: "ops@archive.example", state: "error" },
  ] : baseProfiles;
  const selected = profiles.find((profile) => profile.id === currentId);
  const picker: HostPicker = {
    kind: "shell", name: selected?.name ?? t("remote.local"), hostname: selected?.host ?? "gallery", localName: "gallery",
    currentId, profiles, recentIds: ["gallery-development"], pending: mode === "pending" ? { id: profiles[0].id, name: profiles[0].name } : null,
    error: mode === "offline" ? g("previews.hostPicker.offline") : "", offline: mode === "offline",
    select: (id) => { setCurrentId(id); if (mode === "pending" || mode === "offline") setMode("ready"); }, manage: () => setAction("previews.hostPicker.manage"),
    cancel: () => { setMode("ready"); setAction("previews.hostPicker.cancelled"); }, clearError: () => setMode("ready"), restoreFocus: () => {},
  };
  return <>
    <StatePicker label={g("previews.hostPicker.state")} value={mode} options={["ready", "pending", "reconnecting", "offline", "searchable", "collapsed"]} onChange={setMode} />
    <div className="flex flex-wrap items-center gap-3">
      <div className="max-w-sm rounded-panel bg-sidebar p-4">
        <HostSwitcherView key={mode === "searchable" ? "searchable" : "standard"} picker={picker} status={mode === "reconnecting" ? "reconnecting" : "open"} collapsed={mode === "collapsed"} />
      </div>
      <Button variant="outline" size="sm" onClick={() => setSheetOpen(true)}>{t("remote.switchHost")}</Button>
    </div>
    <HostSwitcherSheetView picker={picker} open={sheetOpen} onOpenChange={setSheetOpen} />
    <p role="status" className="mt-4 text-sm text-muted-foreground">{action ? g(action) : g("previews.hostPicker.selected", { name: picker.name })}</p>
  </>;
}

const components = "webui/src/components/";
export const standaloneExamples: ComponentExample[] = [
  { title: "previews.connectionBadge.title", files: [`${components}ConnectionBadge.tsx`], Preview: ConnectionPreview,
    description: "previews.connectionBadge.description", options: "previews.connectionBadge.options",
    code: '<ConnectionBadge status={status} />' },
  { title: "previews.hostPicker.title", files: [`${components}remote/HostSwitcherView.tsx`], Preview: HostPickerPreview,
    description: "previews.hostPicker.description", options: "previews.hostPicker.options",
    code: '<HostSwitcherView picker={picker} status="open" collapsed={false} />' },
  { title: "previews.language.title", files: [`${components}LanguageSwitcher.tsx`], Preview: LanguageSwitcher,
    description: "previews.language.description", options: "previews.language.options",
    code: '<LanguageSwitcher />' },
  { title: "previews.channelMarks.title", files: ["nanobot/channels/websocket/webui/WebSocketIcon.tsx", "nanobot/channels/websocket/webui/index.ts"], Preview: WebSocketIcon,
    description: "previews.channelMarks.description", options: "previews.channelMarks.description",
    code: '<WebSocketIcon />' },
];
