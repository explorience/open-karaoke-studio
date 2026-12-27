import React from "react";
import { cn } from "@/lib/utils";

/** One of the Live page's three parts. On a laptop each scrolls on its own. */
export const LiveSection: React.FC<{
  title: string;
  children: React.ReactNode;
  className?: string;
}> = ({ title, children, className }) => (
  <section
    aria-label={title}
    className={cn(
      "flex min-h-0 min-w-0 flex-col gap-4 rounded-lg border border-border/40 bg-card p-4 text-card-foreground xl:overflow-y-auto [&>*]:shrink-0",
      className,
    )}
  >
    <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
      {title}
    </h2>
    {children}
  </section>
);
