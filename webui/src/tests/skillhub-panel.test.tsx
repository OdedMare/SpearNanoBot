import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SkillHubPanel } from "@/components/settings/SkillHubPanel";
import { ClientProvider } from "@/providers/ClientProvider";
import type { NanobotClient } from "@/lib/nanobot-client";
import { SKILLS_CHANGED_EVENT } from "@/lib/skill-events";

afterEach(() => vi.unstubAllGlobals());

function setup(responses: unknown[], mutate = vi.fn()) {
  const urls: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    urls.push(url);
    return { ok: true, status: 200, json: async () => responses.length > 1 ? responses.shift() : responses[0] };
  }));
  const client = { requestMutation: mutate } as unknown as NanobotClient;
  render(<ClientProvider client={client} token="tok"><SkillHubPanel /></ClientProvider>);
  return { urls, mutate };
}

const connected = (skills: unknown[], extra = {}) => ({
  url: "https://hub.company.local", token_set: true, query: "", skills, ...extra,
});
const skill = (slug: string, status = "available") => ({ slug, name: slug, summary: `about ${slug}`, version: "1.0.0", status });

describe("SkillHubPanel", () => {
  it("connects to a server and then lists its skills", async () => {
    const user = userEvent.setup();
    const { mutate } = setup([{ url: "", token_set: false }, connected([skill("release-notes")])]);
    await user.click(await screen.findByRole("button", { name: "Connect" }));
    await user.type(screen.getByLabelText("Server address"), "https://hub.company.local");
    await user.type(screen.getByLabelText("Access token (optional)"), "sk_1");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(mutate).toHaveBeenCalledWith("skillhub.configure", { url: "https://hub.company.local", token: "sk_1" }, expect.anything());
    expect(await screen.findByText("release-notes")).toBeVisible();
  });

  it("keeps the saved token unless a new one is typed", async () => {
    const user = userEvent.setup();
    const { mutate } = setup([connected([])]);
    await user.click(await screen.findByRole("button", { name: "Connection settings" }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(mutate).toHaveBeenCalledWith("skillhub.configure", { url: "https://hub.company.local" }, expect.anything());
  });

  it("searches, installs, and announces the new skill list", async () => {
    const user = userEvent.setup();
    const changed = vi.fn();
    window.addEventListener(SKILLS_CHANGED_EVENT, changed);
    const { urls, mutate } = setup(
      [connected([skill("team--deploy"), skill("mine", "installed"), skill("pdf", "conflict")])],
      vi.fn().mockResolvedValue({ skills: [] }),
    );
    expect(await screen.findByText("Installed")).toBeVisible();
    expect(screen.getByText("Name already in use")).toBeVisible();
    await user.type(screen.getByPlaceholderText("Search skills"), "deploy");
    await waitFor(() => expect(urls.at(-1)).toContain("q=deploy"));
    await user.click(screen.getByRole("button", { name: "Install: team--deploy" }));
    expect(mutate).toHaveBeenCalledWith("skillhub.install", { skill: "team--deploy" }, expect.anything());
    await waitFor(() => expect(changed).toHaveBeenCalledOnce());
    window.removeEventListener(SKILLS_CHANGED_EVENT, changed);
  });

  it("shows why the server could not be read", async () => {
    setup([connected([], { error: "Could not reach SkillHub." })]);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach SkillHub.");
    expect(screen.getByRole("button", { name: "Connection settings" })).toBeVisible();
  });
});
