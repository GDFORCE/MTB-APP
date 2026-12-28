// A list whose finished rows are seen to go: a row that is no longer in `rows` stays a moment (so "Done" can be read),
// then slides out while the rows below move up.
import React, { useEffect, useRef, useState } from "react";
import { Animated, Easing, View } from "react-native";
import { prefersReducedMotion } from "@/src/lib/motion";

type Row = { id: string };
type Shown<T> = { row: T; leaving: boolean };

/** `rows` with those of `before` that are gone put back where they stood, marked as leaving. */
export function withLeaving<T extends Row>(before: Shown<T>[], rows: T[]): Shown<T>[] {
  const now = new Set(rows.map((row) => row.id));
  const out: Shown<T>[] = rows.map((row) => ({ row, leaving: false }));
  before.forEach((item, index) => {
    if (!now.has(item.row.id)) out.splice(Math.min(index, out.length), 0, { row: item.row, leaving: true });
  });
  return out;
}

export function LeavingList<T extends Row>({ rows, render, gap = 8 }: {
  rows: T[]; render: (row: T, index: number, leaving: boolean, count: number) => React.ReactNode; gap?: number;
}) {
  const [last, setLast] = useState(rows);
  const [shown, setShown] = useState<Shown<T>[]>(() => withLeaving([], rows));
  if (last !== rows) {                                     // worked out while drawing, so no row blinks
    setLast(rows);
    setShown(withLeaving(prefersReducedMotion() ? [] : shown, rows));
  }
  const gone = (id: string) => setShown((list) => list.filter((item) => !(item.leaving && item.row.id === id)));
  return <View>
    {shown.map(({ row, leaving }, index) => (
      <Leaving key={row.id} leaving={leaving} gap={index < shown.length - 1 ? gap : 0} onGone={() => gone(row.id)}>
        {render(row, index, leaving, shown.length)}
      </Leaving>
    ))}
  </View>;
}

function Leaving({ leaving, gap, onGone, children }: { leaving: boolean; gap: number; onGone: () => void; children: React.ReactNode }) {
  const height = useRef(0);
  const [value, setValue] = useState<Animated.Value | null>(null);
  const done = useRef(onGone);
  done.current = onGone;
  useEffect(() => {
    if (!leaving) { setValue(null); return; }
    const left = new Animated.Value(1);
    setValue(left);
    const run = Animated.timing(left, { toValue: 0, duration: 420, delay: 900, easing: Easing.inOut(Easing.cubic), useNativeDriver: false });
    run.start(({ finished }) => { if (finished) done.current(); });
    return () => run.stop();
  }, [leaving]);
  return (
    <Animated.View onLayout={(event) => { if (!value) height.current = event.nativeEvent.layout.height; }}
      style={value ? { overflow: "hidden", opacity: value, height: Animated.multiply(value, height.current),
        transform: [{ translateX: value.interpolate({ inputRange: [0, 1], outputRange: [60, 0] }) }] } : null}>
      <View style={{ paddingBottom: gap }}>{children}</View>
    </Animated.View>
  );
}
