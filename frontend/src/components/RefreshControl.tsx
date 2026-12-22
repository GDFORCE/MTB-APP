import React from "react";
import { RefreshControl as NativeRefreshControl, RefreshControlProps } from "react-native";
import { bypassApiCache } from "@/src/api/cache";

// React Native's RefreshControl, except that pulling down always reads from
// the server instead of the app's saved answers (src/api/cache.ts).
export const RefreshControl = React.forwardRef<NativeRefreshControl, RefreshControlProps>(
  function RefreshControl({ onRefresh, ...rest }, ref) {
    return (
      <NativeRefreshControl
        ref={ref}
        {...rest}
        onRefresh={onRefresh ? () => { bypassApiCache(); onRefresh(); } : undefined}
      />
    );
  },
);
