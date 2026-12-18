"use client";

import dynamic from "next/dynamic";

// Workspace state uses the browser clock and local store, so the screen renders only in the browser.
const Workspace = dynamic(() => import("./Workspace").then((m) => m.Workspace), { ssr: false });

export function WorkspaceClient() {
  return <Workspace />;
}
