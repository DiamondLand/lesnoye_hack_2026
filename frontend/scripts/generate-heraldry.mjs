// Input: Wikidata SPARQL JSON. No user travel data is sent to Wikimedia.
// SELECT ?item ?itemLabel ?coat ?coord WHERE {
//   ?item wdt:P17 wd:Q159; wdt:P94 ?coat; wdt:P625 ?coord.
//   SERVICE wikibase:label { bd:serviceParam wikibase:language "ru". }
// }
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { createHash } from 'node:crypto';

const root = new URL('../../', import.meta.url);
const input = process.argv[2];
if (!input) throw new Error('Provide the path to the Wikidata SPARQL JSON export.');
const bindings = JSON.parse((await readFile(input, 'utf8')).replace(/^\uFEFF/, '')).results
  .bindings;
const rows = (await readFile(new URL('src/data/cities.csv', root), 'utf8'))
  .trim()
  .split(/\r?\n/)
  .slice(1);
const normalize = (s) =>
  s
    .toLowerCase()
    .replaceAll('ё', 'е')
    .replace(/\s*\([^)]*\)/g, '')
    .trim();
const manifest = {};
const missing = [];
for (const row of rows) {
  const [id, name, , lat, lon] = row.split(',');
  const candidates = bindings.filter((b) => {
    if (normalize(b.itemLabel.value) !== normalize(name)) return false;
    const [x, y] = b.coord.value.match(/[-\d.]+/g).map(Number);
    // Both name and geographic position must match; never match names alone.
    return (
      Math.hypot((x - Number(lon)) * Math.cos((Number(lat) * Math.PI) / 180), y - Number(lat)) *
        111 <
      15
    );
  });
  const entities = new Set(candidates.map((b) => b.item.value));
  const files = [...new Set(candidates.map((b) => b.coat.value))];
  if (entities.size !== 1 || files.length !== 1) {
    missing.push({ id: `city:${id}`, name, reason: files.length ? 'ambiguous' : 'missing' });
    continue;
  }
  const file = decodeURIComponent(files[0].split('/Special:FilePath/')[1]).replaceAll(' ', '_');
  const hash = createHash('md5').update(file).digest('hex');
  manifest[`city:${id}`] = {
    image: `https://upload.wikimedia.org/wikipedia/commons/${hash[0]}/${hash.slice(0, 2)}/${encodeURIComponent(file)}`,
    source: `https://commons.wikimedia.org/wiki/File:${encodeURIComponent(file)}`,
    entity: candidates[0].item.value.replace('http:', 'https:'),
  };
}
await mkdir(new URL('frontend/src/data/', root), { recursive: true });
await writeFile(
  new URL('frontend/src/data/city-heraldry.json', root),
  JSON.stringify(manifest, null, 2) + '\n',
);
await writeFile(
  new URL('frontend/src/data/city-heraldry-missing.json', root),
  JSON.stringify(missing, null, 2) + '\n',
);
console.log(
  `Matched ${Object.keys(manifest).length}/${rows.length} cities; ${missing.length} need manual verification.`,
);
