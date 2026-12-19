// Check the prerendered HTML that crawlers receive and list each page in the sitemap.
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, writeFileSync } from 'node:fs';

const urls = [];
for (const page of readdirSync('pages').filter(name => name.endsWith('.md'))) {
  const path = page === 'index.md' ? '' : page.slice(0, -3) + '/';
  const file = `build/${path}index.html`;
  // Evidence 40 adds its own account to every Twitter card.
  const html = readFileSync(file, 'utf8').replace('<meta name="twitter:site" content="@evidence_dev">', '');
  const head = html.split('</head>')[0];
  if (!path) assert.match(html, /href="https:\/\/[^"]+">DOE report \(PDF\)<\/a>/);
  const url = head.match(/<link rel="canonical" href="([^"]+)"/)?.[1];
  assert.equal(url, `https://zenthiccc.github.io/Cebu-Fuel-Prices/${path}`);
  assert.ok(head.includes(`property="og:url" content="${url}"`), file);
  for (const tag of ['description', 'og:title', 'og:description', 'og:image', 'twitter:image']) {
    assert.match(head, new RegExp(`<meta (?:name|property)="${tag}" content="[^"]+"`), file);
  }
  urls.push(`  <url><loc>${url}</loc></url>`);
  writeFileSync(file, html);
}

const png = readFileSync('build/preview.png');
assert.equal(png.readUInt32BE(16), 1200);
assert.equal(png.readUInt32BE(20), 630);
writeFileSync('build/sitemap.xml', `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${urls.join('\n')}
</urlset>
`);
