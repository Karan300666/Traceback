"use client";

import { AnimatePresence } from "motion/react";
import { usePathname } from "next/navigation";
import { useRef } from "react";

import { BrandPanel } from "@/components/auth/brand-panel";
import { LoginForm } from "@/components/auth/login-form";
import { SignupForm } from "@/components/auth/signup-form";
import { Logo } from "@/components/brand/logo";
import { ModeToggle } from "@/components/mode-toggle";
import { ParallaxLayer } from "@/components/motion/parallax-layer";
import { useCursorTracking } from "@/hooks/use-cursor-tracking";
import { VerifyEmailFlow } from "@/components/auth/verify-email-flow";
import { ForgotPasswordForm } from "@/components/auth/forgot-password-form";
import { ResetPasswordForm } from "@/components/auth/reset-password-form";
export function AuthShell() {
  const pathname = usePathname() ?? "";
  const mode = pathname.startsWith("/signup")
    ? "signup"
    : pathname.startsWith("/verify-email")
      ? "verify"
      : pathname.startsWith("/forgot-password")
        ? "forgot"
        : pathname.startsWith("/reset-password")
          ? "reset"
          : "login";
  const formArea = useRef<HTMLElement>(null);
  const { x, y } = useCursorTracking(formArea);

  return (
    <div className="grid min-h-svh lg:grid-cols-[55fr_45fr]">
      <BrandPanel />
      <section
        ref={formArea}
        className="relative flex min-h-svh flex-col bg-card px-6 py-6 sm:px-12 lg:border-l lg:px-14"
      >
        <div className="flex items-center">
          <Logo className="lg:hidden" />
          <div className="ml-auto">
            <ModeToggle />
          </div>
        </div>
        <div className="flex flex-1 items-center justify-center py-10">
          <ParallaxLayer x={x} y={y} depth={4} className="w-full max-w-[26rem]">
            {mode === "login" && <LoginForm key="login" />}
            {mode === "signup" && <SignupForm key="signup" />}
            {mode === "verify" && <VerifyEmailFlow key="verify" />}
            {mode === "forgot" && <ForgotPasswordForm key="forgot" />}
            {mode === "reset" && <ResetPasswordForm key="reset" />}
          </ParallaxLayer>
        </div>
      </section>
    </div>
  );
}
