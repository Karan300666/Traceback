"use client";

import { motion } from "motion/react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { Logo } from "@/components/brand/logo";
import { RollText } from "@/components/home/roll-text";
import { ModeToggle } from "@/components/mode-toggle";
import { Magnetic } from "@/components/motion/magnetic";
import { Button } from "@/components/ui/button";
import { useScrollTo } from "@/hooks/use-scroll-to";
import { cn } from "@/lib/utils";

export function SiteHeader() {
  const [hidden, setHidden] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const lastY = useRef(0);
  const scrollTo = useScrollTo();

  useEffect(() => {
    const onScroll = () => {
      const y = window.scrollY;
      setScrolled(y > 24);
      setHidden(y > lastY.current && y > 240);
      lastY.current = y;
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <motion.header
      initial={{ y: -80, opacity: 0 }}
      animate={{ y: hidden ? "-110%" : 0, opacity: 1 }}
      transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
      className={cn(
        "fixed inset-x-0 top-0 z-50 border-b transition-[background-color,border-color] duration-300",
        scrolled ? "border-border/60 bg-background/75 backdrop-blur-md" : "border-transparent",
      )}
    >
      <div className="mx-auto flex h-16 max-w-7xl items-center gap-8 px-6">
        <Link href="/" aria-label="Traceback home">
          <Logo />
        </Link>
        <nav className="hidden md:block">
          <button
            type="button"
            onClick={() => scrollTo("#how")}
            className="group text-sm text-muted-foreground transition-colors hover:text-foreground"
          >
            <RollText>How it works</RollText>
          </button>
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <ModeToggle />
          <Button render={<Link href="/login" />} nativeButton={false} variant="ghost" className="hidden sm:inline-flex group">
            <RollText>Log in</RollText>
          </Button>
          <Magnetic>
            <Button render={<Link href="/signup" />} nativeButton={false} className="rounded-full px-5 group">
              <RollText>Get started</RollText>
            </Button>
          </Magnetic>
        </div>
      </div>
    </motion.header>
  );
}