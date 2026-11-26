"use client";

import { motion } from "motion/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { AnimatedCheck } from "@/components/auth/animated-check";
import { Stagger, StaggerItem } from "@/components/motion/stagger";
import { Button } from "@/components/ui/button";

const REDIRECT_DELAY_MS = 2000;

interface VerifiedRedirectProps {
  to?: string;
  title?: string;
  body?: string;
}

export function VerifiedRedirect({
  to = "/chat",
  title = "Email verified",
  body = "You're signed in. Taking you to your workspace.",
}: VerifiedRedirectProps) {
  const router = useRouter();

  useEffect(() => {
    router.prefetch(to);
    const id = window.setTimeout(() => router.replace(to), REDIRECT_DELAY_MS);
    return () => window.clearTimeout(id);
  }, [router, to]);

  return (
    <Stagger className="space-y-8">
      <StaggerItem>
        <AnimatedCheck />
      </StaggerItem>
      <StaggerItem className="space-y-2" >
         <h1 className="text-4xl font-semibold">{title}</h1>
        <p role="status" className="text-muted-foreground">
          {body}
        </p>
      </StaggerItem>
      <StaggerItem className="space-y-3">
        <div className="h-1 overflow-hidden rounded-full bg-border" aria-hidden="true">
          <motion.div
            className="h-full bg-brand"
            initial={{ width: "0%" }}
            animate={{ width: "100%" }}
            transition={{ duration: REDIRECT_DELAY_MS / 1000, ease: "linear" }}
          />
        </div>
        <Button
          render={<Link href={to} replace />}
          nativeButton={false}
          className="h-12 w-full rounded-xl text-base"
        >
          Go to my workspace
        </Button>
      </StaggerItem>
    </Stagger>
  );
}