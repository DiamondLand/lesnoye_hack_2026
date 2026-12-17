import { useEffect, useMemo, useRef, useState, useId } from 'react';
import type { CSSProperties } from 'react';
import { geoConicConformal } from 'd3-geo';
import { LocateFixed, MapPin, Minus, Plus, X } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { all, useApi, date, today } from './api';
import type { MapData, Place, Region, Visit } from './types';
import { Failure, Loading } from './ui';

const WIDTH = 1200,
  HEIGHT = 630;
export const mapColors = {
  empty: 'var(--map-empty)',
  green: '#6f8bf0',
  greenStrong: '#a9bcff',
  visited: '#5468b8',
  cities: '#6f8bf0',
  many: '#a9bcff',
  friend: '#d9b474',
  common: '#b384d8',
};
const regionAliases: Record<string, string> = {
  'UA-43': 'RU-CR',
  'UA-40': 'RU-SV',
};
export function normalizeRegionCode(code: string): string {
  return regionAliases[code] || code;
}
interface RegionMapData {
  width: number;
  height: number;
  projection: {
    parallels: [number, number];
    rotate: [number, number];
    center: [number, number];
    scale: number;
    translate: [number, number];
  };
  regions: { id: string; d: string }[];
}
export interface MapMarker extends Place {
  id?: number;
  visited_on?: string;
}
type Point = [number, number];

/** Сетка для поиска пути по территории России: 1 клетка ≈ 3 px карты. */
const ROUTE_CELL = 3;
/** Штраф за клетку вне России: путь ищется по России, а через другие страны идёт только при необходимости. */
const OUTSIDE_PENALTY = 18;

interface RouteMask {
  cols: number;
  rows: number;
  inside: Uint8Array;
}

class NumericHeap {
  private ids: number[] = [];
  private scores: number[] = [];
  get size() {
    return this.ids.length;
  }
  push(id: number, score: number) {
    let index = this.ids.length;
    this.ids.push(id);
    this.scores.push(score);
    while (index > 0) {
      const parent = (index - 1) >> 1;
      if (this.scores[parent] <= score) break;
      this.ids[index] = this.ids[parent];
      this.scores[index] = this.scores[parent];
      index = parent;
    }
    this.ids[index] = id;
    this.scores[index] = score;
  }
  pop(): number {
    const top = this.ids[0];
    const lastId = this.ids.pop()!;
    const lastScore = this.scores.pop()!;
    if (this.ids.length) {
      let index = 0;
      const size = this.ids.length;
      while (true) {
        const left = index * 2 + 1;
        const right = left + 1;
        let smallest = index;
        let smallestScore = lastScore;
        if (left < size && this.scores[left] < smallestScore) {
          smallest = left;
          smallestScore = this.scores[left];
        }
        if (right < size && this.scores[right] < smallestScore) {
          smallest = right;
          smallestScore = this.scores[right];
        }
        if (smallest === index) break;
        this.ids[index] = this.ids[smallest];
        this.scores[index] = this.scores[smallest];
        index = smallest;
      }
      this.ids[index] = lastId;
      this.scores[index] = lastScore;
    }
    return top;
  }
}

/** Растеризуем контуры регионов России в бинарную маску для поиска пути. */
function buildRouteMask(features: { id: string; d: string }[]): RouteMask | null {
  if (typeof document === 'undefined') return null;
  const cols = Math.ceil(WIDTH / ROUTE_CELL);
  const rows = Math.ceil(HEIGHT / ROUTE_CELL);
  const canvas = document.createElement('canvas');
  canvas.width = cols;
  canvas.height = rows;
  const context = canvas.getContext('2d', { willReadFrequently: true });
  if (!context) return null;
  context.scale(cols / WIDTH, rows / HEIGHT);
  context.fillStyle = '#fff';
  for (const feature of features) {
    if (!feature.d) continue;
    context.fill(new Path2D(feature.d));
  }
  const pixels = context.getImageData(0, 0, cols, rows).data;
  const inside = new Uint8Array(cols * rows);
  for (let index = 0; index < inside.length; index += 1) {
    inside[index] = pixels[index * 4 + 3] > 24 ? 1 : 0;
  }
  return { cols, rows, inside };
}

function pointToCell(point: Point, mask: RouteMask): number {
  const col = Math.max(0, Math.min(mask.cols - 1, Math.floor((point[0] / WIDTH) * mask.cols)));
  const row = Math.max(0, Math.min(mask.rows - 1, Math.floor((point[1] / HEIGHT) * mask.rows)));
  return row * mask.cols + col;
}

function cellToPoint(index: number, mask: RouteMask): Point {
  const col = index % mask.cols;
  const row = Math.floor(index / mask.cols);
  return [((col + 0.5) / mask.cols) * WIDTH, ((row + 0.5) / mask.rows) * HEIGHT];
}

function nearestInsideCell(mask: RouteMask, index: number, radius = 12): number | null {
  if (mask.inside[index]) return index;
  const col = index % mask.cols;
  const row = Math.floor(index / mask.cols);
  for (let step = 1; step <= radius; step += 1) {
    for (let dy = -step; dy <= step; dy += 1) {
      for (let dx = -step; dx <= step; dx += 1) {
        if (Math.max(Math.abs(dx), Math.abs(dy)) !== step) continue;
        const nextCol = col + dx;
        const nextRow = row + dy;
        if (nextCol < 0 || nextCol >= mask.cols || nextRow < 0 || nextRow >= mask.rows) continue;
        const next = nextRow * mask.cols + nextCol;
        if (mask.inside[next]) return next;
      }
    }
  }
  return null;
}

function segmentInside(mask: RouteMask, start: Point, end: Point): boolean {
  const distance = Math.hypot(end[0] - start[0], end[1] - start[1]);
  const steps = Math.max(1, Math.ceil(distance / (ROUTE_CELL / 2)));
  for (let index = 0; index <= steps; index += 1) {
    const t = index / steps;
    const point: Point = [start[0] + (end[0] - start[0]) * t, start[1] + (end[1] - start[1]) * t];
    if (!mask.inside[pointToCell(point, mask)]) return false;
  }
  return true;
}

const DIRECTIONS: [number, number, number][] = [
  [1, 0, 1],
  [-1, 0, 1],
  [0, 1, 1],
  [0, -1, 1],
  [1, 1, Math.SQRT2],
  [1, -1, Math.SQRT2],
  [-1, 1, Math.SQRT2],
  [-1, -1, Math.SQRT2],
];

function findGridPath(
  mask: RouteMask,
  startIndex: number,
  endIndex: number,
  allowOutside: boolean,
): number[] | null {
  const total = mask.cols * mask.rows;
  const distance = new Float32Array(total).fill(Infinity);
  const previous = new Int32Array(total).fill(-1);
  const closed = new Uint8Array(total);
  const endCol = endIndex % mask.cols;
  const endRow = Math.floor(endIndex / mask.cols);
  const heuristic = (index: number) => {
    const col = index % mask.cols;
    const row = Math.floor(index / mask.cols);
    return Math.hypot(col - endCol, row - endRow);
  };
  const heap = new NumericHeap();
  distance[startIndex] = 0;
  heap.push(startIndex, heuristic(startIndex));
  while (heap.size) {
    const current = heap.pop();
    if (closed[current]) continue;
    closed[current] = 1;
    if (current === endIndex) {
      const path: number[] = [];
      for (let node = current; node !== -1; node = previous[node]) path.push(node);
      return path.reverse();
    }
    const col = current % mask.cols;
    const row = Math.floor(current / mask.cols);
    for (const [dx, dy, base] of DIRECTIONS) {
      const nextCol = col + dx;
      const nextRow = row + dy;
      if (nextCol < 0 || nextCol >= mask.cols || nextRow < 0 || nextRow >= mask.rows) continue;
      const next = nextRow * mask.cols + nextCol;
      if (closed[next]) continue;
      if (!allowOutside && !mask.inside[next]) continue;
      if (
        !allowOutside &&
        dx !== 0 &&
        dy !== 0 &&
        (!mask.inside[row * mask.cols + nextCol] || !mask.inside[nextRow * mask.cols + col])
      ) {
        continue;
      }
      const cost = base * (allowOutside && !mask.inside[next] ? OUTSIDE_PENALTY : 1);
      const nextDistance = distance[current] + cost;
      if (nextDistance < distance[next]) {
        distance[next] = nextDistance;
        previous[next] = current;
        heap.push(next, nextDistance + heuristic(next));
      }
    }
  }
  return null;
}

function simplifyRoute(points: Point[], tolerance: number): Point[] {
  if (points.length <= 2) return points.slice();
  const toleranceSq = tolerance * tolerance;
  const keep = new Uint8Array(points.length);
  keep[0] = 1;
  keep[points.length - 1] = 1;
  const stack: [number, number][] = [[0, points.length - 1]];
  while (stack.length) {
    const [start, end] = stack.pop()!;
    const [x1, y1] = points[start];
    const [x2, y2] = points[end];
    const dx = x2 - x1;
    const dy = y2 - y1;
    const lengthSq = dx * dx + dy * dy;
    let farthest = -1;
    let farthestDistance = toleranceSq;
    for (let index = start + 1; index < end; index += 1) {
      const [x, y] = points[index];
      let t = lengthSq ? ((x - x1) * dx + (y - y1) * dy) / lengthSq : 0;
      t = Math.max(0, Math.min(1, t));
      const distanceSq = (x - (x1 + dx * t)) ** 2 + (y - (y1 + dy * t)) ** 2;
      if (distanceSq > farthestDistance) {
        farthestDistance = distanceSq;
        farthest = index;
      }
    }
    if (farthest !== -1) {
      keep[farthest] = 1;
      stack.push([start, farthest], [farthest, end]);
    }
  }
  return points.filter((_, index) => keep[index]);
}

/** Сглаживаем ломаную линию маршрута, сохраняя все опорные точки. */
function smoothRoutePath(points: Point[]): string {
  if (points.length < 2) return '';
  const fix = (value: number) => value.toFixed(2);
  if (points.length === 2) {
    return `M ${fix(points[0][0])},${fix(points[0][1])} L ${fix(points[1][0])},${fix(points[1][1])}`;
  }
  const parts = [`M ${fix(points[0][0])},${fix(points[0][1])}`];
  for (let index = 0; index < points.length - 1; index += 1) {
    const previous = points[Math.max(0, index - 1)];
    const current = points[index];
    const next = points[index + 1];
    const after = points[Math.min(points.length - 1, index + 2)];
    const tension = 0.16;
    const control1: Point = [
      current[0] + (next[0] - previous[0]) * tension,
      current[1] + (next[1] - previous[1]) * tension,
    ];
    const control2: Point = [
      next[0] - (after[0] - current[0]) * tension,
      next[1] - (after[1] - current[1]) * tension,
    ];
    parts.push(
      `C ${fix(control1[0])},${fix(control1[1])} ${fix(control2[0])},${fix(control2[1])} ${fix(next[0])},${fix(next[1])}`,
    );
  }
  return parts.join(' ');
}

function routeLeg(start: Point, end: Point, mask: RouteMask | null): Point[] {
  if (Math.hypot(end[0] - start[0], end[1] - start[1]) < 0.5) return [start];
  if (!mask) return [start, end];
  if (segmentInside(mask, start, end)) return [start, end];
  const startCell = pointToCell(start, mask);
  const endCell = pointToCell(end, mask);
  const startInside = nearestInsideCell(mask, startCell);
  const endInside = nearestInsideCell(mask, endCell);
  let cells: number[] | null = null;
  if (startInside !== null && endInside !== null) {
    cells = findGridPath(mask, startInside, endInside, false);
  }
  if (!cells) {
    cells = findGridPath(mask, startInside ?? startCell, endInside ?? endCell, true);
  }
  if (!cells || cells.length < 2) return [start, end];
  const points = cells.map((cell) => cellToPoint(cell, mask));
  points[0] = start;
  points[points.length - 1] = end;
  return simplifyRoute(points, ROUTE_CELL * 0.7);
}

/** Маршрут от точки до точки: внутри России, а через другие страны — только если по России не добраться. */
function buildRoutePath(points: Point[], mask: RouteMask | null): string {
  if (points.length < 2) return '';
  const parts: string[] = [];
  for (let index = 0; index < points.length - 1; index += 1) {
    const leg = routeLeg(points[index], points[index + 1], mask);
    if (leg.length > 1) parts.push(smoothRoutePath(leg));
  }
  return parts.join(' ');
}
export function RussiaMap({
  regions,
  markers = [],
  onRegion,
  onPlace,
  colors,
  route = false,
  routeLine = true,
  label = 'Карта России',
}: {
  regions?: Region[];
  markers?: MapMarker[];
  onRegion?: (code: string) => void;
  onPlace?: (place: Place) => void;
  colors?: Record<string, string>;
  route?: boolean;
  routeLine?: boolean;
  label?: string;
}) {
  const geo = useApi<RegionMapData>('/regions.map.json');
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [hover, setHover] = useState('');
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const visibleMarkers = useMemo(() => {
    const points = new Map<string, MapMarker>();
    markers.forEach((place, index) => {
      const key =
        route && !routeLine
          ? `stop:${place.id ?? index}`
          : place.place_id || `${place.latitude},${place.longitude}`;
      points.set(key, place);
    });
    return points;
  }, [markers, route, routeLine]);
  const active = activeKey ? visibleMarkers.get(activeKey) : undefined;
  useEffect(() => {
    if (activeKey && !active) setActiveKey(null);
  }, [activeKey, active]);
  const gridId = useId();
  const clipId = useId();
  const drag = useRef<{ x: number; y: number; px: number; py: number; moved: boolean } | null>(
    null,
  );
  const pointers = useRef(new Map<number, Point>());
  const pinch = useRef<{
    distance: number;
    midpoint: Point;
    zoom: number;
    pan: Point;
  } | null>(null);
  const suppressTap = useRef(false);
  const generated = useMemo(() => {
    if (!geo.data) return null;
    const source = geo.data.projection;
    const projection = geoConicConformal()
      .parallels(source.parallels)
      .rotate(source.rotate)
      .center(source.center)
      .scale(source.scale)
      .translate(source.translate);
    return { projection, features: geo.data.regions };
  }, [geo.data]);
  const routeMask = useMemo(
    () => (generated && route && routeLine !== false ? buildRouteMask(generated.features) : null),
    [generated, route, routeLine],
  );
  const names = useMemo(
    () => new Map(regions?.map((r) => [normalizeRegionCode(r.region_code), r.name])),
    [regions],
  );
  const routePath = useMemo(() => {
    if (!route || routeLine === false || !generated) return null;
    const points = markers
      .map((p) => generated.projection([p.longitude, p.latitude]))
      .filter((point): point is Point => point !== null);
    return buildRoutePath(points, routeMask) || null;
  }, [generated, markers, route, routeLine, routeMask]);
  if (geo.isPending) return <Loading />;
  if (geo.error) return <Failure error={geo.error} retry={() => void geo.refetch()} />;
  const routeStops =
    route && !routeLine
      ? markers.map((place, index) => ({
          place,
          index,
          point: generated!.projection([place.longitude, place.latitude]),
        }))
      : [];
  function changeZoom(next: number) {
    setZoom(Math.min(6, Math.max(1, next)));
    if (next <= 1) setPan({ x: 0, y: 0 });
  }
  function clampPan(x: number, y: number, scale: number) {
    return {
      x: Math.max((-WIDTH * (scale - 1)) / 2, Math.min((WIDTH * (scale - 1)) / 2, x)),
      y: Math.max((-HEIGHT * (scale - 1)) / 2, Math.min((HEIGHT * (scale - 1)) / 2, y)),
    };
  }
  function startPinch() {
    const [first, second] = [...pointers.current.values()];
    if (!first || !second) return;
    pinch.current = {
      distance: Math.hypot(second[0] - first[0], second[1] - first[1]),
      midpoint: [(first[0] + second[0]) / 2, (first[1] + second[1]) / 2],
      zoom,
      pan: [pan.x, pan.y],
    };
    drag.current = null;
    suppressTap.current = true;
  }
  return (
    <div className="russia-map-wrap">
      <div className="vector-map-controls">
        <button
          className="icon-button"
          aria-label="Приблизить карту"
          disabled={zoom >= 6}
          onClick={() => changeZoom(zoom * 1.35)}
        >
          <Plus size={19} />
        </button>
        <button
          className="icon-button"
          aria-label="Отдалить карту"
          disabled={zoom <= 1}
          onClick={() => changeZoom(zoom / 1.35)}
        >
          <Minus size={19} />
        </button>
        <button
          className="icon-button"
          aria-label="Показать всю Россию"
          onClick={() => {
            setZoom(1);
            setPan({ x: 0, y: 0 });
          }}
        >
          <LocateFixed size={19} />
        </button>
      </div>
      <svg
        className={`russia-map ${zoom > 1 ? 'is-zoomed' : ''}`}
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        aria-label={label}
        role="group"
        onPointerDown={(e) => {
          if (e.pointerType === 'touch') {
            if (!pointers.current.size) suppressTap.current = false;
            pointers.current.set(e.pointerId, [e.clientX, e.clientY]);
            if (pointers.current.size === 2) {
              for (const id of pointers.current.keys()) e.currentTarget.setPointerCapture(id);
              startPinch();
            } else if (pointers.current.size === 1 && zoom > 1)
              drag.current = { x: e.clientX, y: e.clientY, px: pan.x, py: pan.y, moved: false };
            return;
          }
          suppressTap.current = false;
          if (zoom > 1)
            drag.current = { x: e.clientX, y: e.clientY, px: pan.x, py: pan.y, moved: false };
        }}
        onPointerMove={(e) => {
          if (e.pointerType === 'touch' && pointers.current.has(e.pointerId)) {
            pointers.current.set(e.pointerId, [e.clientX, e.clientY]);
            if (pointers.current.size >= 2 && pinch.current) {
              const [first, second] = [...pointers.current.values()];
              const initial = pinch.current;
              const distance = Math.hypot(second[0] - first[0], second[1] - first[1]);
              const midpoint: Point = [(first[0] + second[0]) / 2, (first[1] + second[1]) / 2];
              const rect = e.currentTarget.getBoundingClientRect();
              const ratio = WIDTH / rect.width;
              const center: Point = [rect.left + rect.width / 2, rect.top + rect.height / 2];
              const nextZoom = Math.min(
                6,
                Math.max(1, (initial.zoom * distance) / Math.max(1, initial.distance)),
              );
              const scale = nextZoom / initial.zoom;
              const nextPan = clampPan(
                initial.pan[0] * scale +
                  (midpoint[0] - initial.midpoint[0]) * ratio +
                  (initial.midpoint[0] - center[0]) * ratio * (1 - scale),
                initial.pan[1] * scale +
                  (midpoint[1] - initial.midpoint[1]) * ratio +
                  (initial.midpoint[1] - center[1]) * ratio * (1 - scale),
                nextZoom,
              );
              setZoom(nextZoom);
              setPan(nextPan);
              return;
            }
          }
          if (!drag.current) return;
          const ratio = WIDTH / e.currentTarget.getBoundingClientRect().width;
          const dx = e.clientX - drag.current.x,
            dy = e.clientY - drag.current.y;
          if (Math.abs(dx) + Math.abs(dy) > 4 && !drag.current.moved) {
            drag.current.moved = true;
            suppressTap.current = true;
            e.currentTarget.setPointerCapture(e.pointerId);
          }
          setPan(clampPan(drag.current.px + dx * ratio, drag.current.py + dy * ratio, zoom));
        }}
        onPointerUp={(e) => {
          if (e.pointerType === 'touch') {
            pointers.current.delete(e.pointerId);
            pinch.current = null;
            if (pointers.current.size === 1) {
              const [x, y] = pointers.current.values().next().value as Point;
              drag.current = zoom > 1 ? { x, y, px: pan.x, py: pan.y, moved: true } : null;
            }
          }
          if (!pointers.current.size)
            setTimeout(() => {
              drag.current = null;
            }, 0);
        }}
        onPointerCancel={(e) => {
          pointers.current.delete(e.pointerId);
          pinch.current = null;
          drag.current = null;
        }}
        onClickCapture={(e) => {
          if (suppressTap.current) {
            e.preventDefault();
            e.stopPropagation();
          }
        }}
      >
        <title>{label}</title>
        <defs>
          <pattern id={gridId} width="40" height="40" patternUnits="userSpaceOnUse">
            <path d="M 40 0 L 0 0 0 40" fill="none" stroke="currentColor" strokeOpacity=".035" />
          </pattern>
          <clipPath id={clipId}>
            <rect width={WIDTH} height={HEIGHT} />
          </clipPath>
        </defs>
        <rect width={WIDTH} height={HEIGHT} fill={`url(#${gridId})`} />
        <g clipPath={`url(#${clipId})`}>
          <g
            transform={`translate(${WIDTH / 2 + pan.x} ${HEIGHT / 2 + pan.y}) scale(${zoom}) translate(${-WIDTH / 2} ${-HEIGHT / 2})`}
          >
            {generated?.features.map((f) => {
              const regionId = normalizeRegionCode(f.id);
              const regionName = names.get(regionId) || regionId;
              return (
                <path
                  key={f.id}
                  d={f.d}
                  fill={colors?.[regionId] || mapColors.empty}
                  className="map-region"
                  strokeWidth={0.9 / zoom}
                  tabIndex={onRegion ? 0 : undefined}
                  role={onRegion ? 'button' : undefined}
                  aria-label={regionName}
                  onMouseEnter={() => setHover(regionName)}
                  onMouseLeave={() => setHover('')}
                  onFocus={() => setHover(regionName)}
                  onBlur={() => setHover('')}
                  onClick={() => {
                    if (!drag.current?.moved) onRegion?.(regionId);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      onRegion?.(regionId);
                    }
                  }}
                >
                  <title>{regionName}</title>
                </path>
              );
            })}
            {routePath && (
              <>
                <path
                  className="map-route-glow"
                  d={routePath}
                  fill="none"
                  strokeWidth={7 / zoom}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  pointerEvents="none"
                />
                <path
                  className="map-route-line"
                  d={routePath}
                  fill="none"
                  strokeWidth={2 / zoom}
                  strokeDasharray={`${6 / zoom} ${5 / zoom}`}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  pointerEvents="none"
                  style={{ '--route-dash': `${11 / zoom}px` } as CSSProperties}
                />
              </>
            )}
            {routeStops.slice(1).map((stop, index) => {
              const from = routeStops[index].point;
              const to = stop.point;
              if (!from || !to) return null;
              const dx = to[0] - from[0];
              const dy = to[1] - from[1];
              const length = Math.hypot(dx, dy);
              if (length < 1) return null;
              const ux = dx / length;
              const uy = dy / length;
              const offset = Math.min(14 / zoom, length / 4);
              const arrowX = from[0] + dx * 0.65;
              const arrowY = from[1] + dy * 0.65;
              const arrowSize = 6 / zoom;
              return (
                <g
                  key={`${routeStops[index].place.id ?? index}-${stop.place.id ?? stop.index}`}
                  pointerEvents="none"
                >
                  <line
                    x1={from[0] + ux * offset}
                    y1={from[1] + uy * offset}
                    x2={to[0] - ux * offset}
                    y2={to[1] - uy * offset}
                    stroke="#e6c384"
                    strokeWidth={2 / zoom}
                    strokeDasharray={`${5 / zoom} ${4 / zoom}`}
                    strokeLinecap="round"
                    opacity=".9"
                  />
                  <path
                    d={`M ${arrowX + ux * arrowSize} ${arrowY + uy * arrowSize}
                  L ${arrowX - ux * arrowSize - uy * arrowSize * 0.7} ${arrowY - uy * arrowSize + ux * arrowSize * 0.7}
                  L ${arrowX - ux * arrowSize + uy * arrowSize * 0.7} ${arrowY - uy * arrowSize - ux * arrowSize * 0.7} Z`}
                    fill="#e6c384"
                    stroke="#0a0d17"
                    strokeWidth={1 / zoom}
                  />
                </g>
              );
            })}
            {[...visibleMarkers].map(([key, p], index) => {
              const xy = generated!.projection([p.longitude, p.latitude]);
              if (!xy) return null;
              return (
                <g
                  className="map-marker"
                  key={key}
                  transform={`translate(${xy[0]},${xy[1]})`}
                  role="button"
                  tabIndex={0}
                  aria-label={route && !routeLine ? `${index + 1}. ${p.name}` : p.name}
                  onClick={() => {
                    if (!drag.current?.moved) setActiveKey(key);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      setActiveKey(key);
                    }
                  }}
                >
                  <circle r={(route && !routeLine ? 17 : 9) / zoom} fill="transparent" />
                  {route && !routeLine ? (
                    <>
                      <circle
                        r={12 / zoom}
                        fill="#e6c384"
                        stroke="#0a0d17"
                        strokeWidth={2 / zoom}
                      />
                      <text
                        textAnchor="middle"
                        dominantBaseline="central"
                        fill="#0a0d17"
                        fontSize={11 / zoom}
                        fontWeight="800"
                        pointerEvents="none"
                      >
                        {index + 1}
                      </text>
                    </>
                  ) : (
                    <circle r={4 / zoom} fill="#f4f6ff" stroke="#2745c4" strokeWidth={1.5 / zoom} />
                  )}
                  <title>{p.name}</title>
                </g>
              );
            })}
          </g>
        </g>
      </svg>
      <div className="map-hover" aria-live="polite">
        {hover ||
          (onRegion
            ? 'Выберите регион, чтобы узнать больше'
            : 'Наведите на регион или выберите город')}
      </div>
      {active && (
        <div className="map-place-popup">
          <button
            className="icon-button"
            aria-label="Закрыть локацию"
            onClick={() => setActiveKey(null)}
          >
            <X size={15} />
          </button>
          <strong>{active.name}</strong>
          {active.visited_on && <small>{date(active.visited_on)}</small>}
          {onPlace && (
            <button
              className="text-button"
              onClick={() => {
                onPlace(active);
                setActiveKey(null);
              }}
            >
              {route ? 'Добавить в маршрут' : 'Добавить посещение'}
            </button>
          )}
        </div>
      )}
      <div className="map-orientation" aria-hidden="true">
        С<span>↑</span>
      </div>
    </div>
  );
}
export function TravelMap({
  onAdd,
  route,
  routeLine = true,
}: {
  onAdd: (p: Place) => void;
  route?: Visit[];
  routeLine?: boolean;
}) {
  const [until, setUntil] = useState('');
  const [mode, setMode] = useState('regions');
  const [selected, setSelected] = useState<string | null>(null);
  const routePlanning = route !== undefined;
  const data = useApi<MapData>(`/map${until ? `?until=${until}` : ''}`);
  const cities = useQuery({
    queryKey: ['region-cities', selected],
    queryFn: ({ signal }) => all<Place>(`/places?region=${selected}&kind=city`, 500, signal),
    enabled: !!selected,
  });
  const landmarks = useQuery({
    queryKey: ['region-landmarks', selected],
    queryFn: ({ signal }) => all<Place>(`/places?region=${selected}&kind=landmark`, 500, signal),
    enabled: !!selected,
  });
  const colors = useMemo(() => {
    const result: Record<string, string> = {};
    if (!data.data) return result;
    const source = route || data.data.timeline;
    const cityCounts = new Map<string, number>();
    for (const region of data.data.regions) {
      const regionCode = normalizeRegionCode(region.region_code);
      const cities = new Set(
        source
          .filter((p) => normalizeRegionCode(p.region_code) === regionCode)
          .map((p) => p.city_id || (p.kind === 'city' ? p.place_id : null))
          .filter(Boolean),
      );
      cityCounts.set(regionCode, cities.size);
    }
    const max = Math.max(1, ...cityCounts.values());
    for (const region of data.data.regions) {
      const regionCode = normalizeRegionCode(region.region_code);
      const count = cityCounts.get(regionCode) || 0;
      if (!count) {
        result[regionCode] = mapColors.empty;
        continue;
      }
      const alpha = 0.25 + 0.75 * (count / max);
      result[regionCode] = `rgba(111, 139, 240, ${alpha.toFixed(2)})`;
    }
    return result;
  }, [data.data, route]);
  if (data.isPending) return <Loading />;
  if (data.error) return <Failure error={data.error} retry={() => void data.refetch()} />;
  const markers = route || data.data.timeline;
  const region = data.data.regions.find((r) => normalizeRegionCode(r.region_code) === selected);
  const visitedCities = new Set(
    markers.map((p) => p.city_id || (p.kind === 'city' ? p.place_id : null)).filter(Boolean),
  );
  const visitedLandmarks = new Set(
    markers
      .filter((p) => p.kind === 'landmark')
      .map((p) => p.place_id)
      .filter(Boolean),
  );
  return (
    <section className="panel map-panel">
      <div className="map-toolbar">
        <div className="segmented">
          <button
            className={mode === 'regions' ? 'selected' : ''}
            onClick={() => setMode('regions')}
          >
            Регионы
          </button>
          <button
            className={mode === (routePlanning ? 'cities' : 'landmarks') ? 'selected' : ''}
            onClick={() => setMode(routePlanning ? 'cities' : 'landmarks')}
          >
            {routePlanning ? 'Локации маршрута' : 'Локации'}
          </button>
        </div>
        {!routePlanning && (
          <div className="map-date">
            <label htmlFor="map-until">Карта на дату</label>
            <input
              id="map-until"
              type="date"
              value={until}
              max={today()}
              onChange={(e) => setUntil(e.target.value)}
            />
            {until && (
              <button className="text-button" onClick={() => setUntil('')}>
                Сегодня
              </button>
            )}
          </div>
        )}
      </div>
      <RussiaMap
        regions={data.data.regions}
        markers={
          routePlanning
            ? markers
            : mode === 'landmarks'
              ? markers.filter((p) => p.kind === 'landmark')
              : []
        }
        colors={colors}
        onRegion={setSelected}
        onPlace={onAdd}
        route={routePlanning}
        routeLine={routeLine}
      />
      <div className="map-footer">
        <div className="map-legend">
          {routePlanning ? (
            <>
              <span className="route-map-hint">
                Номера показывают порядок остановок, стрелки ведут к следующей точке
              </span>
              <span>
                <i style={{ background: mapColors.empty }} />
                Вне маршрута
              </span>
              <span>
                <i className="map-legend-scale" />
                Чем больше городов в маршруте, тем насыщеннее цвет
              </span>
            </>
          ) : (
            <>
              <span>
                <i style={{ background: mapColors.empty }} />
                Города и регионы, где вы ещё не были
              </span>
              <span>
                <i className="map-legend-scale" />
                Чем больше городов вы посетили, тем насыщеннее цвет
              </span>
            </>
          )}
        </div>
      </div>
      {region && (
        <div className="region-inspector">
          <div className="panel-heading">
            <div>
              <h3>{region.name}</h3>
              <small>{region.district}</small>
            </div>
            <button
              className="icon-button"
              aria-label="Закрыть регион"
              onClick={() => setSelected(null)}
            >
              <X />
            </button>
          </div>
          {cities.isPending || landmarks.isPending ? (
            <Loading />
          ) : cities.error || landmarks.error ? (
            <Failure
              error={cities.error || landmarks.error}
              retry={() => {
                void cities.refetch();
                void landmarks.refetch();
              }}
            />
          ) : (
            <div className="region-location-groups">
              <div>
                <h4>Города</h4>
                <div className="region-cities">
                  {cities.data?.map((p) => (
                    <button
                      key={p.place_id}
                      className={`region-city ${visitedCities.has(p.place_id) ? 'is-visited' : ''}`}
                      onClick={() => onAdd(p)}
                    >
                      <MapPin size={16} />
                      {p.name}
                      <span>
                        {routePlanning
                          ? visitedCities.has(p.place_id)
                            ? 'В маршруте'
                            : 'Добавить в маршрут'
                          : visitedCities.has(p.place_id)
                            ? 'В дневнике'
                            : 'Уже были здесь?'}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <h4>Локации</h4>
                <div className="region-cities">
                  {landmarks.data?.map((p) => (
                    <button
                      key={p.place_id}
                      className={`region-city ${visitedLandmarks.has(p.place_id) ? 'is-visited' : ''}`}
                      onClick={() => onAdd(p)}
                    >
                      <MapPin size={16} />
                      {p.name}
                      <span>
                        {routePlanning
                          ? visitedLandmarks.has(p.place_id)
                            ? 'В маршруте'
                            : 'Добавить в маршрут'
                          : visitedLandmarks.has(p.place_id)
                            ? 'В дневнике'
                            : 'Добавить'}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}
          {!cities.isPending &&
            !landmarks.isPending &&
            !cities.data?.length &&
            !landmarks.data?.length && (
              <p className="muted">В этом регионе ещё нет локаций в каталоге</p>
            )}
        </div>
      )}
    </section>
  );
}
