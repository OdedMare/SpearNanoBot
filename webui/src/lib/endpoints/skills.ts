import type { SkillDetail, SkillActionPayload, SkillHubPayload, SkillsPayload } from "../types";
import { readEndpoint, request, type WebUIMutationTransport, mutation, PACKAGE_MUTATION_TIMEOUT_MS } from "./transport";

export const fetchSkills = /*#__PURE__*/ readEndpoint<SkillsPayload>("/api/webui/skills");

export async function fetchSkillDetail(
  token: string,
  name: string,
  base: string = "",
): Promise<SkillDetail> {
  return request(`${base}/api/webui/skills/${encodeURIComponent(name)}`, token);
}

export async function updateSkillEnabled(
  transport: WebUIMutationTransport,
  name: string,
  enabled: boolean,
): Promise<SkillActionPayload> {
  return mutation<SkillActionPayload>(transport, "skill.update", { name, enabled });
}

export async function deleteSkill(
  transport: WebUIMutationTransport,
  name: string,
): Promise<SkillActionPayload> {
  return mutation<SkillActionPayload>(transport, "skill.delete", { name });
}

export async function fetchSkillHub(token: string, query = "", base = ""): Promise<SkillHubPayload> {
  return request(`${base}/api/webui/skillhub?${new URLSearchParams({ q: query })}`, token, undefined, 45_000);
}

export async function configureSkillHub(
  transport: WebUIMutationTransport,
  url: string,
  hubToken?: string,
): Promise<SkillHubPayload> {
  return mutation(transport, "skillhub.configure", { url, ...(hubToken === undefined ? {} : { token: hubToken }) });
}

export async function installHubSkill(transport: WebUIMutationTransport, skill: string): Promise<SkillsPayload> {
  return mutation(transport, "skillhub.install", { skill }, PACKAGE_MUTATION_TIMEOUT_MS);
}
