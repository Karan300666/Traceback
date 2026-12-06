"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { ForgotPasswordForm } from "@/components/auth/forgot-password-form";
import { LoginForm } from "@/components/auth/login-form";
import { ResetPasswordForm } from "@/components/auth/reset-password-form";
import { SignupForm } from "@/components/auth/signup-form";
import { VerifyEmailFlow } from "@/components/auth/verify-email-flow";
import { Logo } from "@/components/brand/logo";
import { ModeToggle } from "@/components/mode-toggle";
import { PRIVACY_PATH, TERMS_PATH } from "@/lib/legal";

type Mode = "login" | "signup" | "verify" | "forgot" | "reset";

/** One editorial headline per page: [before, accent word, after] and a supporting line. */
const COPY: Record<Mode, { headline: [string, string, string]; line: string }> = {
  login: {
    headline: ["Answers you can ", "trace", "."],
    line: "Ask about your work. Every answer links back to the email, page or ticket it came from.",
  },
  signup: {
    headline: ["Your work, ", "one question", " away."],
    line: "Connect Gmail, Notion and Jira. Traceback reads them and cites its sources.",
  },
  verify: {
    headline: ["One last ", "step", "."],
    line: "Confirm your email address to start asking.",
  },
  forgot: {
    headline: ["It happens to ", "everyone", "."],
    line: "Tell us your email and we will send you a link to choose a new password.",
  },
  reset: {
    headline: ["A fresh ", "start", "."],
    line: "Choose a new password. Long and unique is best.",
  },
};

function modeFor(pathname: string): Mode {
  if (pathname.startsWith("/signup")) return "signup";
  if (pathname.startsWith("/verify-email")) return "verify";
  if (pathname.startsWith("/forgot-password")) return "forgot";
  if (pathname.startsWith("/reset-password")) return "reset";
  return "login";
}

/** Hand-drawn underline under the accent word. */
function Underline() {
  return (
    <svg
      viewBox="0 0 200 12"
      preserveAspectRatio="none"
      aria-hidden="true"
      className="auth-underline absolute -bottom-2 left-0 h-3 w-full text-brand"
    >
      <path d="M2 8.5C40 3.5 90 2.5 198 6.5" fill="none" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" />
    </svg>
  );
}

export function AuthShell() {
  const mode = modeFor(usePathname() ?? "");
  const { headline, line } = COPY[mode];

  return (
    <div className="auth-backdrop relative isolate flex min-h-svh flex-col">
      {/* Editorial frame: hairlines around the centre column. */}
      <div aria-hidden="true" className="pointer-events-none absolute inset-y-0 left-1/2 -z-10 hidden w-full max-w-5xl -translate-x-1/2 border-x border-foreground/[0.06] md:block" />

      <header className="flex items-center justify-between border-b border-foreground/[0.06] px-5 py-4 sm:px-8">
        <Link href="/" aria-label="Traceback home" className="rounded-md focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
          <Logo />
        </Link>
        <ModeToggle />
      </header>

      <main className="flex flex-1 flex-col items-center justify-center px-4 py-10 sm:py-14">
        <div key={mode} className="auth-enter mb-8 max-w-xl text-center sm:mb-10">
          <p className="font-heading text-[2.15rem] leading-[1.08] font-semibold tracking-tight text-balance sm:text-5xl">
            {headline[0]}
            <span className="relative inline-block whitespace-nowrap text-brand">
              {headline[1]}
              <Underline />
            </span>
            {headline[2]}
          </p>
          <p className="mx-auto mt-4 max-w-md text-[0.95rem] text-pretty text-muted-foreground sm:text-base">{line}</p>
        </div>

        {/* The forms keep their own heading, scaled down to sit under the page headline. */}
        <div className="auth-card-enter w-full max-w-[27rem] rounded-2xl border border-foreground/[0.08] bg-card/85 p-6 shadow-[0_1px_0_0_rgb(255_255_255/0.6)_inset,0_24px_60px_-28px_rgb(24_24_27/0.35)] backdrop-blur-sm sm:p-8 dark:shadow-[0_24px_60px_-28px_rgb(0_0_0/0.8)] [&_h1]:text-2xl [&_h1]:tracking-tight">
          {mode === "login" && <LoginForm key="login" />}
          {mode === "signup" && <SignupForm key="signup" />}
          {mode === "verify" && <VerifyEmailFlow key="verify" />}
          {mode === "forgot" && <ForgotPasswordForm key="forgot" />}
          {mode === "reset" && <ResetPasswordForm key="reset" />}
        </div>
      </main>

      <footer className="border-t border-foreground/[0.06] px-5 py-4 text-center text-xs text-muted-foreground sm:px-8">
        Read-only access to your tools <span aria-hidden="true">·</span> Every answer links to its source
        <span className="mt-2 flex justify-center gap-4 sm:mt-0 sm:ml-4 sm:inline-flex">
          <Link href={PRIVACY_PATH} className="underline-offset-4 hover:text-foreground hover:underline">
            Privacy Policy
          </Link>
          <Link href={TERMS_PATH} className="underline-offset-4 hover:text-foreground hover:underline">
            Terms of Service
          </Link>
        </span>
      </footer>
    </div>
  );
}
