import React, { useEffect, useRef, useState } from "react";
import {
  AccessibilityInfo,
  Animated,
  Easing,
  StyleProp,
  Text,
  TextStyle,
  ViewStyle,
} from "react-native";

export type ClinicalDashboardTask = {
  id: string;
  type: "admin_task" | "overdue_visit" | "window_closes_today" | "visit_today" | "schedule_review" | "unread_messages"
    | "brief_decision" | "team_request" | "schedule_confirm" | "ownership_transfer";
  title: string;
  subtitle: string;
  due: string | null;
  due_label?: string;
  deadline_state?: "overdue" | "window_closes_today" | "scheduled_today" | "waiting";
  /** A protocol-brief patient's item: worked out from their schedule; acted on in the brief patient screen. */
  source?: "brief";
  /** Brief visit key ("V3#2") for visit items; ``input`` for a question the schedule waits for (brief_decision). */
  visit_key?: string;
  input?: string;
  days_overdue?: number;
  patient_id?: string;
  trial_id?: string;
  visit_instance_id?: string;
  visit_name?: string;
  /** The PI who sees the patient: on a coordinator's list, and on a hospital's or SMO's (/site/attention). The trial's name also on a shared trial. */
  pi_name?: string;
  trial_name?: string;
  /** The protocol ID of that trial. */
  trial_code?: string;
  /** What is to be done at the visit (older trials; a brief visit's pop-up reads them itself). */
  activities?: string[];
  scheduled_date?: string | null;
  window_start?: string | null;
  window_end?: string | null;
  workflow_task_id?: string;
  workflow_task_kind?: "admin_tasks";
  schedule_review_id?: string;
  priority: "high" | "medium" | "low";
  count?: number;
  /** A PI or coordinator asks the administrator to invite somebody (team_request). */
  request_id?: string;
  email?: string;
  problem?: string;
  /** The person to invite and who asked. */
  name?: string;
  asker?: string;
};

export type ClinicalDashboardVisit = {
  id: string;
  source?: "brief";
  patient_id: string;
  trial_id?: string;
  name?: string;
  scheduled_date?: string;
  window_start?: string | null;
  window_end?: string | null;
  status?: string;
  patient_initials?: string;
  subject_label?: string;
  protocol_id?: string;
  condition?: string;
  activities?: string[];
  pi_name?: string;
  site?: string;
};

export type ClinicalDashboard = {
  role: "pi" | "crc";
  generated_at: string;
  totals: {
    trials: number;
    patients: number;
    sites: number;
    sponsors: number;
    team: number;
    pis: number;
    crcs: number;
  };
  today: {
    date: string;
    total: number;
    completed: number;
    pending: number;
    overdue: number;
  };
  trials: any[];
  patients: any[];
  tasks: ClinicalDashboardTask[];
  /** How many tasks were done today (a CRC's Home), whoever recorded them. */
  tasks_done_today?: number | null;
  access_tasks?: ClinicalDashboardTask[];
  today_visits: ClinicalDashboardVisit[];
  upcoming_visits: ClinicalDashboardVisit[];
  day_counts?: Record<string, number>;
  team: any[];
  sites: string[];
  sponsors: string[];
  capabilities: {
    can_add_patient: boolean;
    can_create_trial: boolean;
    can_review_schedules: boolean;
    can_complete_visits: boolean;
    can_invite_patients: boolean;
    can_view_team_calendar: boolean;
    can_manage_organization: boolean;
  };
};

export function useReducedMotion() {
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    let alive = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .then((value) => { if (alive) setReduced(value); })
      .catch(() => {});
    const subscription = AccessibilityInfo.addEventListener(
      "reduceMotionChanged",
      setReduced,
    );
    return () => {
      alive = false;
      subscription.remove();
    };
  }, []);

  return reduced;
}

export function DashboardReveal({
  children,
  delay = 0,
  style,
}: {
  children: React.ReactNode;
  delay?: number;
  style?: StyleProp<ViewStyle>;
}) {
  const reduced = useReducedMotion();
  const progress = useRef(new Animated.Value(reduced ? 1 : 0)).current;

  useEffect(() => {
    if (reduced) {
      progress.setValue(1);
      return;
    }
    Animated.timing(progress, {
      toValue: 1,
      delay,
      duration: 360,
      easing: Easing.out(Easing.cubic),
      useNativeDriver: true,
    }).start();
  }, [delay, progress, reduced]);

  return (
    <Animated.View
      style={[
        style,
        {
          opacity: progress,
          transform: [{
            translateY: progress.interpolate({
              inputRange: [0, 1],
              outputRange: [10, 0],
            }),
          }],
        },
      ]}
    >
      {children}
    </Animated.View>
  );
}

// Last number each counter showed, so a screen opened again starts from it and
// only animates when the number has changed (not from 0 on every visit).
const lastShownCount = new Map<string, number>();

export function AnimatedCount({
  value,
  style,
  memoryKey,
}: {
  value: number;
  style?: StyleProp<TextStyle>;
  memoryKey?: string;
}) {
  const reduced = useReducedMotion();
  const start = reduced ? value : (memoryKey ? lastShownCount.get(memoryKey) ?? 0 : 0);
  const animated = useRef(new Animated.Value(start)).current;
  const [display, setDisplay] = useState(start);

  useEffect(() => {
    const id = animated.addListener(({ value: current }) => {
      const shown = Math.round(current);
      if (memoryKey) lastShownCount.set(memoryKey, shown);
      setDisplay(shown);
    });
    return () => animated.removeListener(id);
  }, [animated]);

  useEffect(() => {
    if (reduced) {
      animated.setValue(value);
      setDisplay(value);
      if (memoryKey) lastShownCount.set(memoryKey, value);
      return;
    }
    Animated.timing(animated, {
      toValue: value,
      duration: 520,
      easing: Easing.out(Easing.cubic),
      useNativeDriver: false,
    }).start();
  }, [animated, reduced, value, memoryKey]);

  return <Text style={style}>{display}</Text>;
}

export function useAnimatedProgress(value: number) {
  const reduced = useReducedMotion();
  const animated = useRef(new Animated.Value(reduced ? value : 0)).current;
  const [display, setDisplay] = useState(reduced ? value : 0);

  useEffect(() => {
    const id = animated.addListener(({ value: current }) => setDisplay(current));
    return () => animated.removeListener(id);
  }, [animated]);

  useEffect(() => {
    if (reduced) {
      animated.setValue(value);
      setDisplay(value);
      return;
    }
    Animated.timing(animated, {
      toValue: value,
      duration: 650,
      easing: Easing.out(Easing.cubic),
      useNativeDriver: false,
    }).start();
  }, [animated, reduced, value]);

  return display;
}
