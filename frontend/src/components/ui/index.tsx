"use client";

import React, { useEffect } from "react";
import { clsx } from "clsx";
import { twMerge } from "tailwind-merge";
import { Loader2, Lock, X } from "lucide-react";

export function cn(...inputs: (string | undefined | null | false)[]) {
  return twMerge(clsx(inputs));
}

export function Card({
  className,
  children,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "rounded-2xl border border-[#e5ece8] bg-white shadow-[0_1px_2px_rgba(15,61,46,0.03)] transition-shadow hover:shadow-[0_4px_16px_rgba(15,61,46,0.05)]",
        className
      )}
      {...props}
    >
      {children}
    </div>
  );
}

export function Button({
  className,
  variant = "primary",
  size = "md",
  loading = false,
  disabled,
  children,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger" | "emerald";
  size?: "sm" | "md" | "lg";
  loading?: boolean;
}) {
  const variants = {
    primary: "bg-[#0f3d2e] text-white hover:bg-[#0a2a20] shadow-sm",
    emerald: "bg-[#10b981] text-white hover:bg-[#059669] shadow-sm",
    secondary: "bg-white text-[#18221e] border border-[#dce6e0] hover:bg-[#f4f8f6]",
    ghost: "bg-transparent text-[#4b5d56] hover:bg-[#f0f5f2] hover:text-[#0f3d2e]",
    danger: "bg-red-50 text-red-700 border border-red-200 hover:bg-red-100",
  };
  const sizes = {
    sm: "h-8 px-3 text-xs rounded-lg gap-1.5",
    md: "h-10 px-4 text-sm rounded-xl gap-2",
    lg: "h-11 px-5 text-sm rounded-xl gap-2",
  };
  return (
    <button
      disabled={disabled || loading}
      className={cn(
        "inline-flex items-center justify-center font-medium transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#10b981] focus-visible:ring-offset-1",
        variants[variant],
        sizes[size],
        className
      )}
      {...props}
    >
      {loading && <Loader2 className="size-4 animate-spin" />}
      {children}
    </button>
  );
}

export function Badge({
  children,
  variant = "neutral",
  className,
}: {
  children: React.ReactNode;
  variant?: "neutral" | "forest" | "emerald" | "amber" | "red" | "blue";
  className?: string;
}) {
  const styles = {
    neutral: "bg-[#f1f5f3] text-[#4b5d56] border-[#e2eae5]",
    forest: "bg-[#0f3d2e]/10 text-[#0f3d2e] border-[#0f3d2e]/15",
    emerald: "bg-[#ecfdf5] text-[#047857] border-[#a7f3d0]",
    amber: "bg-amber-50 text-amber-800 border-amber-200",
    red: "bg-red-50 text-red-700 border-red-200",
    blue: "bg-sky-50 text-sky-800 border-sky-200",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium",
        styles[variant],
        className
      )}
    >
      {children}
    </span>
  );
}

export function Input({
  className,
  ...props
}: React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "h-10 w-full rounded-xl border border-[#dce6e0] bg-white px-3 text-sm text-[#18221e] placeholder:text-[#8ea098] focus:border-[#10b981] focus:outline-none focus:ring-2 focus:ring-[#10b981]/15 transition",
        className
      )}
      {...props}
    />
  );
}

export function Select({
  className,
  children,
  ...props
}: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cn(
        "h-10 rounded-xl border border-[#dce6e0] bg-white px-3 text-sm text-[#18221e] focus:border-[#10b981] focus:outline-none focus:ring-2 focus:ring-[#10b981]/15 transition cursor-pointer",
        className
      )}
      {...props}
    >
      {children}
    </select>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return (
    <div className={cn("animate-pulse rounded-xl bg-[#eaf0ec]", className)} />
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
  locked = false,
}: {
  icon?: React.ReactNode;
  title: string;
  description: string;
  action?: React.ReactNode;
  locked?: boolean;
}) {
  return (
    <Card className="flex flex-col items-center justify-center p-12 text-center border-dashed">
      <div className="mb-4 flex size-12 items-center justify-center rounded-2xl bg-[#f0f6f3] text-[#0f3d2e]">
        {locked ? <Lock className="size-5" /> : icon}
      </div>
      <h3 className="text-base font-semibold text-[#18221e]">{title}</h3>
      <p className="mt-1.5 max-w-md text-sm text-[#5f6f68]">{description}</p>
      {action && <div className="mt-5">{action}</div>}
    </Card>
  );
}

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  children,
  maxWidth = "max-w-3xl",
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  children: React.ReactNode;
  maxWidth?: string;
}) {
  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/35 p-4 backdrop-blur-[2px]"
      onClick={onClose}
    >
      <div
        className={cn(
          "max-h-[88vh] w-full overflow-hidden rounded-2xl border border-[#e5ece8] bg-white shadow-2xl flex flex-col",
          maxWidth
        )}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4 border-b border-[#eef3f0] px-6 py-4">
          <div>
            <h3 className="text-base font-semibold text-[#18221e]">{title}</h3>
            {subtitle && <p className="mt-0.5 text-xs text-[#5f6f68]">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close dialog"
            className="rounded-lg p-1.5 text-[#5f6f68] hover:bg-[#f2f6f4] hover:text-[#18221e] cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#10b981]"
          >
            <X className="size-4" />
          </button>
        </div>
        <div className="overflow-y-auto p-6">{children}</div>
      </div>
    </div>
  );
}
