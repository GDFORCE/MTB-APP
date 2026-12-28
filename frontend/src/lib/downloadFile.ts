// Fetches a file from the server and opens the phone's share/save card (or the browser's download). On a phone it goes
// straight to a file, never through the app's memory: a file may have 100 MB.
import { Platform } from "react-native";
import * as FileSystem from "expo-file-system/legacy";
import * as Sharing from "expo-sharing";
import { api, requestHeaders } from "@/src/api/client";
import { placeFor } from "@/src/lib/fileCache";
import { safeFileName } from "@/src/lib/fileName";

/** Phone only: the file, saved in the app's own folder. A refusal looks like one of the api client. */
export async function saveToPhone(path: string, filename: string, params?: Record<string, string>): Promise<{ uri: string; type: string }> {
  const uri = await placeFor(safeFileName(filename));
  const get = async () => FileSystem.downloadAsync(api.getUri({ url: path, params }), uri,
    { headers: await requestHeaders(), sessionType: FileSystem.FileSystemSessionType.FOREGROUND });
  let got = await get();
  if (got.status === 401) {          // the sign-in ran out: an ordinary request renews it, or ends the session
    await api.get("/auth/me");
    got = await get();
  }
  if (got.status >= 200 && got.status < 300) {
    const type = Object.entries(got.headers || {}).find(([name]) => name.toLowerCase() === "content-type")?.[1] || "";
    return { uri, type: String(type).split(";")[0] };
  }
  let data: any;
  try { data = JSON.parse(await FileSystem.readAsStringAsync(uri)); } catch { /* the host's own page: no words to show */ }
  await FileSystem.deleteAsync(uri, { idempotent: true }).catch(() => undefined);
  throw Object.assign(new Error("Not downloaded."), { response: { status: got.status, data } });
}

export async function downloadFile(path: string, filename: string, mime: string, params?: Record<string, string>): Promise<void> {
  if (Platform.OS === "web") {
    const res = await api.get(path, { params, responseType: "blob" });
    const g: any = globalThis;
    const url = g.URL.createObjectURL(res.data instanceof g.Blob ? res.data : new g.Blob([res.data], { type: mime }));
    const a = g.document.createElement("a");
    a.href = url; a.download = filename;
    g.document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => g.URL.revokeObjectURL(url), 4000);     // some browsers read it only after the click
    return;
  }
  if (!await Sharing.isAvailableAsync()) throw Object.assign(new Error("This phone cannot open or save files from the app."), { shown: true });
  const { uri } = await saveToPhone(path, filename, params);
  await Sharing.shareAsync(uri, { mimeType: mime, dialogTitle: `Open or save ${filename}` });
}
