import { ResearchHeader, ResearchFooter } from "../../research-shell";
import { docsUrl, pageMetadata, repoUrl, serializeJsonLd, sitePath, webApplicationJsonLd } from "../../site-metadata";
import { Counter } from "./counter";
import styles from "./counter.module.css";

const path = "tools/count";
const name = "Count FASTQ reads in your browser";
const description = "Run DotMatch locally on FASTQ or FASTQ.gz files. Compare three assignment rules on the same reads and export counts and checksums.";
export const metadata = pageMetadata(name, description, path);

export default function CountPage() {
  return (
    <>
      <ResearchHeader />
      <main className={styles.main} id="main-content">
        <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(
          webApplicationJsonLd({ path, name, description, breadcrumbName: "Count FASTQ reads" }),
        ) }} />
        <div className={styles.intro}>
          <div>
            <h1>Count FASTQ reads</h1>
            <p>See how one mismatch changes your counts. Compare three rules in a single pass.</p>
          </div>
          <span className={styles.local}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
              <rect x="4" y="10" width="16" height="11" rx="2" /><path d="M7 10V7a5 5 0 0 1 10 0v3M12 14v3" />
            </svg>
            Files stay on this device
          </span>
        </div>
        <Counter />
        <section className={styles.notes} aria-labelledby="scope">
          <h2 id="scope">What the counter checks</h2>
          <div>
            <p>DotMatch reads a fixed window on the forward strand of each record. It compares letters without regard to case. A letter such as N in a read counts as a difference from A, C, G or T. A short read is invalid. A tie adds nothing to any target.</p>
            <p>The check runs in a background worker using <a href={`${repoUrl}/tree/main/wasm`}>DotMatch’s C library compiled to WebAssembly</a>. A match measures agreement with the table. It cannot establish where a read came from.</p>
            <p>For multiple offsets, paired reads, indels or longer targets, see the <a href={`${docsUrl}getting-started.html`}>command-line guide</a>. You can also <a href={sitePath("tools/library-safety")}>check a library</a> or <a href={sitePath("tools/compare-counts")}>compare existing count tables</a>.</p>
          </div>
        </section>
      </main>
      <ResearchFooter />
    </>
  );
}
