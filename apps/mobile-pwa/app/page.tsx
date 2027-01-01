"use client";

import { useEffect, useState } from "react";
import Chat from "@/components/Chat";
import Connections from "@/components/Connections";
import Pairing from "@/components/Pairing";
import { clearToken, getToken } from "@/lib/gateway";

export default function Home() {
  // null = still reading localStorage (avoids a hydration flash).
  const [paired, setPaired] = useState<boolean | null>(null);
  const [view, setView] = useState<"chat" | "connections">("chat");

  useEffect(() => {
    const hasToken = getToken() !== null;
    // Already paired: drop an unused pairing link from the address bar.
    const { search, hash } = window.location;
    if (hasToken && (hash.startsWith("#pair=") || new URLSearchParams(search).has("pair"))) {
      window.history.replaceState(null, "", window.location.pathname);
    }
    setPaired(hasToken);
  }, []);

  if (paired === null) return null;
  if (!paired) return <Pairing onPaired={() => setPaired(true)} />;
  const token = getToken();
  if (view === "connections" && token) {
    return (
      <Connections
        token={token}
        onBack={() => setView("chat")}
        onUnpaired={() => {
          clearToken();
          setPaired(false);
        }}
      />
    );
  }
  return (
    <Chat onUnpaired={() => setPaired(false)} onOpenConnections={() => setView("connections")} />
  );
}
