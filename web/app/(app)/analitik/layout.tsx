"use client";

import type { ReactNode } from "react";
import { AnalyticsTabs } from "@/components/AnalyticsBits";
import { useMe } from "@/components/Session";
import { Alert } from "@/components/ui";

export default function AnalyticsLayout({ children }: { children: ReactNode }) {
  const me = useMe();
  if (!me.permissions.includes("analytics")) return <Alert>Analitik hanya untuk manajer dan owner.</Alert>;
  return (
    <div>
      <AnalyticsTabs />
      {children}
    </div>
  );
}
