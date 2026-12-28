import { colors } from "@/src/theme/tokens";

/** Green only for what is really running; archived and unknown states are grey. */
export function stateTone(state?: string): { fg: string; bg: string } {
  const value = (state || "active").toLowerCase();
  if (value === "active") return { fg: colors.success, bg: "rgba(30,122,70,0.14)" };
  if (value.includes("complete")) return { fg: colors.info, bg: "rgba(45,108,181,0.14)" };
  if (value === "invited") return { fg: colors.warning, bg: "rgba(178,106,0,0.16)" };
  if (value.includes("terminat") || value === "suspended") return { fg: colors.destructive, bg: "rgba(194,48,48,0.12)" };
  return { fg: colors.mutedFg, bg: colors.surface };
}
