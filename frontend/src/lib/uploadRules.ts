// What may be sent to the server, and what to say when a file is refused. The same limit is in backend/server.py
// (FILE_MAX_BYTES). Add Site's Upload File and the protocol of Add Trial have limits of their own.
import { goneChat } from "../features/chat/gone.ts";

const MB = 1024 * 1024;
export const MOST_MB = 100;
export const MOST_BYTES = MOST_MB * MB;
const KINDS = ["pdf", "docx", "png", "jpg", "jpeg", "m4a"];

export const mb = (bytes: number) => Math.ceil(bytes / MB);
export const TOO_LARGE = (bytes: number) => `This file is too large (${mb(bytes)} MB). The most is ${MOST_MB} MB.`;
export const WRONG_KIND = "This kind of file cannot be sent. You can send PDF, Word, PNG and JPG files.";
export const EMPTY = "The file is empty.";

/** Why this file cannot be sent; "" when it can. An unknown size is left to the server. */
export function whyNot(name: string, size?: number): string {
  if (size !== undefined && size > MOST_BYTES) return TOO_LARGE(size);
  if (!KINDS.includes(name.includes(".") ? name.split(".").pop()!.toLowerCase() : "")) return WRONG_KIND;
  return size === 0 ? EMPTY : "";
}

/** The picture the phone gives is a JPG or PNG, but it may still carry its old name (IMG_1.HEIC). */
export function photoName(name: string | null | undefined, mimeType?: string | null): string {
  const kind = mimeType === "image/png" ? "png" : "jpg";
  if (!name) return `photo-${Date.now()}.${kind}`;
  return /\.(png|jpe?g)$/i.test(name) || (mimeType && !/^image\/(png|jpe?g|hei[cf])$/i.test(mimeType)) ? name : `${name.replace(/\.[^.]+$/, "")}.${kind}`;
}

/** "45 of 100 MB"; nothing for a small file, which is gone before it can be read. */
export function howFar(sent: number, total: number): string {
  return total < MB ? "" : `${Math.min(Math.floor(sent / MB), mb(total))} of ${mb(total)} MB`;
}

/** Refused before anything was sent, or stopped on the way. `cancelled`: by the person, so there is nothing to say. */
export class NotSent extends Error {
  cancelled: boolean;
  constructor(words: string, cancelled = false) { super(words); this.cancelled = cancelled; }
}
export const STOPPED = "The file did not get through: nothing moved for a minute. Check your internet and try again.";

/** The real reason a file was not sent; "Try again" only where trying again can help. "" = cancelled by the person. */
export function whyNotSent(e: any, chat = false): string {
  if (e instanceof NotSent) return e.cancelled ? "" : e.message;
  const status = e?.response?.status, detail = e?.response?.data?.detail;
  const words = typeof detail === "string" ? detail : "";
  if (!status) return "There is no internet. The file was not sent. Try again when you are connected.";
  if (chat && (status === 403 || status === 404)) {
    const gone = goneChat(e);
    return status === 403 && words && !/not a participant/i.test(words) ? words : gone ? `${gone.title}.` : words;
  }
  if (status === 413) return words || `This file is too large. The most is ${MOST_MB} MB.`;
  if (status < 500 && status !== 429 && words) return words;
  return "The file was not sent. Try again in a moment.";
}

/** Sending the same file once more can help: the way there failed, not the file. */
export const canTryAgain = (e: any): boolean => {
  if (e instanceof NotSent) return e.message === STOPPED;
  const status = e?.response?.status;
  return !status || status === 401 || status === 429 || status >= 500;
};

/** The same for a file that did not open. */
export function whyNotOpened(e: any): string {
  const status = e?.response?.status, detail = e?.response?.data?.detail;
  if (!status) return e?.shown ? String(e.message) : "Check your internet and try again.";
  if (status === 404) return typeof detail === "string" && detail !== "File not found" ? detail : "This file is no longer there.";
  if (status === 403) return "You can no longer open this file.";
  return "Try again in a moment.";
}
