import anthropicLogo from "@/assets/providers/anthropic.svg";

type ProviderLogoLayout = "tile" | "monochrome" | "mark";
type ProviderLogoSurface = ProviderLogoLayout | "plate";

interface ProviderBrand {
  logoUrl?: string;
  logoUrls: string[];
  color: string;
  initials: string;
  logoLayout?: ProviderLogoLayout;
}

// The air-gapped build never looks logos up on the internet: only images served by
// this app are used, and everything else falls back to initials or an icon.
export function logoFallbackUrls(logoUrl: string | null | undefined): string[] {
  const value = logoUrl?.trim();
  return value && /^(\/(?!\/)|data:image\/)/i.test(value) ? [value] : [];
}

const PROVIDER_BRANDS: Record<string, ProviderBrand> = {
  anthropic: { logoUrl: anthropicLogo, logoUrls: [anthropicLogo], color: "#D97757", initials: "A", logoLayout: "monochrome" },
  lm_studio: { logoUrls: [], color: "#111827", initials: "LM" },
  ollama: { logoUrls: [], color: "#111827", initials: "O" },
  ovms: { logoUrls: [], color: "#0071C5", initials: "OV" },
  vllm: { logoUrls: [], color: "#2563EB", initials: "VL" },
};

export function providerBrand(provider: string | null | undefined): ProviderBrand | null {
  if (!provider) return null;
  return PROVIDER_BRANDS[provider] ?? null;
}

export function providerLogoSurface(
  brandInfo: ProviderBrand | null | undefined,
  logoUrl: string | null | undefined,
): ProviderLogoSurface {
  if (brandInfo?.logoLayout && logoUrl === brandInfo.logoUrl) {
    return brandInfo.logoLayout;
  }
  return "plate";
}

export function providerDisplayLabel(
  providers: Array<{ name: string; label: string }>,
  value: string | null | undefined,
): string {
  if (!value) return "";
  return providers.find((provider) => provider.name === value)?.label
    ?? value;
}

export function inferProviderFromModelName(modelName: string | null | undefined): string | null {
  const normalized = (modelName ?? "").trim().toLowerCase();
  if (!normalized) return null;
  const prefix = normalized.split(/[/:]/)[0];
  if (providerBrand(prefix)) return prefix;
  if (/claude|anthropic/.test(normalized)) return "anthropic";
  return null;
}
