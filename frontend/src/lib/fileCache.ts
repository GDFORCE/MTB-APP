// Files opened on a phone are kept in one folder of its own while they are shown or shared. They may name patients, so
// the folder is emptied when the app starts and when somebody signs in or out. Browsers keep nothing.
import { Platform } from "react-native";
import * as FileSystem from "expo-file-system/legacy";

const FOLDER = `${FileSystem.cacheDirectory}opened/`;

let cleaning: Promise<void> = Promise.resolve();

export async function placeFor(name: string): Promise<string> {
  await cleaning;
  // A folder for each opening: a file being shared is never written over by another with the same name.
  const folder = `${FOLDER}${Date.now()}-${Math.random().toString(36).slice(2, 8)}/`;
  await FileSystem.makeDirectoryAsync(folder, { intermediates: true });
  return folder + name;
}

export function forgetFiles(): Promise<void> {
  if (Platform.OS !== "web") cleaning = cleaning.then(() => FileSystem.deleteAsync(FOLDER, { idempotent: true })).catch(() => undefined);
  return cleaning;
}

void forgetFiles();
