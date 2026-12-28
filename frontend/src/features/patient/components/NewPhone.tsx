// The study team corrected the phone number: the patient says whether the new one is theirs and confirms it with the
// code sent to it. Until then they sign in with the old one (no. 270).
import React, { useState } from "react";
import { Phone } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { VerifySheet } from "@/src/features/account/ContactMark";
import { BlurCard } from "@/src/components/BlurCard";
import { say } from "@/src/lib/messages";
import { colors } from "@/src/theme/tokens";

let later = "";      // "Later" holds until the app starts again

export function NewPhone({ phone, onDone }: { phone: string; onDone: () => void }) {
  const [step, setStep] = useState<"ask" | "code">("ask");
  const [closed, setClosed] = useState(later === phone);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (closed) return null;
  if (step === "code") return <VerifySheet field="phone" value={phone} onClose={() => { setStep("ask"); onDone(); }} />;
  const wrong = async () => {
    setBusy(true); setError("");
    try { await api.post("/me/new-phone/refuse"); say("Thank you. Your old number stays, and your study team knows."); setClosed(true); onDone(); }
    catch (e) { setError(errorText(e, "Couldn't send your answer. Try again.")); setBusy(false); }
  };
  return <BlurCard testID="new-phone" icon={Phone} tone={colors.primary} title="Is this your new phone number?" busy={busy} error={error}
    message={`Your study team entered ${phone}. We send a code to it. After that you sign in with this number.`}
    onBack={() => { later = phone; setClosed(true); }}
    actions={[{ label: "Yes, send the code", go: () => setStep("code") }, { label: "No, this is wrong", go: () => void wrong() },
      { label: "Later", go: () => { later = phone; setClosed(true); } }]} />;
}
