"use client";

import { usePathname } from "next/navigation";
import { useEffect, useRef, type FocusEvent } from "react";
import { basePath } from "./site-metadata";

type NavigationProps = {
  links: readonly (readonly [label: string, href: string])[];
  docsUrl: string;
  repoUrl: string;
};

function normalizePath(value: string): string {
  const withoutBase =
    basePath && value.startsWith(basePath)
      ? value.slice(basePath.length) || "/"
      : value;
  const clean = withoutBase.replace(/\/+$/, "");
  return clean || "/";
}

function isCurrentRoute(pathname: string | null, href: string): boolean {
  if (!pathname) return false;
  return normalizePath(pathname) === normalizePath(href);
}

export function DesktopNavigation({ links, docsUrl, repoUrl }: NavigationProps) {
  const pathname = usePathname();
  return (
    <nav className="desktop-nav" aria-label="Primary navigation">
      {links.map(([label, href]) => (
        <a
          key={href}
          href={href}
          aria-current={isCurrentRoute(pathname, href) ? "page" : undefined}
        >
          {label}
        </a>
      ))}
      <a href={docsUrl}>
        Docs <span className="external-cue" aria-hidden="true">↗</span>
      </a>
      <a href={repoUrl}>
        GitHub <span className="external-cue" aria-hidden="true">↗</span>
      </a>
    </nav>
  );
}

export function MobileNavigation({ links, docsUrl, repoUrl }: NavigationProps) {
  const pathname = usePathname();
  const detailsRef = useRef<HTMLDetailsElement>(null);
  const summaryRef = useRef<HTMLElement>(null);

  function closeMenu() {
    detailsRef.current?.removeAttribute("open");
  }

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && detailsRef.current?.open) {
        event.preventDefault();
        closeMenu();
        summaryRef.current?.focus();
      }
    }

    function handlePointerDown(event: PointerEvent) {
      if (
        detailsRef.current?.open &&
        !detailsRef.current.contains(event.target as Node | null)
      ) {
        closeMenu();
      }
    }

    document.addEventListener("keydown", handleKeyDown);
    document.addEventListener("pointerdown", handlePointerDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.removeEventListener("pointerdown", handlePointerDown);
    };
  }, []);

  function handleBlur(event: FocusEvent<HTMLDetailsElement>) {
    if (!detailsRef.current?.open) return;
    const nextTarget = event.relatedTarget as Node | null;
    if (nextTarget && !detailsRef.current.contains(nextTarget)) {
      closeMenu();
    }
  }

  return (
    <details ref={detailsRef} className="mobile-nav" onBlur={handleBlur}>
      <summary ref={summaryRef}>Menu</summary>
      <nav aria-label="Mobile navigation">
        {links.map(([label, href]) => (
          <a
            key={href}
            href={href}
            aria-current={isCurrentRoute(pathname, href) ? "page" : undefined}
            onClick={closeMenu}
          >
            {label}
          </a>
        ))}
        <a href={docsUrl} onClick={closeMenu}>
          Docs <span className="external-cue" aria-hidden="true">↗</span>
        </a>
        <a href={repoUrl} onClick={closeMenu}>
          GitHub <span className="external-cue" aria-hidden="true">↗</span>
        </a>
      </nav>
    </details>
  );
}
