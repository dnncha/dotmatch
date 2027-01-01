"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";

type ScrollableCodeProps = {
  as?: "pre" | "code";
  label: string;
  className?: string;
  copyable?: boolean;
  children: ReactNode;
};

async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    try {
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand("copy");
      area.remove();
      return ok;
    } catch {
      return false;
    }
  }
}

export function ScrollableCode({
  as = "pre",
  label,
  className,
  copyable = true,
  children,
}: ScrollableCodeProps) {
  const preRef = useRef<HTMLPreElement>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");

  useEffect(
    () => () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    },
    [],
  );

  if (as === "code") {
    return (
      <code
        tabIndex={0}
        role="region"
        aria-label={label}
        className={className}
      >
        {children}
      </code>
    );
  }

  async function handleCopy() {
    const text = preRef.current?.innerText?.trim() ?? "";
    if (!text) return;
    const ok = await copyText(text);
    setState(ok ? "copied" : "failed");
    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => setState("idle"), 2200);
  }

  if (!copyable) {
    return (
      <pre
        ref={preRef}
        tabIndex={0}
        role="region"
        aria-label={label}
        className={className}
      >
        {children}
      </pre>
    );
  }

  return (
    <div className="code-block">
      <button
        type="button"
        className="code-copy"
        onClick={handleCopy}
        aria-label={`Copy ${label}`}
      >
        {state === "copied" ? "Copied" : state === "failed" ? "Copy failed" : "Copy"}
      </button>
      <pre
        ref={preRef}
        tabIndex={0}
        role="region"
        aria-label={label}
        className={className}
      >
        {children}
      </pre>
      <span className="code-copy-status" aria-live="polite" aria-atomic="true">
        {state === "copied"
          ? `${label} copied.`
          : state === "failed"
            ? "Select the command to copy it manually."
            : ""}
      </span>
    </div>
  );
}
