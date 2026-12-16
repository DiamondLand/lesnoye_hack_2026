import { useEffect, useMemo, useRef, useState, useId } from 'react';
import type { CSSProperties } from 'react';
import { geoArea, geoConicConformal, geoPath } from 'd3-geo';
import type { FeatureCollection, Feature } from 'geojson';
import { LocateFixed, MapPin, Minus, Plus, X } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { all, useApi, date, today } from './api';
import type { MapData, Place, Region, Visit } from './types';
import { Failure, Loading } from './ui';

const WIDTH = 1200,
  HEIGHT = 630;
export const mapColors = {
  empty: '#375e66',
  visited: '#719f68',
  cities: '#addb82',
  many: '#d4ed9b',
  friend: '#7cbdd8',
  common: '#c7a6eb',
};
/** D3 uses clockwise outer rings. Normalize GeoJSON independently of source winding. */
function normalized(feature: Feature): Feature {
  const geometry = feature.geometry;
  if (geometry.type === 'Polygon' || geometry.type === 'MultiPolygon') {
    const polygons = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates;
    const coordinates = polygons.map((p) =>
      geoArea({ type: 'Polygon', coordinates: p }) > 2 * Math.PI
        ? p.map((r) => [...r].reverse())
        : p,
    );
    return {
      ...feature,
      geometry:
        geometry.type === 'Polygon'
          ? { type: 'Polygon', coordinates: coordinates[0] }
          : { type: 'MultiPolygon', coordinates },
    };
  }
  return feature;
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

/** Слегка извилистая кривая через остановки, не выходящая за пределы карты. */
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
  const geo = useApi<FeatureCollection>('/regions.geojson');
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [hover, setHover] = useState('');
  const [active, setActive] = useState<MapMarker | null>(null);
  const gridId = useId();
  const clipId = useId();
  const drag = useRef<{ x: number; y: number; px: number; py: number; moved: boolean } | null>(
    null,
  );
  const generated = useMemo(() => {
    if (!geo.data) return null;
    const normalizedGeo: FeatureCollection = {
      ...geo.data,
      features: geo.data.features.map(normalized),
    };
    const projection = geoConicConformal()
      .parallels([50, 70])
      .rotate([-100, 0])
      .center([0, 60])
      .fitExtent(
        [
          [24, 24],
          [WIDTH - 24, HEIGHT - 24],
        ],
        normalizedGeo,
      );
    const path = geoPath(projection);
    return {
      projection,
      path,
      features: normalizedGeo.features.map((f) => ({ id: String(f.id), d: path(f) || '' })),
    };
  }, [geo.data]);
  const names = useMemo(() => new Map(regions?.map((r) => [r.region_code, r.name])), [regions]);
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
          if (zoom <= 1) return;
          drag.current = { x: e.clientX, y: e.clientY, px: pan.x, py: pan.y, moved: false };
        }}
        onPointerMove={(e) => {
          if (!drag.current) return;
          const ratio = WIDTH / e.currentTarget.getBoundingClientRect().width;
          const dx = e.clientX - drag.current.x,
            dy = e.clientY - drag.current.y;
          if (Math.abs(dx) + Math.abs(dy) > 4 && !drag.current.moved) {
            drag.current.moved = true;
            e.currentTarget.setPointerCapture(e.pointerId);
          }
          setPan({
            x: Math.max(
              (-WIDTH * (zoom - 1)) / 2,
              Math.min((WIDTH * (zoom - 1)) / 2, drag.current.px + dx * ratio),
            ),
            y: Math.max(
              (-HEIGHT * (zoom - 1)) / 2,
              Math.min((HEIGHT * (zoom - 1)) / 2, drag.current.py + dy * ratio),
            ),
          });
        }}
        onPointerUp={() => {
          setTimeout(() => {
            drag.current = null;
          }, 0);
        }}
        onPointerCancel={() => {
          drag.current = null;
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
            {generated?.features.map((f) => (
              <path
                key={f.id}
                d={f.d}
                fill={colors?.[f.id] || mapColors.empty}
                className="map-region"
                strokeWidth={0.9 / zoom}
                tabIndex={onRegion ? 0 : undefined}
                role={onRegion ? 'button' : undefined}
                aria-label={`${names.get(f.id) || f.id}${regions?.find((r) => r.region_code === f.id)?.visited ? ', посещён' : ''}`}
                onMouseEnter={() => setHover(names.get(f.id) || f.id)}
                onMouseLeave={() => setHover('')}
                onFocus={() => setHover(names.get(f.id) || f.id)}
                onBlur={() => setHover('')}
                onClick={() => {
                  if (!drag.current?.moved) onRegion?.(f.id);
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    onRegion?.(f.id);
                  }
                }}
              >
                <title>{names.get(f.id) || f.id}</title>
              </path>
            ))}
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
            aria-label="Закрыть место"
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
              Добавить посещение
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
  const data = useApi<MapData>(`/map${until ? `?until=${until}` : ''}`);
  const places = useQuery({
    queryKey: ['region-places', selected],
    queryFn: ({ signal }) => all<Place>(`/places?region=${selected}&kind=city`, 500, signal),
    enabled: !!selected,
  });
  const colors = useMemo(() => {
    const result: Record<string, string> = {};
    if (!data.data) return result;
    const source = route || data.data.timeline;
    const opened = new Set(source.map((p) => p.region_code));
    for (const region of data.data.regions) {
      const cities = new Set(
        source
          .filter((p) => p.region_code === region.region_code)
          .map((p) => p.city_id || (p.kind === 'city' ? p.place_id : null))
          .filter(Boolean),
      );
      result[region.region_code] =
        cities.size >= 3
          ? mapColors.many
          : cities.size
            ? mapColors.cities
            : opened.has(region.region_code)
              ? mapColors.visited
              : mapColors.empty;
    }
    return result;
  }, [data.data, route]);
  if (data.isPending) return <Loading />;
  if (data.error) return <Failure error={data.error} retry={() => void data.refetch()} />;
  const markers = route || data.data.timeline;
  const region = data.data.regions.find((r) => r.region_code === selected);
  const visitedCities = new Set(
    markers.map((p) => p.city_id || (p.kind === 'city' ? p.place_id : null)).filter(Boolean),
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
          <button className={mode === 'cities' ? 'selected' : ''} onClick={() => setMode('cities')}>
            Посещённые места
          </button>
        </div>
        {!route && (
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
        markers={mode === 'cities' || route ? markers : []}
        colors={colors}
        onRegion={setSelected}
        onPlace={onAdd}
        route={!!route}
      />
      <div className="map-footer">
        <div className="map-legend">
          <span>
            <i style={{ background: mapColors.empty }} />
            Не посещены
          </span>
          <span>
            <i style={{ background: mapColors.visited }} />
            Регион открыт
          </span>
          <span>
            <i style={{ background: mapColors.cities }} />
            1–2 города
          </span>
          <span>
            <i style={{ background: mapColors.many }} />
            3+ города
          </span>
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
                {region.first_visit ? ` · Первое посещение ${date(region.first_visit)}` : ''}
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
          {places.isPending ? (
            <Loading />
          ) : places.error ? (
            <Failure error={places.error} retry={() => void places.refetch()} />
          ) : (
            <div className="region-cities">
              {places.data?.map((p) => (
                <button
                  key={p.place_id}
                  className={`region-city ${visitedCities.has(p.place_id) ? 'is-visited' : ''}`}
                  onClick={() => onAdd(p)}
                >
                  <MapPin size={16} />
                  {p.name}
                  <span>{visitedCities.has(p.place_id) ? 'Посещён' : 'Я здесь был'}</span>
                </button>
              ))}
            </div>
          )}
          {!places.isPending && !places.data?.length && (
            <p className="muted">
              В каталоге пока нет городов этого региона. Добавьте свою точку через «Я здесь был».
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
