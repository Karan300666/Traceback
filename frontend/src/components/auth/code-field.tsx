"use client";

import type { ChangeEvent, ComponentProps } from "react";

import { authInputClass } from "@/components/auth/styles";
import { FormField } from "@/components/common/form-field";
import { cn } from "@/lib/utils";

type CodeFieldProps = Omit<ComponentProps<typeof FormField>, "type" | "inputMode" | "maxLength">;

export function CodeField({ className, onChange, ...props }: CodeFieldProps) {
  function handleChange(event: ChangeEvent<HTMLInputElement>) {
    event.currentTarget.value = event.currentTarget.value.replace(/\D/g, "").slice(0, 6);
    onChange?.(event);
  }

  return (
    <FormField
      {...props}
      type="text"
      inputMode="numeric"
      autoComplete="one-time-code"
      maxLength={6}
      placeholder="000000"
      onChange={handleChange}
      className={cn(authInputClass, "text-center font-heading text-2xl tracking-[0.5em]", className)}
    />
  );
}