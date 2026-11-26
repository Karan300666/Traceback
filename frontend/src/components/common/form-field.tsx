import type { ComponentProps, ReactNode } from "react";

import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";

interface FormFieldProps extends ComponentProps<typeof Input> {
    label: string;
    hint?: string;
    error?: string;
    endAdornment?: ReactNode;
}

export function FormField({ label, hint, error, id, name, endAdornment, className, ...props }: FormFieldProps) {
    const fieldId = id ?? name;
    const messageId = error ? `${fieldId}-error` : hint ? `${fieldId}-hint` : undefined;

    return (
        <div className="grid gap-2">
            <Label htmlFor={fieldId}>{label}</Label>
            <div className="relative">
                <Input
                    id={fieldId}
                    name={name}
                    aria-invalid={error ? true : undefined}
                    aria-describedby={messageId}
                    className={cn(endAdornment && "pr-12", className)}
                    {...props}
                />
                {endAdornment && <div className="absolute inset-y-0 right-1 flex items-center">{endAdornment}</div>}
            </div>
            {error ? (
                <p id={messageId} className="text-xs text-destructive">
                    {error}
                </p>
            ) : hint ? (
                <p id={messageId} className="text-xs text-muted-foreground">
                    {hint}
                </p>
            ) : null}
        </div>
    );
}