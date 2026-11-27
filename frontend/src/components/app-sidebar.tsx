"use client";

import { ChevronsUpDown, LogOut, Plug, Plus, Shield } from "lucide-react";
import Link from "next/link";
import { useTransition } from "react";

import { Logo } from "@/components/brand/logo";
import { ConversationList } from "@/components/conversations/conversation-list";

import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
} from "@/components/ui/sidebar";
import { logout } from "@/lib/actions/auth";

export function AppSidebar({
  user,
}: {
  user: { name: string; email: string };
}) {
  const [loggingOut, startLogout] = useTransition();
  const initials =
    user.name
      .split(" ")
      .map((part) => part[0])
      .join("")
      .slice(0, 2)
      .toUpperCase() || "?";
  return (
    <Sidebar>
      <SidebarHeader>
        <div className="px-2 py-1">
          <Logo />
        </div>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton render={<Link href="/chat" />}>
              <Plus />
              <span>New chat</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>

      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupLabel>Conversations</SidebarGroupLabel>
          <SidebarGroupContent>
            <ConversationList />
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>

      <SidebarFooter>
        <SidebarMenu>
          <SidebarMenuItem>
            <DropdownMenu>
              <DropdownMenuTrigger
                render={
                  <SidebarMenuButton size="lg">
                    <Avatar className="size-8 rounded-lg">
                      <AvatarFallback className="rounded-lg">
                        {initials}
                      </AvatarFallback>
                    </Avatar>
                    <div className="grid flex-1 text-left text-sm leading-tight">
                      <span className="truncate font-medium">{user.name}</span>
                      <span className="truncate text-xs text-muted-foreground">
                        {user.email}
                      </span>
                    </div>
                    <ChevronsUpDown className="ml-auto size-4" />
                  </SidebarMenuButton>
                }
              />
              <DropdownMenuContent
                side="top"
                align="start"
                className="min-w-56"
              >
                <DropdownMenuItem
                  render={<Link href="/settings/security" />}
                  nativeButton={false}
                >
                  <Shield />
                  Security
                </DropdownMenuItem>
                <DropdownMenuItem
                  render={<Link href="/settings/connections" />}
                  nativeButton={false}
                >
                  <Plug />
                  Connections
                </DropdownMenuItem>
                <DropdownMenuItem
                  disabled={loggingOut}
                  onClick={() => {
                    startLogout(async () => {
                      await logout();
                    });
                  }}
                >
                  <LogOut />
                  {loggingOut ? "Logging out" : "Log out"}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  );
}
