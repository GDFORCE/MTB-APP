/** What the server said, in words that can be shown. A refused field comes back as a list, which React cannot show. */
export function errorText(error: any, fallback: string): string {
  const detail = error?.response?.data?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail) && detail.some((item) => item?.loc?.includes?.("email"))) return "Enter a valid email address.";
  return fallback;
}
