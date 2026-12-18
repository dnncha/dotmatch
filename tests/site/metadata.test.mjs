import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
const moduleUrl = new URL('../../app/site-metadata.ts', import.meta.url).href;
const robotsUrl = new URL('../../app/robots.ts', import.meta.url).href;
const read = path => readFileSync(new URL('../../' + path, import.meta.url), 'utf8');
function evaluate(env) {
  return JSON.parse(execFileSync(process.execPath, ['--experimental-strip-types', '--input-type=module', '-e', `import { sitePath, canonicalUrl, pageMetadata, techArticleJsonLd, webApplicationJsonLd, serializeJsonLd } from ${JSON.stringify(moduleUrl)};console.log(JSON.stringify({home:sitePath(),path:sitePath('/tools/library-safety/'),canonical:canonicalUrl('/tools/library-safety/'),metadata:pageMetadata('Library audit','Description','tools/library-safety'),baseResolved:new URL('dotmatch-og.png', new URL(canonicalUrl())).href,article:techArticleJsonLd({path:'crispr-guide-counting',breadcrumbName:'CRISPR guide counting',headline:'From FASTQ to CRISPR guide counts',description:'Guide counting'}),webapp:webApplicationJsonLd({path:'tools/library-safety',breadcrumbName:'Library checker',name:'Barcode & guide library collision checker',description:'Library audit'}),escaped:serializeJsonLd({note:'<script>'})}))`], { env: { ...process.env, ...env }, encoding: 'utf8', stdio: ['ignore','pipe','ignore'] }));
}
function evaluateRobots(env) {
  const script = `import { registerHooks } from 'node:module';
registerHooks({ resolve(specifier, context, nextResolve) { if (specifier === './site-metadata') return nextResolve('./site-metadata.ts', context); return nextResolve(specifier, context); } });
const { default: robots } = await import(${JSON.stringify(robotsUrl)});
console.log(JSON.stringify(robots()));`;
  return JSON.parse(execFileSync(process.execPath, ['--experimental-strip-types', '--input-type=module', '-e', script], { env: { ...process.env, ...env }, encoding: 'utf8', stdio: ['ignore','pipe','ignore'] }));
}
test('GitHub Pages links preserve subpath exactly once and use page-specific canonical', () => {
  const result = evaluate({ NEXT_PUBLIC_BASE_PATH: '/dotmatch/', NEXT_PUBLIC_SITE_URL: 'https://dnncha.github.io/dotmatch/' });
  assert.equal(result.home, '/dotmatch/'); assert.equal(result.path, '/dotmatch/tools/library-safety/');
  assert.equal(result.canonical, 'https://dnncha.github.io/dotmatch/tools/library-safety/');
  assert.equal(result.metadata.alternates.canonical, result.canonical); assert.equal(result.metadata.openGraph.url, result.canonical);
  assert.equal(result.baseResolved, 'https://dnncha.github.io/dotmatch/dotmatch-og.png');
});
test('root-hosted build does not inherit a project base path', () => {
  const result = evaluate({ NEXT_PUBLIC_BASE_PATH: '', NEXT_PUBLIC_SITE_URL: 'https://example.org/' });
  assert.equal(result.home, '/'); assert.equal(result.path, '/tools/library-safety/');
  assert.equal(result.canonical, 'https://example.org/tools/library-safety/'); assert.equal(result.metadata.twitter.title, 'Library audit');
  assert.equal(result.baseResolved, 'https://example.org/dotmatch-og.png');
});
test('robots.ts normalizes sitemap URL with and without trailing slashes', () => {
  for (const [site, expected] of [
    ['https://dnncha.github.io/dotmatch', 'https://dnncha.github.io/dotmatch/sitemap.xml'],
    ['https://dnncha.github.io/dotmatch/', 'https://dnncha.github.io/dotmatch/sitemap.xml'],
    ['https://dnncha.github.io/dotmatch///', 'https://dnncha.github.io/dotmatch/sitemap.xml'],
    ['https://example.org/', 'https://example.org/sitemap.xml'],
    ['https://example.org', 'https://example.org/sitemap.xml'],
  ]) {
    const result = evaluateRobots({ NEXT_PUBLIC_SITE_URL: site });
    assert.equal(result.sitemap, expected);
    assert(!result.sitemap.replace(/^https?:\/\//, '').includes('//'));
  }
});
test('layout metadataBase uses canonicalUrl() to keep subpath intact', () => {
  const layout = read('app/layout.tsx');
  assert(layout.includes('metadataBase: new URL(canonicalUrl())'));
});
test('route JSON-LD builders emit BreadcrumbList, TechArticle, and free WebApplication', () => {
  const result = evaluate({ NEXT_PUBLIC_BASE_PATH: '/dotmatch', NEXT_PUBLIC_SITE_URL: 'https://dnncha.github.io/dotmatch/' });
  assert.equal(result.article['@context'], 'https://schema.org');
  const [articleBreadcrumb, article] = result.article['@graph'];
  assert.equal(articleBreadcrumb['@type'], 'BreadcrumbList');
  assert.equal(articleBreadcrumb.itemListElement[0].item, 'https://dnncha.github.io/dotmatch/');
  assert.equal(articleBreadcrumb.itemListElement[1].item, 'https://dnncha.github.io/dotmatch/crispr-guide-counting/');
  assert.equal(article['@type'], 'TechArticle');
  assert.equal(article.url, 'https://dnncha.github.io/dotmatch/crispr-guide-counting/');

  const [webappBreadcrumb, webapp] = result.webapp['@graph'];
  assert.equal(webappBreadcrumb['@type'], 'BreadcrumbList');
  assert.equal(webappBreadcrumb.itemListElement[1].name, 'Library checker');
  assert.equal(webapp['@type'], 'WebApplication');
  assert.equal(webapp.applicationCategory, 'DeveloperApplication');
  assert.equal(webapp.applicationSubCategory, 'Bioinformatics software');
  assert.equal(webapp.offers['@type'], 'Offer');
  assert.equal(webapp.offers.price, '0');
  assert.equal(webapp.offers.priceCurrency, 'USD');
  assert(!result.escaped.includes('<'));

  for (const route of ['app/page.tsx', 'app/crispr-guide-counting/page.tsx', 'app/assignment-sensitivity/page.tsx', 'app/tools/library-safety/page.tsx']) {
    assert(read(route).includes('application/ld+json'), `${route} missing JSON-LD script`);
  }
});
