import { readFile, writeFile } from 'node:fs/promises';
import { geoArea, geoConicConformal, geoPath } from 'd3-geo';

// Decorative overview generated from the same geographic source as the live map.
// No visited regions or personal data are embedded in this illustration.
const source = JSON.parse(
  await readFile(new URL('../../src/data/regions.geojson', import.meta.url), 'utf8'),
);
source.features = source.features.map((feature) => {
  const { geometry } = feature;
  if (!['Polygon', 'MultiPolygon'].includes(geometry.type)) return feature;
  const polygons = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates;
  const coordinates = polygons.map((polygon) =>
    geoArea({ type: 'Polygon', coordinates: polygon }) > 2 * Math.PI
      ? polygon.map((ring) => [...ring].reverse())
      : polygon,
  );
  return {
    ...feature,
    geometry: {
      type: geometry.type,
      coordinates: geometry.type === 'Polygon' ? coordinates[0] : coordinates,
    },
  };
});
const projection = geoConicConformal()
  .parallels([50, 70])
  .rotate([-100, 0])
  .center([0, 60])
  .fitExtent(
    [
      [24, 24],
      [1176, 606],
    ],
    source,
  );
const path = geoPath(projection);
const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 630" role="img" aria-label="Россия"><title>Россия — границы Natural Earth, public domain</title><g fill="#375e66" stroke="#102e35" stroke-width="1">${source.features.map((f) => `<path d="${path(f)}"/>`).join('')}</g></svg>`;
await writeFile(new URL('../public/russia-outline.svg', import.meta.url), svg);
console.log(`Generated Russia SVG: ${source.features.length} regions.`);
