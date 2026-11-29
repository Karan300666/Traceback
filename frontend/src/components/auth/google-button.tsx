import { Button } from "@/components/ui/button";

export function GoogleButton({ next, label = "Continue with Google" }: { next?: string | null; label?: string }) {
  const href = next ? `/auth/google?next=${encodeURIComponent(next)}` : "/auth/google";
  return (
    // The whole button is the link (a link nested inside a <button> only works on its text, if at all).
    <Button
      variant="outline"
      className="h-12 w-full rounded-xl text-base"
      nativeButton={false}
      render={<a href={href} />}
    >
      {label}
    </Button>
  );
}

export function AuthDivider() {
  return (
    <div className="flex items-center gap-3 text-xs text-muted-foreground" aria-hidden="true">
      <span className="h-px flex-1 bg-border" />
      or
      <span className="h-px flex-1 bg-border" />
    </div>
  );
}