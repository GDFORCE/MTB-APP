// The bell of everybody but a sponsor or CRO (theirs: sponsor/notifications). The list itself: NoticesPage.
import React from "react";
import { ScreenHeader } from "@/src/components/ScreenHeader";
import { NoticesPage } from "@/src/notifications/NoticesPage";

export default function Notifications() {
  return <NoticesPage header={(readAll) => <ScreenHeader eyebrow="Stay updated" title="Notifications" right={readAll} />} />;
}
