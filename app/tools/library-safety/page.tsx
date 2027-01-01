import { ResearchHeader, ResearchFooter } from "../../research-shell";
import { pageMetadata, sitePath, docsUrl, repoUrl, serializeJsonLd, webApplicationJsonLd } from "../../site-metadata";
import { LibraryExplorer } from "./explorer";
import { ScrollableCode } from "../../scrollable-code";
import styles from "../../research.module.css";

const pageDescription = "Check duplicate target sequences and ambiguous one-base corrections in your browser. Exact Hamming radius-one audit; no sequence uploads or installation.";
export const metadata = pageMetadata("Barcode & guide library collision checker | DotMatch", pageDescription, "tools/library-safety");
const structuredData = webApplicationJsonLd({
  path: "tools/library-safety",
  breadcrumbName: "Library checker",
  name: "Barcode & guide library collision checker",
  description: pageDescription,
  softwareHelp: `${docsUrl}barcode-panel-design.html`,
});

export default function LibrarySafety() {
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(structuredData) }} />
      <ResearchHeader />
      <main id="main-content" className={styles.shell}>
        <header className={styles.pageHeader}>
          <p className={styles.breadcrumb}><a href={sitePath()}>DotMatch</a> / Library checker</p>
          <h1 className={styles.title}>Can a one-base correction confuse your targets?</h1>
          <p className={styles.lede}>Check duplicate sequences, exact-read ambiguity, and overlapping single-substitution neighborhoods. Runs locally in your browser without uploads.</p>
          <p className={styles.caption}>Checks assignment collisions under Hamming k=1; does not score CRISPR cutting off-targets, editing efficiency, or clinical safety.</p>
        </header>
        <LibraryExplorer />
        <section className={styles.section}>
          <h2>What is counted</h2>
          <p>For every supplied sequence of length L, the checker enumerates the exact sequence and all 3L single-base substitutions. An observation is ambiguous when it lies within one substitution of more than one target ID. Shared observations are counted once, rather than once per conflicting pair.</p>
          <div className={styles.grid}>
            <article className={styles.card}>
              <h3>1 base apart</h3>
              <p>Under radius-one matching, even an exact read matches both targets as ambiguous. A best-distance policy breaks that tie in favor of the exact match.</p>
            </article>
            <article className={styles.card}>
              <h3>2 bases apart</h3>
              <p>Exact reads stay distinct, while intermediate one-substitution variants fall within one edit of both targets.</p>
            </article>
            <article className={styles.card}>
              <h3>3 or more bases apart</h3>
              <p>Radius-one Hamming neighborhoods are disjoint, so one-substitution errors cannot bridge between targets.</p>
            </article>
          </div>
          <p className={styles.note}>A 20-base target has 60 possible single-substitution variants. The ambiguous fraction reflects library geometry under uniform substitutions rather than an empirical sequencing error rate.</p>
        </section>
        <section className={styles.section}>
          <h2>Scope and limits</h2>
          <ul className={styles.limitList}>
            <li><strong>Matching model:</strong> Evaluates all supplied rows in their given orientation using equal-length A, C, G, and T sequences under Hamming radius 1. Duplicate sequences with distinct IDs stay separate; no deduplication, reverse-complement search, indel matching, or quality weighting is applied.</li>
            <li><strong>Biological boundary:</strong> A unique assignment can still be wrong if the true sequence is missing from the library, contamination is present, or real errors exceed one substitution. Collision-free geometry does not imply a biological confidence percentage.</li>
            <li><strong>Browser capacity:</strong> Supports up to 2,000 targets of 8–32 bases from pasted text or local CSV, TSV, and TXT files (quoted CSV fields, <code>#</code> comments, and standard CRISPR headers). Larger libraries are rejected rather than sampled.</li>
            <li><strong>Exports and attribution:</strong> Every table row, filtered TSV export, and downloaded JSON report includes colliding partner attribution (up to 16 sorted partner IDs, exact total partner count, and minimum collision distance). Witness examples cap at 12 diversified observations while totals cover the complete input.</li>
          </ul>
        </section>
        <section className={styles.section}>
          <h2>Run the full audit from the command line</h2>
          <p>Use the native CLI audit for larger libraries, multi-edit radii, or Levenshtein checks. This browser implementation is independent of the native C engine and is not a performance benchmark.</p>
          <ScrollableCode className={styles.code} label="Run dotmatch audit from the command line">
            <code>{`dotmatch audit --help\n\ndotmatch audit \\\n  --targets guides.tsv \\\n  --k 1 \\\n  --audit-mode auto \\\n  --out-dir audit/`}</code>
          </ScrollableCode>
          <div className={styles.actions}>
            <a className={styles.primary} href={sitePath("crispr-guide-counting")}>Count CRISPR guides</a>
            <a className={styles.secondary} href={`${docsUrl}barcode-panel-design.html`}>Native library and panel documentation</a>
          </div>
          <p className={styles.caption}>
            <a href={`${repoUrl}/blob/main/lib/library-safety.ts`}>Inspect the algorithm</a> · <a href={`${repoUrl}/blob/main/tests/site/library-safety.test.mjs`}>Inspect the reference tests</a>
          </p>
        </section>
      </main>
      <ResearchFooter />
    </>
  );
}
