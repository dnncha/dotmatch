import { readFileSync } from "node:fs";
import { ResearchHeader, ResearchFooter } from "../../research-shell";
import {
  docsUrl,
  pageMetadata,
  webApplicationJsonLd,
  serializeJsonLd,
} from "../../site-metadata";
import { Comparison } from "./comparison";
import s from "./compare.module.css";

const path = "tools/compare-counts";
const name = "Compare count tables";
const description =
  "Find changed counts even when totals agree. Compare two TSV files by row ID and sample name in your browser.";
export const metadata = pageMetadata(`${name} | DotMatch`, description, path);

export default function ComparePage() {
  const example = ["baseline", "candidate"].map((key) =>
    readFileSync(`examples/count_comparison/${key}.tsv`, "utf8"),
  );
  return (
    <>
      <ResearchHeader />
      <main className={s.main} id="main-content">
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{
            __html: serializeJsonLd(
              webApplicationJsonLd({
                path,
                name,
                description,
                breadcrumbName: name,
              }),
            ),
          }}
        />
        <h1>{name}</h1>
        <p className={s.lead}>
          Ten counts can move from one row to another without changing the
          total. See exactly which values changed, even if the rows or columns
          moved.
        </p>
        <Comparison example={example} />
        <section className={s.help}>
          <h2>Which files can I use?</h2>
          <p>
            Use two UTF-8 tab-separated files with a header. Put unique IDs
            first, an optional Gene column second, then one column per sample.
            Use whole, nonnegative counts. Names must match exactly, including
            case.
          </p>
          <pre>
            {
              "ID\tGene\tSample_A\tSample_B\nrow_1\tX\t100\t120\nrow_2\tY\t20\t0"
            }
          </pre>
          <p>
            Each file can contain up to 256 samples, 500,000 counts and 8 MiB.
            For larger tables or renamed IDs, see the{" "}
            <a href={docsUrl + "count-comparison.html"}>
              command-line comparison guide
            </a>
            .
          </p>
          <p>
            Check that both tables describe the same samples and units.
            Agreement alone cannot tell you whether the counts are correct.
          </p>
        </section>
      </main>
      <ResearchFooter />
    </>
  );
}
