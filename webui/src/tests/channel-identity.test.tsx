import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { CHANNEL_METADATA } from "@/channel-plugins/metadata";
import { channelUiContribution, registeredChannelUiContributions } from "@/channel-plugins/registry";
import { ChannelLogo } from "@/components/settings/channels/ChannelIdentity";
import { __clearLogoFallbackCacheForTests } from "@/hooks/useLogoFallback";
import type { NanobotFeatureInfo } from "@/lib/types";

function feature(name: string): NanobotFeatureInfo {
  return {
    name, display_name: name, type: "channel", enabled: false, installed: true, ready: true,
    status: "not_enabled", install_supported: false, requires_restart: false,
  };
}

describe("channel identity", () => {
  beforeEach(__clearLogoFallbackCacheForTests);
  afterEach(cleanup);

  it("bundles only the web channel", () => {
    expect(registeredChannelUiContributions().map(({ channel }) => channel)).toEqual(["websocket"]);
    expect(Object.keys(CHANNEL_METADATA)).toEqual(["websocket"]);
    expect(channelUiContribution("telegram", "webui/index.ts")).toBeUndefined();
  });

  it("renders the local mark and initials for unknown channels", () => {
    const { container, rerender } = render(<ChannelLogo feature={feature("websocket")} showBrandLogos />);
    expect(container.querySelector("img")).toHaveAttribute("src", "/brand/nanobot_mark.svg");
    rerender(<ChannelLogo feature={feature("custom-channel")} showBrandLogos />);
    expect(container.firstElementChild).toHaveTextContent("CU");
    expect(container.querySelector("img")).toBeNull();
  });
});
