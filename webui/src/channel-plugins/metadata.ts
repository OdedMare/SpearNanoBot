import type { TFunction } from "i18next";
import { channelTranslator } from "@/channel-plugins/i18n";

type ChannelMetadata = {
  owner: string;
  displayName: string;
};

export const CHANNEL_METADATA: Readonly<Record<string, ChannelMetadata>> = {
  websocket: { owner: "websocket", displayName: "nanobot WebUI" },
};

export function channelMetadataOwner(channel: string): string {
  return CHANNEL_METADATA[channel]?.owner ?? channel;
}

export function channelPlatformLabel(t: TFunction, platform: string): string {
  const entry = CHANNEL_METADATA[platform];
  const owner = entry?.owner ?? platform;
  const fallback = entry?.displayName ?? platform;
  const ownerDisplayName = CHANNEL_METADATA[owner]?.displayName;
  if (owner !== platform && fallback !== ownerDisplayName) return fallback;
  return channelTranslator(t, owner)("displayName", fallback);
}
