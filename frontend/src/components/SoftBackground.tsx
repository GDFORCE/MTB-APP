import React from "react";
import { Dimensions, Platform, StyleSheet, useWindowDimensions } from "react-native";
import Svg, { Defs, Ellipse, RadialGradient, Stop } from "react-native-svg";
import { colors } from "@/src/theme/tokens";

// A soft blue and teal glow behind a screen. Nothing in it has an edge, so text
// stays easy to read on top of it.

const GLOWS = [
  { id: "topLeft", color: colors.dawnFrom, strength: 0.36, x: 0.05, y: 0.04, rx: 0.9, ry: 0.32 },
  { id: "right", color: "#19A89A", strength: 0.28, x: 1.05, y: 0.27, rx: 0.75, ry: 0.3 },
  { id: "bottom", color: colors.dawnFrom, strength: 0.3, x: 0.35, y: 1.02, rx: 1.05, ry: 0.34 },
];

export function SoftBackground() {
  const window = useWindowDimensions();
  // The whole phone screen, so the glow does not move when the keyboard opens.
  const { width: w, height: h } = Platform.OS === "web" ? window : Dimensions.get("screen");
  return (
    <Svg pointerEvents="none" width={w} height={h} style={StyleSheet.absoluteFill}>
      <Defs>
        {GLOWS.map((g) => (
          <RadialGradient key={g.id} id={g.id} cx="50%" cy="50%" r="50%">
            <Stop offset="0" stopColor={g.color} stopOpacity={g.strength} />
            <Stop offset="0.5" stopColor={g.color} stopOpacity={g.strength * 0.45} />
            <Stop offset="1" stopColor={g.color} stopOpacity={0} />
          </RadialGradient>
        ))}
      </Defs>
      {GLOWS.map((g) => <Ellipse key={g.id} cx={w * g.x} cy={h * g.y} rx={w * g.rx} ry={h * g.ry} fill={`url(#${g.id})`} />)}
    </Svg>
  );
}
