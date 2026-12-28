/** A refused field comes back as a list; it becomes words, or nothing so that the screen's own words are used. */
export function plainDetail(data: any): void {
  if (!data || !Array.isArray(data.detail)) return;
  data.errors = data.detail;
  data.detail = data.detail.some((item: any) => item?.loc?.includes?.("email")) ? "Enter a valid email address." : "";
}

/** What the server said, in words that can be shown. A refused field comes back as a list, which React cannot show. */
export function errorText(error: any, fallback: string): string {
  const detail = error?.response?.data?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail) && detail.some((item) => item?.loc?.includes?.("email"))) return "Enter a valid email address.";
  if (!error?.response && (error?.isAxiosError || error?.request)) return "MyTrialBoard cannot be reached. Check your internet and try again.";
  return fallback;
}
