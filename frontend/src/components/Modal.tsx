// Every window over a page (sheet, question, list to pick from). Use this one, not the one of react-native: on an iPhone
// that one only knows upright, so a sheet would throw a phone held sideways back (owner, 2026-12-28, no. 318). It also
// keeps the words out from under the camera at the side.
import React from "react";
import { Modal as Window, type ModalProps, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { colors } from "@/src/theme/tokens";

const EVERY_WAY: ModalProps["supportedOrientations"] = ["portrait", "portrait-upside-down", "landscape", "landscape-left", "landscape-right"];

export function Modal({ children, ...rest }: ModalProps & { children?: React.ReactNode }) {
  const { left, right } = useSafeAreaInsets();
  return (
    <Window supportedOrientations={EVERY_WAY} {...rest}>
      {/* The same views upright and sideways: with others, turning the phone would empty what was typed. */}
      <View style={[s.page, { paddingLeft: left, paddingRight: right, backgroundColor: rest.transparent ? undefined : colors.background }]}>
        <View style={[s.side, { left: 0, width: rest.transparent ? left : 0 }]} />
        <View style={[s.side, { right: 0, width: rest.transparent ? right : 0 }]} />
        {children}
      </View>
    </Window>
  );
}

const s = StyleSheet.create({
  page: { flex: 1 },
  side: { position: "absolute", top: 0, bottom: 0, backgroundColor: "rgba(15,27,45,0.45)" },
});
