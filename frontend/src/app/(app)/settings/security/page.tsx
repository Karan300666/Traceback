import { Check, Minus } from "lucide-react";
import type { Metadata } from "next";

import { ChangePasswordCard } from "@/components/settings/chnage-password-card";
import { DeleteAccountCard } from "@/components/settings/delete-account-card";
import { SetPasswordCard } from "@/components/settings/set-password-card";
import { SignOutEverywhereCard } from "@/components/settings/sign-out-everywhere";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getCurrentUser } from "@/lib/server/user";

export const metadata: Metadata = { title: "Security" };

function Method({ label, enabled }: { label: string; enabled: boolean }) {
  return (
    <li className="flex items-center justify-between rounded-xl border px-4 py-3 text-sm">
      <span>{label}</span>
      <span className="inline-flex items-center gap-1.5 text-muted-foreground">
        {enabled ? <Check className="size-4 text-brand" /> : <Minus className="size-4" />}
        {enabled ? "On" : "Not set up"}
      </span>
    </li>
  );
}

export default async function SecurityPage() {
  const current = await getCurrentUser();
  const user = current.status === "ok" ? current.user : null;

  return (
   
      <div className="space-y-6">
        <div className="space-y-1">
          <h1 className="text-3xl font-semibold">Security</h1>
          <p className="text-muted-foreground">Manage how you sign in and where you are signed in.</p>
        </div>

        {user ? (
          <>
            <Card>
              <CardHeader>
                <CardTitle>Sign-in methods</CardTitle>
              </CardHeader>
              <CardContent>
                <ul className="space-y-2">
                  <Method label="Password" enabled={user.has_password} />
                  <Method label="Google" enabled={user.google_linked} />
                  <Method label="Email code" enabled />
                </ul>
              </CardContent>
            </Card>
            {user.has_password ? <ChangePasswordCard /> : <SetPasswordCard />}
          </>
        ) : (
          <p className="text-sm text-muted-foreground">Your account details could not be loaded right now.</p>
        )}

        <SignOutEverywhereCard />

        {user ? <DeleteAccountCard email={user.email} hasPassword={user.has_password} /> : null}
      </div>
    
  );
}