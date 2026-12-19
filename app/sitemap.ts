import type { MetadataRoute } from "next";
import { canonicalUrl } from "./site-metadata";
export const dynamic = "force-static";
export default function sitemap(): MetadataRoute.Sitemap {
  return [
    "",
    "crispr-guide-counting",
    "tools/count",
    "tools/library-safety",
    "tools/compare-counts",
    "assignment-sensitivity",
  ].map((path) => ({ url: canonicalUrl(path) }));
}
