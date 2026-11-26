"use client";

import { Eye, EyeOff } from "lucide-react";
import { useState, type ComponentProps } from "react";

import { FormField } from "@/components/common/form-field";
import { Button } from "@/components/ui/button";

type PasswordFieldProps = Omit<ComponentProps<typeof FormField>, "type" | "endAdornment">;

export function PasswordField(props: PasswordFieldProps) {
    const [visible, setVisible] = useState(false);
    return (
        <FormField
            {...props}
            type={visible ? "text" : "password"}
            endAdornment={
                <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="size-9 text-muted-foreground hover:text-foreground"
                    aria-label={visible ? "Hide password" : "Show password"}
                    aria-pressed={visible}
                    onClick={() => setVisible((value) => !value)}
                >
                    {visible ? <EyeOff /> : <Eye />}
                </Button>
            }
        />
    );
}