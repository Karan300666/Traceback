import { APP_NAME } from "@/lib/config";
import { cn } from "@/lib/utils";

interface LogoProps {
    withWordmark?: boolean;
    className?: string;
    markClassName?: string;
}

export function Logo({ withWordmark = true, className, markClassName }: LogoProps) {
    return (
        <span className={cn("inline-flex items-center gap-2.5 font-heading font-semibold tracking-tight", className)}>
            <svg
                viewBox="0 0 24 24"
                className={cn("size-6 text-foreground", markClassName)}
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                aria-hidden="true"
            >
                <circle cx="12" cy="12" r="2.6" className="fill-brand stroke-brand" />
                <circle cx="12" cy="4.5" r="1.6" />
                <circle cx="5.5" cy="16.5" r="1.6" />
                <circle cx="18.5" cy="16.5" r="1.6" />
                <path d="M12 6.1v3.5M6.9 15.6l3.1-2.1M17.1 15.6l-3.1-2.1" />
            </svg>
            {withWordmark && <span>{APP_NAME}</span>}
        </span>
    );
}