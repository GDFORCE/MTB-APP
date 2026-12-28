// Sending files to the server and opening them again (POST /api/files, GET /api/files/{id}). A file is read only with
// the person's sign-in, so <Image src=url> does not work: it is fetched first (an object URL in a browser, a file on a
// phone). What may be sent, and the words when something is refused, are in uploadRules.ts.
import { Platform } from "react-native";
import * as FileSystem from "expo-file-system/legacy";
import { api } from "@/src/api/client";
import { downloadFile as saveFile, saveToPhone } from "@/src/lib/downloadFile";
import { NotSent, STOPPED, whyNot } from "@/src/lib/uploadRules";

export type PickedAsset = { uri: string; name: string; mimeType?: string; file?: any; size?: number };
export type UploadedFile = { id: string; name: string; size: number; content_type: string; url: string; kind?: string; /** Who sees a trial's file: trialDocuments.ts. */ audience?: string; from_org?: string; /** The reader may take it out of the trial. */ can_remove?: boolean };
export type UploadScope = {
  scopeType?: "user" | "trial" | "ticket" | "conversation";
  scopeId?: string;
  // Explicit bearer token — used when uploading right after account creation,
  // before the session is persisted to the token store (deferred register doc).
  token?: string;
};
export type Sending = {
  /** How far it is, in bytes. */
  onProgress?: (sent: number, total: number) => void;
  /** "Cancel". */
  signal?: AbortSignal;
};

/** The file ready for the form, and its size where the phone or the browser tells it. */
async function read(asset: PickedAsset): Promise<{ part: any; size?: number }> {
  if (Platform.OS === "web") {
    // Browsers require a real Blob/File for multipart. Prefer the picker's File;
    // otherwise fetch the (blob:/data:) uri into a Blob.
    const file: Blob = asset.file || await (await fetch(asset.uri)).blob();
    return { part: file, size: file.size };
  }
  const info: any = asset.size ? null : await FileSystem.getInfoAsync(asset.uri).catch(() => null);
  return { part: { uri: asset.uri, name: asset.name, type: asset.mimeType || "application/octet-stream" }, size: asset.size || info?.size };
}

const TICK = 5000;
/** Sends one file. There is no time limit for a big file on slow wifi: it stops only when nothing moves for a minute, or
 * when the server says nothing two minutes after it has everything. */
export async function uploadFile(asset: PickedAsset, scope: UploadScope = {}, { onProgress, signal }: Sending = {}): Promise<UploadedFile> {
  const { part, size } = await read(asset);
  const no = whyNot(asset.name, size);
  if (no) throw new NotSent(no);
  if (signal?.aborted) throw new NotSent("", true);
  const form = new FormData();
  if (Platform.OS === "web") form.append("file", part, asset.name); else form.append("file", part);
  form.append("scope_type", scope.scopeType || "user");
  if (scope.scopeId) form.append("scope_id", scope.scopeId);
  const headers: Record<string, string> = { "Content-Type": "multipart/form-data" };
  if (scope.token) headers.Authorization = `Bearer ${scope.token}`;

  const stop = new AbortController();
  const cancel = () => stop.abort();
  signal?.addEventListener("abort", cancel);
  // Counted in ticks, not by the clock: while the phone sleeps nothing is counted against the file.
  let still = 0, sent = 0, all = false, stuck = false;
  const watch = setInterval(() => {
    still += 1;
    if (still * TICK >= (all ? 120_000 : 60_000)) { stuck = true; stop.abort(); }
  }, TICK);
  try {
    const r = await api.post("/files", form, {
      headers, signal: stop.signal,
      onUploadProgress: ({ loaded, total }) => {
        if (loaded !== sent) still = 0;
        sent = loaded;
        const whole = total || size || loaded;
        all = loaded >= whole;
        onProgress?.(loaded, whole);
      },
    });
    return r.data as UploadedFile;
  } catch (e) {
    if (stuck) throw new NotSent(STOPPED);
    if (signal?.aborted) throw new NotSent("", true);
    throw e;
  } finally {
    clearInterval(watch);
    signal?.removeEventListener("abort", cancel);
  }
}

// An uploaded file as something an <Image> or a player can show: an object URL in a browser, a file on a phone.
export async function fetchFileUri(fileId: string): Promise<string> {
  const path = `/files/${fileId}`;
  if (Platform.OS === "web") {
    const r = await api.get(path, { responseType: "blob" });
    return URL.createObjectURL(r.data as Blob);
  }
  const { uri, type } = await saveToPhone(path, fileId);
  const ending = { "image/jpeg": ".jpg", "image/png": ".png", "audio/m4a": ".m4a", "audio/mp4": ".m4a", "audio/x-m4a": ".m4a" }[type];
  if (!ending) return uri;
  await FileSystem.moveAsync({ from: uri, to: uri + ending });      // the iPhone's player asks for a name that says what it is
  return uri + ending;
}

// Download an authed file: the browser saves it, a phone opens its share card, where the person opens or saves it.
export function downloadFile(file: { id: string; name: string; content_type?: string }): Promise<void> {
  return saveFile(`/files/${file.id}`, file.name, file.content_type || "application/octet-stream");
}

// ── Deferred registration verification-doc holder ──────────────────────────
// Registration is fully pre-auth (register → verify-phone → [verify-email] →
// set-password), but POST /files needs a token. So the
// doc is SELECTED during
// registration and stashed here (module-scope survives the multi-screen flow),
// then uploaded from set-password right after /auth/register/complete returns a
// token. Cleared once consumed.
let pendingVerificationDoc: PickedAsset | null = null;
export function setPendingVerificationDoc(a: PickedAsset | null) { pendingVerificationDoc = a; }
export function peekPendingVerificationDoc(): PickedAsset | null { return pendingVerificationDoc; }
export function takePendingVerificationDoc(): PickedAsset | null {
  const a = pendingVerificationDoc;
  pendingVerificationDoc = null;
  return a;
}
