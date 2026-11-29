"use client";

import { ChevronsUpDown, LogOut, PanelLeftClose, Plug, Plus, Shield } from "lucide-react";
import Link from "next/link";
import { useTransition, type MouseEvent } from "react";

import { Logo } from "@/components/brand/logo";
import { ConversationList } from "@/components/conversations/conversation-list";
import { useSidebarPeek } from "@/components/layout/sidebar-peek";
import { SidebarResizer } from "@/components/layout/sidebar-resizer";

import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  useSidebar,
} from "@/components/ui/sidebar";
import { logout } from "@/lib/actions/auth";

export function AppSidebar({
  user,
  width,
}: {
  user: { name: string; email: string };
  /** Initial desktop width in px (from the sidebar_width cookie). */
  width: number;
}) {
  const [loggingOut, startLogout] = useTransition();
  const { peeking, enter, leave } = useSidebarPeek();
  const { isMobile, setOpenMobile } = useSidebar();

  // Phones: the panel slides over the page, so close it once a link is chosen (new chat, a
  // conversation, a settings page); otherwise it keeps covering the page that just opened.
  const closeOnPhoneNavigation = (event: MouseEvent) => {
    if (isMobile && (event.target as HTMLElement).closest("a[href]")) setOpenMobile(false);
  };
  const closeOnPhone = () => {
    if (isMobile) setOpenMobile(false);
  };
  const initials =
    user.name
      .split(" ")
      .map((part) => part[0])
      .join("")
      .slice(0, 2)
      .toUpperCase() || "?";
  return (
    <Sidebar
      // Desktop only: on phones the sidebar is a slide-over sheet, which takes no such props.
      {...(isMobile ? {} : { "data-peek": peeking ? "true" : undefined, onPointerEnter: enter, onPointerLeave: leave })}
    >
      <SidebarHeader onClick={closeOnPhoneNavigation}>
        {/* Desktop: room on the left for the fixed panel button (PanelToggle). */}
        <div className="flex h-10 items-center gap-1 px-1 md:px-2 md:pl-11">
          {/* Phones only: the slide-over panel's close button, left of the logo like the
              desktop PanelToggle. */}
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Close sidebar"
            title="Close sidebar"
            className="md:hidden"
            onClick={closeOnPhone}
          >
            <PanelLeftClose />
          </Button>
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

      {/* Scrolls on its own between the fixed header and account footer; slim scrollbar on hover. */}
      <SidebarContent className="sidebar-scroll" onClick={closeOnPhoneNavigation}>
        <ConversationList />
      </SidebarContent>

      <SidebarFooter>
        <SidebarMenu>
          <SidebarMenuItem>
            <DropdownMenu>
              {/* Opens on hover (desktop); click, tap and keyboard still work. */}
              <DropdownMenuTrigger
                openOnHover
                delay={60}
                closeDelay={220}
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
                className="w-(--anchor-width) min-w-60"
              >
                <DropdownMenuItem
                  render={<Link href="/settings/security" />}
                  nativeButton={false}
                  onClick={closeOnPhone}
                >
                  <Shield />
                  Security
                </DropdownMenuItem>
                <DropdownMenuItem
                  render={<Link href="/settings/connections" />}
                  nativeButton={false}
                  onClick={closeOnPhone}
                >
                  <Plug />
                  Connections
                </DropdownMenuItem>
                <DropdownMenuSeparator />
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
      <SidebarResizer initialWidth={width} />
    </Sidebar>
  );
}
