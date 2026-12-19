import { readFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import assert from 'node:assert/strict';
const site = (process.env.NEXT_PUBLIC_SITE_URL || 'https://dnncha.github.io/dotmatch').replace(/\/+$/, '');
const base = (process.env.NEXT_PUBLIC_BASE_PATH || '').replace(/\/+$/, '');
for (const path of ['', 'crispr-guide-counting', 'tools/count', 'tools/compare-counts', 'tools/library-safety', 'assignment-sensitivity']) {
  const html = readFileSync(join('out', path, 'index.html'), 'utf8');
  const expected = `${site}/${path ? `${path}/` : ''}`;
  assert.equal((html.match(/<h1(?:\s|>)/g) || []).length, 1, `${path}: one rendered H1`);
  const canonicals = html.match(/<link\b[^>]*rel="canonical"[^>]*>/g) || [];
  assert.equal(canonicals.length, 1, `${path}: exactly one canonical`);
  assert(canonicals[0].includes(`href="${expected}"`), `${path}: wrong canonical ${canonicals[0]}`);
  assert(html.includes(`href="${base}/tools/library-safety/"`), `${path}: checker not internally linked`);
  assert(!/<meta\b[^>]*name="robots"[^>]*noindex/.test(html), `${path}: unexpected noindex`);
}
assert(existsSync('out/engine/count.wasm'), 'Native browser engine missing from export');
const sitemap = readFileSync('out/sitemap.xml', 'utf8');
for (const path of ['', 'crispr-guide-counting/', 'tools/count/', 'tools/compare-counts/', 'tools/library-safety/', 'assignment-sensitivity/']) assert(sitemap.includes(`<loc>${site}/${path}</loc>`), `Sitemap missing ${path}`);
const robotsTxt = readFileSync('out/robots.txt', 'utf8');
const sitemapLines = robotsTxt.split(/\r?\n/).filter(line => line.startsWith('Sitemap:'));
assert.deepEqual(sitemapLines, [`Sitemap: ${site}/sitemap.xml`], `Unexpected robots.txt sitemap lines: ${robotsTxt}`);
assert(!sitemapLines[0].replace(/^Sitemap:\s*https?:\/\//, '').includes('//'), `Double slash in robots.txt sitemap: ${sitemapLines[0]}`);

const expectedJsonLdTypes = {
  '': ['WebSite', 'SoftwareApplication'],
  'crispr-guide-counting': ['BreadcrumbList', 'TechArticle'],
  'assignment-sensitivity': ['BreadcrumbList', 'TechArticle'],
  'tools/count': ['BreadcrumbList', 'WebApplication'],
  'tools/compare-counts': ['BreadcrumbList', 'WebApplication'],
  'tools/library-safety': ['BreadcrumbList', 'WebApplication'],
};
for (const [path, types] of Object.entries(expectedJsonLdTypes)) {
  const html = readFileSync(join('out', path, 'index.html'), 'utf8');
  const scripts = [...html.matchAll(/<script\b[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/g)];
  assert(scripts.length >= 1, `${path}: missing JSON-LD script block`);
  const nodes = scripts.flatMap(match => {
    const parsed = JSON.parse(match[1]);
    return Array.isArray(parsed['@graph']) ? parsed['@graph'] : [parsed];
  });
  for (const type of types) {
    assert(nodes.some(node => node['@type'] === type), `${path}: missing JSON-LD @type ${type}`);
  }
  if (path === '') {
    const appNode = nodes.find(node => node['@type'] === 'SoftwareApplication');
    assert.equal(appNode.url, `${site}/`);
    assert.equal(appNode.applicationCategory, 'DeveloperApplication');
    assert.equal(appNode.applicationSubCategory, 'Bioinformatics software');
    assert.equal(appNode.offers?.['@type'], 'Offer');
    assert.equal(appNode.offers?.price, '0');
  }
  if (path.startsWith('tools/')) {
    const webAppNode = nodes.find(node => node['@type'] === 'WebApplication');
    assert.equal(webAppNode.url, `${site}/${path}/`);
    assert.equal(webAppNode.offers?.['@type'], 'Offer');
    assert.equal(webAppNode.offers?.price, '0');
  }
}
console.log('Six exported directory routes, rendered headings, internal links, canonicals, JSON-LD, robots.txt, and sitemap verified');

const demoReport = 'examples/assignment-review/report.html';
const demoArchive = 'examples/assignment-review/dotmatch-review-example.zip';
for (const path of [demoReport, demoArchive, 'examples/assignment-review/demo-manifest.json']) {
  assert(existsSync(join('out', path)), `Missing native-generated review asset: ${path}`);
}
const sensitivityPage = readFileSync('out/assignment-sensitivity/index.html', 'utf8');
assert(sensitivityPage.includes(`href="${base}/${demoReport}"`), 'Working viewer entry is not linked');
assert(sensitivityPage.includes(`href="${base}/${demoArchive}"`), 'Portable example download is not linked');
const demoHtml = readFileSync(join('out', demoReport), 'utf8');
assert(demoHtml.includes('Synthetic example — not biological data.'), 'Demo must be visibly labelled');
assert(demoHtml.includes('id="review-data"'), 'Demo must use the real report renderer');
assert(demoHtml.includes('<meta name="robots" content="noindex, follow">'), 'Demo must include noindex, follow');
assert(demoHtml.includes('<meta name="description" content="'), 'Demo must include meta description');
assert(demoHtml.includes(`<link rel="canonical" href="${site}/assignment-sensitivity/">`), 'Demo canonical must target /assignment-sensitivity/');
console.log('Native viewer report, SEO controls, portable download and base-path links verified');
