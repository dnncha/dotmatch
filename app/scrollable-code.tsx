import type { ReactNode } from "react";

type ScrollableCodeProps = {
  as?: "pre" | "code";
  label: string;
  className?: string;
  children: ReactNode;
};

export function ScrollableCode({
  as = "pre",
  label,
  className,
  children,
}: ScrollableCodeProps) {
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

  return (
    <pre
      tabIndex={0}
      role="region"
      aria-label={label}
      className={className}
    >
      {children}
    </pre>
  );
}
