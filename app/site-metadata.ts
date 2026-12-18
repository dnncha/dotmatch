import type { Metadata } from "next";
export const siteUrl = (process.env.NEXT_PUBLIC_SITE_URL ?? "https://dnncha.github.io/dotmatch").replace(/\/+$/, "");
export const basePath = (process.env.NEXT_PUBLIC_BASE_PATH ?? "").replace(/\/+$/, "");
export const docsUrl = "https://dotmatch.readthedocs.io/en/latest/";
export const repoUrl = "https://github.com/dnncha/dotmatch";
export const publishedVersion = "0.8.0";
export const conceptDoi = "https://doi.org/10.5281/zenodo.20541628";
export function sitePath(path = ""): string {
  const clean = path.replace(/^\/+|\/+$/g, "");
  return `${basePath}/${clean ? `${clean}/` : ""}`;
}
export function siteAsset(path: string): string {
  return `${basePath}/${path.replace(/^\/+/, "")}`;
}
export function canonicalUrl(path = ""): string {
  const clean = path.replace(/^\/+|\/+$/g, "");
  return `${siteUrl}/${clean ? `${clean}/` : ""}`;
}
export function pageMetadata(title: string, description: string, path = ""): Metadata {
  return {
    title, description, alternates: { canonical: canonicalUrl(path) },
    openGraph: { title, description, type: "website", siteName: "DotMatch", url: canonicalUrl(path),
      images: [{ url: `${siteUrl}/dotmatch-og.png`, width: 1200, height: 630, alt: "DotMatch: known-target read assignment with visible ambiguity and QC" }] },
    twitter: { card: "summary_large_image", title, description, images: [`${siteUrl}/dotmatch-twitter.png`] }
  };
}
export function breadcrumbJsonLd(path: string, name: string) {
  const url = canonicalUrl(path);
  return {
    "@type": "BreadcrumbList",
    "@id": `${url}#breadcrumb`,
    itemListElement: [
      { "@type": "ListItem", position: 1, name: "DotMatch", item: canonicalUrl() },
      { "@type": "ListItem", position: 2, name, item: url },
    ],
  };
}
export function techArticleJsonLd(opts: { path: string; breadcrumbName: string; headline: string; description: string }) {
  const url = canonicalUrl(opts.path);
  return {
    "@context": "https://schema.org",
    "@graph": [
      breadcrumbJsonLd(opts.path, opts.breadcrumbName),
      {
        "@type": "TechArticle",
        "@id": `${url}#article`,
        headline: opts.headline,
        name: opts.headline,
        description: opts.description,
        url,
        inLanguage: "en",
        mainEntityOfPage: { "@type": "WebPage", "@id": url },
        isPartOf: { "@id": `${canonicalUrl()}#website` },
        about: { "@id": `${canonicalUrl()}#software` },
        author: { "@type": "Organization", name: "DotMatch maintainers", url: repoUrl },
        publisher: { "@type": "Organization", name: "DotMatch", url: canonicalUrl() },
      },
    ],
  };
}
export function webApplicationJsonLd(opts: {
  path: string;
  breadcrumbName: string;
  name: string;
  description: string;
  softwareHelp?: string;
}) {
  const url = canonicalUrl(opts.path);
  return {
    "@context": "https://schema.org",
    "@graph": [
      breadcrumbJsonLd(opts.path, opts.breadcrumbName),
      {
        "@type": "WebApplication",
        "@id": `${url}#webapp`,
        name: opts.name,
        url,
        description: opts.description,
        applicationCategory: "DeveloperApplication",
        applicationSubCategory: "Bioinformatics software",
        operatingSystem: "Any",
        browserRequirements: "Requires JavaScript",
        isAccessibleForFree: true,
        offers: { "@type": "Offer", price: "0", priceCurrency: "USD" },
        isPartOf: { "@id": `${canonicalUrl()}#website` },
        softwareHelp: opts.softwareHelp ?? docsUrl,
        codeRepository: repoUrl,
        license: `${repoUrl}/blob/main/LICENSE`,
        inLanguage: "en",
      },
    ],
  };
}
export function serializeJsonLd(data: unknown): string {
  return JSON.stringify(data).replace(/</g, "\\u003c");
}
