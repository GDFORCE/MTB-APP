// A chat the person can no longer open: they were removed from the group, or it was deleted. An old alert may still lead here.
import React from "react";
import { UserX } from "lucide-react-native";
import { BlurCard } from "@/src/components/BlurCard";
import { colors } from "@/src/theme/tokens";
import type { GoneChat } from "./gone";

export { goneChat, type GoneChat } from "./gone";

export function GoneChatCard({ chat, onClose }: { chat: GoneChat; onClose: () => void }) {
  return (
    <BlurCard testID="chat-gone" icon={UserX} tone={colors.violet} title={chat.title} message={chat.message}
      onBack={onClose} actions={[{ label: "Go to Messages", go: onClose }]} />
  );
}
