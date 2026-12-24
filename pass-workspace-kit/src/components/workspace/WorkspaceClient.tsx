"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useState } from "react";
import { ENGINE } from "@/lib/config";
import { useSession } from "@/lib/session";
import { AuthGate } from "./AuthGate";
import { Splash } from "./Splash";

// Workspace state uses the browser clock and local store, so the screen renders only in the browser.
const Workspace = dynamic(() => import("./Workspace").then((m) => {
  return function LoadedWorkspace({ onReady }: { onReady: () => void }) {
    useEffect(onReady, [onReady]);
    return <m.Workspace />;
  };
}), { ssr: false });

export function WorkspaceClient() {
  const status = useSession((s) => s.status);
  const [ready, setReady] = useState(false);
  const onReady = useCallback(() => setReady(true), []);

  const workspace = <Workspace onReady={onReady} />;
  // The demo needs no sign-in, so it never leaves `checking`.
  const busy = ENGINE === "mock" || status === "in" ? !ready : status === "checking";
  return (
    <>
      {ENGINE === "mock" ? workspace : <AuthGate>{workspace}</AuthGate>}
      <Splash busy={busy} />
    </>
  );
}
