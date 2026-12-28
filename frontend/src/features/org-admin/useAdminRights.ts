// Administrator rights can pass to a colleague while the app is open. The person who had them is told who has them now;
// the buttons and pages go by themselves, because every screen reads `user.org_admin`.
import { useEffect, useRef } from "react";
import { api } from "@/src/api/client";
import { useAuth, type User } from "@/src/auth/AuthContext";
import { useUnread } from "@/src/hooks/unread";
import { say } from "@/src/lib/messages";

const ENDED = "You are not an administrator any more.";

export function useAdminRights() {
  const { user, refresh } = useAuth();
  const before = useRef<{ id?: string; admin: boolean }>({ admin: false });
  const id = user?.id, admin = !!user?.org_admin, organization = user?.organization;
  useEffect(() => {
    const lost = before.current.id === id && before.current.admin && !admin;
    before.current = { id, admin };
    if (!lost) return;
    api.get<User[]>("/team").then(({ data }) => {
      const now = data.filter((person) => person.org_admin && person.organization === organization && person.id !== id);
      say(now.length === 1 ? `${now[0].full_name} is the administrator now.` : ENDED);
    }).catch(() => say(ENDED));
  }, [id, admin, organization]);

  // A new notice can be about the transfer.
  const notices = useUnread("notices");
  const seen = useRef<number | null>(null);
  useEffect(() => {
    if (notices !== null && seen.current !== null && notices > seen.current) void refresh();
    seen.current = notices;
  }, [notices, refresh]);
}
