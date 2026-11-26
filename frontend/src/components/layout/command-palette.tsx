"use client";

import {
  Laptop,
  LogOut,
  MessageSquare,
  Moon,
  Plus,
  Search,
  Sun,
  Shield,
  Plug
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  useSyncExternalStore,
  useTransition,
  type ReactNode,
} from "react";

import { Button } from "@/components/ui/button";
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
} from "@/components/ui/command";
import { mockConversations } from "@/lib/mock-data";
import { notify } from "@/lib/notify";
import { logout } from "@/lib/actions/auth";

interface PaletteContextValue {
  open: boolean;
  setOpen: (open: boolean) => void;
}

const PaletteContext = createContext<PaletteContextValue | null>(null);

function usePalette(): PaletteContextValue {
  const context = useContext(PaletteContext);
  if (!context)
    throw new Error("usePalette must be used inside CommandPaletteProvider");
  return context;
}

const subscribe = () => () => {};
const getIsMac = () => /Mac|iPhone|iPad/i.test(navigator.userAgent);

export function CommandPaletteProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const router = useRouter();
  const { setTheme } = useTheme();
  const [, startLogout] = useTransition();

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() === "k" && (event.metaKey || event.ctrlKey)) {
        event.preventDefault();
        setOpen((value) => !value);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const run = (action: () => void) => {
    setOpen(false);
    action();
  };
  const value = useMemo(() => ({ open, setOpen }), [open]);

  return (
    <PaletteContext.Provider value={value}>
      {children}
      <CommandDialog
        open={open}
        onOpenChange={setOpen}
        title="Command palette"
        description="Search for a command to run"
      >
        <CommandInput placeholder="Type a command or search" />
        <CommandList>
          <CommandEmpty>No results found.</CommandEmpty>

          <CommandGroup heading="Navigate">
            <CommandItem onSelect={() => run(() => router.push("/chat"))}>
              <Plus />
              New chat
            </CommandItem>
            {mockConversations.map((conversation) => (
              <CommandItem
                key={conversation.id}
                value={`conversation ${conversation.summary ?? "new chat"} ${conversation.id}`}
                onSelect={() => run(() => router.push("/chat"))}
              >
                <MessageSquare />
                <span className="truncate">
                  {conversation.summary ?? "New chat"}
                </span>
              </CommandItem>
            ))}
          </CommandGroup>

          <CommandSeparator />
          <CommandGroup heading="Theme">
            <CommandItem onSelect={() => run(() => setTheme("light"))}>
              <Sun />
              Light
            </CommandItem>
            <CommandItem onSelect={() => run(() => setTheme("dark"))}>
              <Moon />
              Dark
            </CommandItem>
            <CommandItem onSelect={() => run(() => setTheme("system"))}>
              <Laptop />
              System
            </CommandItem>
          </CommandGroup>

          <CommandSeparator />
          <CommandGroup heading="Account">
            <CommandItem
              onSelect={() =>
                run(() =>
                  startLogout(async () => {
                    await logout();
                  }),
                )
              }
            >
              <LogOut />
              Log out
            </CommandItem>
            <CommandItem
              onSelect={() => run(() => router.push("/settings/security"))}
            >
              <Shield />
              Security settings
            </CommandItem>
            <CommandItem onSelect={() => run(() => router.push("/settings/connections"))}>
  <Plug />
  Connections
</CommandItem>
          </CommandGroup>

          {process.env.NODE_ENV === "development" && (
            <>
              <CommandSeparator />
              <CommandGroup heading="Developer">
                <CommandItem onSelect={() => run(() => notify.rateLimited(12))}>
                  Show rate-limit toast
                </CommandItem>
                <CommandItem
                  onSelect={() =>
                    run(() =>
                      notify.error(
                        "Something went wrong",
                        "This is a sample error toast.",
                      ),
                    )
                  }
                >
                  Show error toast
                </CommandItem>
              </CommandGroup>
            </>
          )}
        </CommandList>
      </CommandDialog>
    </PaletteContext.Provider>
  );
}

export function CommandPaletteTrigger() {
  const { setOpen } = usePalette();
  const isMac = useSyncExternalStore(subscribe, getIsMac, () => false);

  return (
    <Button
      variant="outline"
      size="sm"
      className="gap-2 text-muted-foreground"
      onClick={() => setOpen(true)}
    >
      <Search className="size-4" />
      <span className="hidden sm:inline">Search</span>
      <kbd className="pointer-events-none hidden rounded border bg-muted px-1.5 font-mono text-[0.65rem] sm:inline">
        {isMac ? "⌘K" : "Ctrl K"}
      </kbd>
    </Button>
  );
}
