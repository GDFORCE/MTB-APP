// The bell of a sponsor or CRO: the same list as everybody's, with its own kinds of notices and the bottom bar.
import React from "react";
import { TabHeader } from "@/src/features/clinical/components/TabHeader";
import { SponsorBottomNav } from "@/src/features/sponsor/components/SponsorBottomNav";
import { groupOf, groupsShown } from "@/src/features/sponsor/notices";
import { NoticesPage } from "@/src/notifications/NoticesPage";

const KINDS = { of: groupOf, shown: groupsShown };

export default function SponsorNotifications() {
  return <NoticesPage kinds={KINDS} header={(readAll) => <TabHeader title="Notifications" action={readAll ?? null} />} footer={<SponsorBottomNav active="notifs" />} />;
}
