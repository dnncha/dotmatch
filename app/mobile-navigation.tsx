"use client";

import { useEffect, useRef, type FocusEvent } from "react";

type MobileNavigationProps = {
  links: readonly (readonly [label: string, href: string])[];
  docsUrl: string;
  repoUrl: string;
};

export function MobileNavigation({ links, docsUrl, repoUrl }: MobileNavigationProps) {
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
          <a key={href} href={href} onClick={closeMenu}>{label}</a>
        ))}
        <a href={docsUrl} onClick={closeMenu}>Docs</a>
        <a href={repoUrl} onClick={closeMenu}>GitHub</a>
      </nav>
    </details>
  );
}
