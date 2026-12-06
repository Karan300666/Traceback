"use client";

import { AnimatePresence } from "motion/react";
import Link from "next/link";
import { useRef, useState, useTransition, type FormEvent } from "react";

import { FormAlert } from "@/components/auth/form-alert";
import { PasswordField } from "@/components/auth/password-field";
import { SignupSuccess } from "@/components/auth/signup-success";
import { authInputClass, authLinkClass } from "@/components/auth/styles";
import { SubmitButton } from "@/components/auth/submit-button";
import { FormField } from "@/components/common/form-field";
import { FadePanel } from "@/components/motion/fade-panel";
import { Stagger, StaggerItem } from "@/components/motion/stagger";
import { signup } from "@/lib/actions/auth";
import { formatRetryAfter } from "@/lib/format";
import { MESSAGES, failureMessage } from "@/lib/messages";
import {
  hasErrors,
  PASSWORD_MIN,
  validateSignup,
  type FieldErrors,
  type SignupField,
  type SignupInput,
} from "@/lib/validation/auth";

const FIELD_ORDER: SignupField[] = ["name", "email", "password"];
import { AuthDivider, GoogleButton } from "@/components/auth/google-button";
import { PRIVACY_PATH, TERMS_PATH } from "@/lib/legal";

export function SignupForm() {
  const formRef = useRef<HTMLFormElement>(null);
  const [pending, startTransition] = useTransition();
  const [errors, setErrors] = useState<FieldErrors<SignupField>>({});
  const [alert, setAlert] = useState<string | null>(null);
  const [done, setDone] = useState<{ email: string; emailSent: boolean } | null>(null);

  function focusFirstError(fieldErrors: FieldErrors<SignupField>) {
    const first = FIELD_ORDER.find((field) => fieldErrors[field]);
    if (!first) return;
    (formRef.current?.elements.namedItem(first) as HTMLElement | null)?.focus();
  }

  function clearError(field: SignupField) {
    return () => setErrors((previous) => (previous[field] ? { ...previous, [field]: undefined } : previous));
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const input: SignupInput = {
      name: String(data.get("name") ?? ""),
      email: String(data.get("email") ?? ""),
      password: String(data.get("password") ?? ""),
    };

    const clientErrors = validateSignup(input);
    setAlert(null);
    setErrors(clientErrors);
    if (hasErrors(clientErrors)) {
      focusFirstError(clientErrors);
      return;
    }

    startTransition(async () => {
      try {
        const result = await signup(input);
        if (result.ok) {
          setDone({ email: input.email.trim(), emailSent: result.emailSent });
        } else if (result.reason === "invalid") {
          setErrors(result.fieldErrors);
          focusFirstError(result.fieldErrors);
        } else {
          setAlert(failureMessage(result));
        }
      } catch {
        setAlert(MESSAGES.unreachable);
      }
    });
  }

  return (
    <FadePanel>
      <AnimatePresence mode="wait">
        {done ? (
          <FadePanel key="success">
            <SignupSuccess email={done.email} emailSent={done.emailSent} onReset={() => setDone(null)} />
          </FadePanel>
        ) : (
          <FadePanel key="form">
            <Stagger className="space-y-8">
              <StaggerItem className="space-y-2">
                <h1 className="text-4xl font-semibold">Create your account</h1>
                <p className="text-muted-foreground">We will email you a link to verify your address.</p>
              </StaggerItem>
                            <StaggerItem>
                <GoogleButton label="Sign up with Google" />
              </StaggerItem>
              <AuthDivider />

              <form ref={formRef} onSubmit={onSubmit} noValidate className="space-y-5">
                <FormAlert variant="error" message={alert} />
                <StaggerItem>
                  <FormField
                    label="Name"
                    name="name"
                    autoComplete="name"
                    required
                    maxLength={200}
                    disabled={pending}
                    error={errors.name}
                    onChange={clearError("name")}
                    className={authInputClass}
                  />
                </StaggerItem>
                <StaggerItem>
                  <FormField
                    label="Email"
                    name="email"
                    type="email"
                    autoComplete="email"
                    required
                    disabled={pending}
                    error={errors.email}
                    onChange={clearError("email")}
                    className={authInputClass}
                  />
                </StaggerItem>
                <StaggerItem>
                  <PasswordField
                    label="Password"
                    name="password"
                    autoComplete="new-password"
                    required
                    disabled={pending}
                    hint={`At least ${PASSWORD_MIN} characters.`}
                    error={errors.password}
                    onChange={clearError("password")}
                    className={authInputClass}
                  />
                </StaggerItem>
                <StaggerItem>
                  <SubmitButton pending={pending}>Create account</SubmitButton>
                  <p className="mt-3 text-center text-xs text-muted-foreground">
                    By creating an account you agree to the{" "}
                    <Link href={TERMS_PATH} className={authLinkClass}>
                      Terms
                    </Link>{" "}
                    and the{" "}
                    <Link href={PRIVACY_PATH} className={authLinkClass}>
                      Privacy Policy
                    </Link>
                    .
                  </p>
                </StaggerItem>
              </form>

              <StaggerItem>
                <p className="text-center text-sm text-muted-foreground">
                  Already have an account?&nbsp;
                  <Link href="/login" className={authLinkClass}>
                    Log in
                  </Link>
                </p>
              </StaggerItem>
            </Stagger>
          </FadePanel>
        )}
      </AnimatePresence>
    </FadePanel>
  );
}