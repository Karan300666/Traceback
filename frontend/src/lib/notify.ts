import { toast } from "sonner";

export const notify = {
    success: (message: string) => toast.success(message),
    error: (message: string, description?: string) => toast.error(message, { description }),
    rateLimited: (retryAfterSeconds: number) =>
        toast.warning("You are asking too quickly", {
            description: `Try again in ${retryAfterSeconds} second${retryAfterSeconds === 1 ? "" : "s"}.`,
        }),
};