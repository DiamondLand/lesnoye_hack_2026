import { readFile, writeFile } from 'node:fs/promises';
import { geoArea, geoConicConformal, geoPath } from 'd3-geo';

const WIDTH = 1200;
const HEIGHT = 630;
// Допуск упрощения в градусах: около 1 пикселя на итоговой карте.
// Исходный regions.geojson остаётся точным для определения регионов на бэкенде.
const TOLERANCE = 0.08;
const SOURCE_URL = new URL('../../src/data/regions.geojson', import.meta.url);
const MAP_URL = new URL('../../src/data/regions-map.json', import.meta.url);
const OUTLINE_URL = new URL('../public/russia-outline.svg', import.meta.url);

function squaredDistanceToSegment(point, start, end) {
  let x = start[0];
  let y = start[1];
  let dx = end[0] - x;
  let dy = end[1] - y;
  if (dx !== 0 || dy !== 0) {
    const t = ((point[0] - x) * dx + (point[1] - y) * dy) / (dx * dx + dy * dy);
    if (t > 1) {
      x = end[0];
      y = end[1];
    } else if (t > 0) {
      x += dx * t;
      y += dy * t;
    }
  }
  dx = point[0] - x;
  dy = point[1] - y;
  return dx * dx + dy * dy;
}

/** Упрощение ломаной алгоритмом Рамера — Дугласа — Пекера (итеративно). */
function simplifyLine(points, toleranceSq) {
  if (points.length <= 2) return points.slice();
  const keep = new Uint8Array(points.length);
  keep[0] = 1;
  keep[points.length - 1] = 1;
  const stack = [[0, points.length - 1]];
  while (stack.length) {
    const [start, end] = stack.pop();
    let maxDistance = 0;
    let index = -1;
    for (let i = start + 1; i < end; i += 1) {
      const distance = squaredDistanceToSegment(points[i], points[start], points[end]);
      if (distance > maxDistance) {
        maxDistance = distance;
        index = i;
      }
    }
    if (index !== -1 && maxDistance > toleranceSq) {
      keep[index] = 1;
      stack.push([start, index], [index, end]);
    }
  }
  return points.filter((_, index) => keep[index]);
}

function ringArea(ring) {
  let area = 0;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i, i += 1) {
    area += (ring[j][0] + ring[i][0]) * (ring[j][1] - ring[i][1]);
  }
  return area / 2;
}

function simplifyRing(ring, tolerance) {
  const closed = ring[0][0] === ring[ring.length - 1][0] && ring[0][1] === ring[ring.length - 1][1];
  const points = closed ? ring.slice(0, -1) : ring;
  if (points.length < 3) return null;
  let far = 0;
  let best = -1;
  for (let i = 1; i < points.length; i += 1) {
    const dx = points[i][0] - points[0][0];
    const dy = points[i][1] - points[0][1];
    const distance = dx * dx + dy * dy;
    if (distance > best) {
      best = distance;
      far = i;
    }
  }
  const toleranceSq = tolerance * tolerance;
  const first = simplifyLine(points.slice(0, far + 1), toleranceSq);
  const second = simplifyLine(points.slice(far).concat([points[0]]), toleranceSq);
  const result = first.slice(0, -1).concat(second.slice(0, -1));
  if (result.length < 3) return null;
  result.push(result[0]);
  if (Math.abs(ringArea(result)) < 1e-10) return null;
  return result;
}

function simplifyPolygon(rings, tolerance) {
  if (!rings.length) return null;
  const outer = simplifyRing(rings[0], tolerance);
  if (!outer) return null;
  const result = [outer];
  for (let i = 1; i < rings.length; i += 1) {
    const hole = simplifyRing(rings[i], tolerance);
    if (hole) result.push(hole);
  }
  return result;
}

function simplifyFeature(feature, tolerance) {
  const { geometry } = feature;
  if (geometry.type === 'Polygon') {
    const coordinates = simplifyPolygon(geometry.coordinates, tolerance);
    if (!coordinates) return null;
    return { ...feature, geometry: { type: 'Polygon', coordinates } };
  }
  if (geometry.type === 'MultiPolygon') {
    const coordinates = geometry.coordinates
      .map((polygon) => simplifyPolygon(polygon, tolerance))
      .filter(Boolean);
    if (!coordinates.length) return null;
    return { ...feature, geometry: { type: 'MultiPolygon', coordinates } };
  }
  return feature;
}

/** D3 uses clockwise outer rings. Normalize GeoJSON independently of source winding. */
function normalized(feature) {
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
}

// GeoJSON splits Chukotka and Wrangel Island along ±180°. Join each
// pair before simplification so the map only strokes the actual coastline.
function joinAntimeridian(feature) {
  if (feature.id !== 'RU-CHU') return feature;
  const polygons = feature.geometry.coordinates;
  const joined = [];
  const pending = new Map();
  for (const [outer, ...holes] of polygons) {
    const ring = outer.slice(0, -1);
    const start = ring.findIndex(([lon]) => Math.abs(lon) === 180);
    if (start < 0) {
      joined.push([outer, ...holes]);
      continue;
    }
    const end = ring.findLastIndex(([lon]) => Math.abs(lon) === 180);
    const coast = ring.slice(end).concat(ring.slice(0, start + 1));
    // The source rounds the two sides of the cut slightly differently.
    const key = [ring[start][1], ring[end][1]]
      .sort((a, b) => a - b)
      .map((lat) => lat.toFixed(2))
      .join('/');
    const other = pending.get(key);
    if (!other) {
      pending.set(key, { coast, holes });
      continue;
    }
    if (coast[0][1].toFixed(2) === other.coast[0][1].toFixed(2)) coast.reverse();
    const outline = other.coast.concat(coast.slice(1, -1), [other.coast[0]]);
    joined.push([
      outline.map(([lon, lat]) => [lon < 0 ? lon + 360 : lon, lat]),
      ...other.holes,
      ...holes,
    ]);
    pending.delete(key);
  }
  if (pending.size) throw new Error('Unmatched coastline at the antimeridian');
  return { ...feature, geometry: { type: 'MultiPolygon', coordinates: joined } };
}

const source = JSON.parse(await readFile(SOURCE_URL, 'utf8'));
const features = source.features
  .map(joinAntimeridian)
  .map((feature) => simplifyFeature(feature, TOLERANCE))
  // Keep tiny territories even when simplification removes all their rings.
  .map((feature, index) => feature ?? source.features[index])
  .map(normalized);
if (features.length !== source.features.length) {
  console.warn(`Упрощение потеряло ${source.features.length - features.length} регионов.`);
}

const collection = { type: 'FeatureCollection', features };
const projection = geoConicConformal()
  .parallels([50, 70])
  .rotate([-100, 0])
  .center([0, 60])
  .fitExtent(
    [
      [24, 24],
      [WIDTH - 24, HEIGHT - 24],
    ],
    collection,
  );
const path = geoPath(projection).digits(1);
const regions = features.map((feature) => ({
  id: String(feature.id),
  d: path(feature) || '',
}));

const mapData = {
  width: WIDTH,
  height: HEIGHT,
  tolerance: TOLERANCE,
  projection: {
    parallels: [50, 70],
    rotate: [-100, 0],
    center: [0, 60],
    scale: projection.scale(),
    translate: projection.translate(),
  },
  regions,
};
const serialized = JSON.stringify(mapData);
await writeFile(MAP_URL, `${serialized}\n`);
console.log(
  `Generated projected map: ${regions.length} regions, ${(serialized.length / 1024).toFixed(0)} KB, tolerance ${TOLERANCE}°.`,
);

// Decorative overview generated from the same geographic source as the live map.
// No visited regions or personal data are embedded in this illustration.
const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${WIDTH} ${HEIGHT}" role="img" aria-label="Россия"><title>Россия — границы Natural Earth, public domain</title><g fill="#375e66" stroke="#102e35" stroke-width="1">${regions.map((region) => `<path d="${region.d}"/>`).join('')}</g></svg>`;
await writeFile(OUTLINE_URL, svg);
console.log(
  `Generated Russia SVG: ${regions.length} regions, ${(svg.length / 1024).toFixed(0)} KB.`,
);
