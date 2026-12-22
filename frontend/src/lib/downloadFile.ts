// Fetches a file from the server and opens the phone's share/save card (or the browser's download).
import { Platform } from "react-native";
import * as FileSystem from "expo-file-system/legacy";
import * as Sharing from "expo-sharing";
import { api } from "@/src/api/client";

const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
export function toBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer), out: string[] = [];
  for (let i = 0; i < bytes.length; i += 3) {
    const left = bytes.length - i, v = (bytes[i] << 16) | ((bytes[i + 1] || 0) << 8) | (bytes[i + 2] || 0);
    out.push(B64[(v >> 18) & 63] + B64[(v >> 12) & 63] + (left > 1 ? B64[(v >> 6) & 63] : "=") + (left > 2 ? B64[v & 63] : "="));
  }
  return out.join("");
}

export async function downloadFile(path: string, filename: string, mime: string, params?: Record<string, string>): Promise<void> {
  if (Platform.OS === "web") {
    const res = await api.get(path, { params, responseType: "blob" });
    const g: any = globalThis;
    const url = g.URL.createObjectURL(res.data instanceof g.Blob ? res.data : new g.Blob([res.data], { type: mime }));
    const a = g.document.createElement("a");
    a.href = url; a.download = filename; a.click();
    g.URL.revokeObjectURL(url);
    return;
  }
  const res = await api.get(path, { params, responseType: "arraybuffer" });
  const uri = `${FileSystem.cacheDirectory}${filename}`;
  await FileSystem.writeAsStringAsync(uri, toBase64(res.data as ArrayBuffer), { encoding: FileSystem.EncodingType.Base64 });
  if (!await Sharing.isAvailableAsync()) throw new Error("Sharing is not available on this device.");
  await Sharing.shareAsync(uri, { mimeType: mime, dialogTitle: `Open or save ${filename}` });
}
