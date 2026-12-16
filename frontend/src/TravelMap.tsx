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
  empty: '#294e50',
  green: '#62b878',
  greenStrong: '#9bda91',
  visited: '#62866d',
  cities: '#62b878',
  many: '#9bda91',
  friend: '#73a6b0',
  common: '#b59ac7',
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

/** Плавно перестраиваем линию маршрута при изменении порядка остановок. */
function useAnimatedPoints(target: Point[], duration = 520): Point[] {
  const [points, setPoints] = useState<Point[]>(target);
  const current = useRef<Point[]>(target);
  const frame = useRef<number | null>(null);
  useEffect(() => {
    if (frame.current !== null) cancelAnimationFrame(frame.current);
    const from = current.current;
    const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    const unchanged =
      from.length === target.length &&
      target.every(([x, y], index) => x === from[index][0] && y === from[index][1]);
    if (!target.length || from.length !== target.length || unchanged || reduceMotion) {
      current.current = target;
      setPoints(target);
      return;
    }
    const start = performance.now();
    const tick = (now: number) => {
      const progress = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      const next = target.map(([x, y], index) => {
        const [previousX, previousY] = from[index];
        return [previousX + (x - previousX) * eased, previousY + (y - previousY) * eased] as Point;
      });
      current.current = next;
      setPoints(next);
      if (progress < 1) frame.current = requestAnimationFrame(tick);
    };
    frame.current = requestAnimationFrame(tick);
    return () => {
      if (frame.current !== null) cancelAnimationFrame(frame.current);
    };
  }, [target, duration]);
  return points;
}

/** Слегка извилистая кривая через остановки; за границы страны её обрезает SVG clipPath. */
function curvedRoutePath(points: Point[]): string {
  if (points.length < 2) return '';
  const clamp = (value: number, max: number) => Math.max(0, Math.min(max, value));
  const parts = [`M ${points[0][0].toFixed(3)},${points[0][1].toFixed(3)}`];
  for (let index = 0; index < points.length - 1; index += 1) {
    const [x1, y1] = points[index];
    const [x2, y2] = points[index + 1];
    const dx = x2 - x1;
    const dy = y2 - y1;
    const length = Math.hypot(dx, dy);
    if (length < 0.001) {
      parts.push(`L ${x2.toFixed(3)},${y2.toFixed(3)}`);
      continue;
    }
    const normalX = -dy / length;
    const normalY = dx / length;
    const bend = Math.min(30, length * 0.14) * (index % 2 === 0 ? 1 : -1);
    const control1X = clamp(x1 + dx * 0.33 + normalX * bend, WIDTH);
    const control1Y = clamp(y1 + dy * 0.33 + normalY * bend, HEIGHT);
    const control2X = clamp(x1 + dx * 0.67 + normalX * bend, WIDTH);
    const control2Y = clamp(y1 + dy * 0.67 + normalY * bend, HEIGHT);
    parts.push(
      `C ${control1X.toFixed(3)},${control1Y.toFixed(3)} ${control2X.toFixed(3)},${control2Y.toFixed(3)} ${x2.toFixed(3)},${y2.toFixed(3)}`,
    );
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
  label = 'Карта России',
}: {
  regions?: Region[];
  markers?: MapMarker[];
  onRegion?: (code: string) => void;
  onPlace?: (place: Place) => void;
  colors?: Record<string, string>;
  route?: boolean;
  label?: string;
}) {
  const geo = useApi<RegionMapData>('/regions.map.json');
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [hover, setHover] = useState('');
  const [active, setActive] = useState<MapMarker | null>(null);
  const gridId = useId();
  const clipId = useId();
  const routeClipId = useId();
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
  const names = useMemo(
    () => new Map(regions?.map((r) => [normalizeRegionCode(r.region_code), r.name])),
    [regions],
  );
  const routePoints = useMemo(() => {
    if (!route || !generated) return [];
    return markers
      .map((p) => generated.projection([p.longitude, p.latitude]))
      .filter((point): point is Point => point !== null);
  }, [generated, markers, route]);
  const animatedRoute = useAnimatedPoints(routePoints);
  if (geo.isPending) return <Loading />;
  if (geo.error) return <Failure error={geo.error} retry={() => void geo.refetch()} />;
  const unique = [
    ...new Map(markers.map((p) => [p.place_id || `${p.latitude},${p.longitude}`, p])).values(),
  ];
  const routePath = route && animatedRoute.length > 1 ? curvedRoutePath(animatedRoute) : null;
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
            }
            else if (pointers.current.size === 1 && zoom > 1)
              drag.current = { x: e.clientX, y: e.clientY, px: pan.x, py: pan.y, moved: false };
            return;
          }
          suppressTap.current = false;
          if (zoom > 1) drag.current = { x: e.clientX, y: e.clientY, px: pan.x, py: pan.y, moved: false };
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
              const nextZoom = Math.min(6, Math.max(1, initial.zoom * distance / Math.max(1, initial.distance)));
              const scale = nextZoom / initial.zoom;
              const nextPan = clampPan(
                initial.pan[0] * scale + (midpoint[0] - initial.midpoint[0]) * ratio +
                  (initial.midpoint[0] - center[0]) * ratio * (1 - scale),
                initial.pan[1] * scale + (midpoint[1] - initial.midpoint[1]) * ratio +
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
          if (!pointers.current.size) setTimeout(() => { drag.current = null; }, 0);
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
          <clipPath id={routeClipId}>
            {generated?.features.map((f) => (
              <path key={f.id} d={f.d} />
            ))}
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
              <g clipPath={`url(#${routeClipId})`}>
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
              </g>
            )}
            {unique.map((p) => {
              const xy = generated!.projection([p.longitude, p.latitude]);
              if (!xy) return null;
              return (
                <g
                  className="map-marker"
                  key={p.place_id || `${p.latitude},${p.longitude}`}
                  transform={`translate(${xy[0]},${xy[1]})`}
                  role="button"
                  tabIndex={0}
                  aria-label={p.name}
                  onClick={() => {
                    if (!drag.current?.moved) setActive(p);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      setActive(p);
                    }
                  }}
                >
                  <circle r={9 / zoom} fill="transparent" />
                  <circle r={4 / zoom} fill="#eff5d4" stroke="#193b32" strokeWidth={1.5 / zoom} />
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
            onClick={() => setActive(null)}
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
                setActive(null);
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
export function TravelMap({ onAdd, route }: { onAdd: (p: Place) => void; route?: Visit[] }) {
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
      result[regionCode] = `rgba(98, 184, 120, ${alpha.toFixed(2)})`;
    }
    return result;
  }, [data.data, route]);
  if (data.isPending) return <Loading />;
  if (data.error) return <Failure error={data.error} retry={() => void data.refetch()} />;
  const markers = route || data.data.timeline;
  const region = data.data.regions.find(
    (r) => normalizeRegionCode(r.region_code) === selected,
  );
  const visitedCities = new Set(
    markers.map((p) => p.city_id || (p.kind === 'city' ? p.place_id : null)).filter(Boolean),
  );
  const visitedLandmarks = new Set(
    markers.filter((p) => p.kind === 'landmark').map((p) => p.place_id).filter(Boolean),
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
        markers={routePlanning ? markers : mode === 'landmarks' ? markers.filter((p) => p.kind === 'landmark') : []}
        colors={colors}
        onRegion={setSelected}
        onPlace={onAdd}
        route={routePlanning}
      />
      <div className="map-footer">
        <div className="map-legend">
          {routePlanning ? (
            <>
              <span><i style={{ background: mapColors.empty }} />Вне маршрута</span>
              <span><i className="map-legend-scale" />Больше городов в маршруте → насыщеннее</span>
            </>
          ) : (
            <>
              <span><i style={{ background: mapColors.empty }} />Нет посещённых городов</span>
              <span><i className="map-legend-scale" />Больше городов → насыщеннее</span>
            </>
          )}
        </div>
        <MapAttribution />
      </div>
      {region && (
        <div className="region-inspector">
          <div className="panel-heading">
            <div>
              <h3>{region.name}</h3>
              <small>
                {region.district}
              </small>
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
                          ? visitedCities.has(p.place_id) ? 'В маршруте' : 'Добавить в маршрут'
                          : visitedCities.has(p.place_id) ? 'В дневнике' : 'Добавить'}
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
                          ? visitedLandmarks.has(p.place_id) ? 'В маршруте' : 'Добавить в маршрут'
                          : visitedLandmarks.has(p.place_id) ? 'В дневнике' : 'Добавить'}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}
          {!cities.isPending && !landmarks.isPending && !cities.data?.length && !landmarks.data?.length && (
            <p className="muted">
              В этом регионе ещё нет локаций в каталоге.
            </p>
          )}
        </div>
      )}
    </section>
  );
}
export function MapAttribution() {
  return (
    <small className="map-attribution">
      Границы:{' '}
      <a href="https://www.naturalearthdata.com/" target="_blank" rel="noreferrer">
        Natural Earth
      </a>
      . Города:{' '}
      <a href="https://github.com/hflabs/city" target="_blank" rel="noreferrer">
        HFLabs
      </a>{' '}
      (
      <a href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noreferrer">
        CC BY-SA 4.0
      </a>
      ).
    </small>
  );
}
