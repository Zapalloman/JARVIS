"use client";

import { useEffect, useState } from "react";
import Chat from "@/components/Chat";
import Pairing from "@/components/Pairing";
import { getToken } from "@/lib/gateway";

export default function Home() {
  // null = still reading localStorage (avoids a hydration flash).
  const [paired, setPaired] = useState<boolean | null>(null);

  useEffect(() => {
    setPaired(getToken() !== null);
  }, []);

  if (paired === null) return null;
  return paired ? (
    <Chat onUnpaired={() => setPaired(false)} />
  ) : (
    <Pairing onPaired={() => setPaired(true)} />
  );
}
