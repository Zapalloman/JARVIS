"use client";

import { useEffect } from "react";

/** Registers the PWA service worker. Production builds only — during
 * `next dev` a cached shell would mask live edits. */
export default function ServiceWorker() {
  useEffect(() => {
    if (process.env.NODE_ENV !== "production") return;
    if (!("serviceWorker" in navigator)) return;
    navigator.serviceWorker.register("/app/sw.js", { scope: "/app/", updateViaCache: "none" }).catch(() => {
      // Non-fatal: the app works fully without offline support.
    });
  }, []);
  return null;
}
