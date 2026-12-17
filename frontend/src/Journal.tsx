import { Fragment, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  ArrowUpRight,
  GripVertical,
  MapPin,
  Pencil,
  Plus,
  Star,
  Trash2,
} from 'lucide-react';
import { api, date, refresh, send, useAll, useApi } from './api';
import type { Place, Route, Trip, Visit } from './types';
import type { VisitSeed } from './VisitEditor';
import { Empty, Failure, Loading, Modal, ProtectedImage, useAction, useNotice } from './ui';
import { TravelMap } from './TravelMap';
import { Select } from './Select';
export type AddVisit = (seed?: VisitSeed) => void;
function NearbyStops({
  from,
  to,
  position,
  tripId,
  cities,
  regions,
  existing,
  onAdd,
}: {
  from: Visit;
  to: Visit;
  position: number;
  tripId: number;
  cities: Place[];
  regions: Map<string, string>;
  existing: Set<string>;
  onAdd: AddVisit;
}) {
  const lat = (((from.latitude + to.latitude) / 2) * Math.PI) / 180;
  const scaleX = 111 * Math.cos(lat);
  const dx = (to.longitude - from.longitude) * scaleX;
  const dy = (to.latitude - from.latitude) * 111;
  const distance = Math.hypot(dx, dy);
  const width = Math.min(90, Math.max(25, distance * 0.12));
  const nearby =
    distance < 20
      ? []
      : cities
          .flatMap((city) => {
            if (!city.place_id || existing.has(city.place_id)) return [];
            const x = (city.longitude - from.longitude) * scaleX;
            const y = (city.latitude - from.latitude) * 111;
            const progress = (x * dx + y * dy) / (distance * distance);
            const deviation = Math.abs(x * dy - y * dx) / distance;
            return progress > 0.08 && progress < 0.92 && deviation < width
              ? [{ city, progress, deviation }]
              : [];
          })
          .sort((a, b) => a.deviation - b.deviation)
          .slice(0, 8)
          .sort((a, b) => a.progress - b.progress);
  if (!nearby.length)
    return (
      <div className="route-suggestions muted">
        На участке {from.name} — {to.name} пока нет предложений для остановки
      </div>
    );
  return (
    <details className="route-suggestions">
      <summary>
        Куда заехать между {from.name} и {to.name} <span>{nearby.length} городов</span>
      </summary>
      <p>Это города рядом с маршрутом — возможность проезда нужно проверить отдельно</p>
      <div className="route-suggestion-list">
        {nearby.map(({ city }) => (
          <div key={city.place_id}>
            <span>
              <strong>{city.name}</strong>
              <small>{regions.get(city.region_code) || city.region_code}</small>
            </span>
            <button
              type="button"
              className="text-button"
              onClick={() => onAdd({ place: city, tripId, position })}
            >
              <Plus size={15} /> Заехать
            </button>
          </div>
        ))}
      </div>
    </details>
  );
}
export function VisitCard({
  visit,
  onEdit,
  onOpen,
}: {
  visit: Visit;
  onEdit: AddVisit;
  onOpen?: (v: Visit) => void;
}) {
  return (
    <article
      className={`visit-card panel ${onOpen ? 'is-openable' : ''}`}
      tabIndex={onOpen ? 0 : undefined}
      role={onOpen ? 'button' : undefined}
      onClick={() => onOpen?.(visit)}
      onKeyDown={(event) => {
        if (onOpen && (event.key === 'Enter' || event.key === ' ')) {
          event.preventDefault();
          onOpen(visit);
        }
      }}
    >
      <div className="visit-media">
        {visit.photo_ids.length ? (
          <div className="visit-cover-wrap">
            <ProtectedImage
              className="visit-cover"
              path={`/photos/${visit.photo_ids[0]}`}
              alt={visit.name}
            />
            <span className="visit-media-shade" aria-hidden="true" />
            <span className="visit-photo-count">
              {visit.photo_ids.length} {visit.photo_ids.length === 1 ? 'фото' : 'фото'}
            </span>
          </div>
        ) : (
          <div className="visit-cover no-photo">
            <MapPin size={35} />
            <span>Локация без фото</span>
          </div>
        )}
        {visit.photo_ids.length > 1 && (
          <div className="visit-thumb-rail" aria-hidden="true">
            {visit.photo_ids.slice(1, 4).map((id) => (
              <ProtectedImage key={id} path={`/photos/${id}`} alt="" />
            ))}
            {visit.photo_ids.length > 4 && <span>+{visit.photo_ids.length - 4}</span>}
          </div>
        )}
      </div>
      <div className="visit-copy">
        <div className="visit-eyebrow">
          <time dateTime={visit.visited_on}>{date(visit.visited_on)}</time>
          <span className="visit-location">
            <MapPin size={13} />
            {visit.region_code}
          </span>
        </div>
        <button
          className="title-button"
          onClick={(event) => {
            event.stopPropagation();
            onOpen ? onOpen(visit) : onEdit({ visit });
          }}
        >
          <h3>{visit.name}</h3>
        </button>
        {visit.memory && <p className="line-clamp">{visit.memory}</p>}
        <div className="visit-meta">
          <span>
            {visit.rating ? (
              <>
                <Star size={14} />
                {visit.rating}/5
              </>
            ) : (
              visit.emotions[0] || 'В вашей истории'
            )}
          </span>
          <button
            className="icon-button"
            aria-label={`Редактировать ${visit.name}`}
            onClick={(event) => {
              event.stopPropagation();
              onEdit({ visit });
            }}
          >
            <Pencil size={16} />
          </button>
        </div>
      </div>
    </article>
  );
}
export function VisitDetails({
  visit,
  onClose,
  onEdit,
}: {
  visit: Visit;
  onClose: () => void;
  onEdit: AddVisit;
}) {
  const action = useAction();
  const notice = useNotice();
  return (
    <Modal title={visit.name} onClose={onClose}>
      <div className="form-stack visit-detail">
        <p className="visit-detail-meta">
          {date(visit.visited_on)} · {visit.region_code}
        </p>
        <p className="memory visit-detail-memory">
          {visit.memory || 'Воспоминание пока без заметки'}
        </p>
        <div className="chips">
          {visit.emotions.map((e) => (
            <span key={e}>{e}</span>
          ))}
          {visit.rating && <span>★ {visit.rating} из 5</span>}
        </div>
        <div className="photo-grid visit-detail-photos">
          {visit.photo_ids.map((id) => (
            <ProtectedImage key={id} path={`/photos/${id}`} alt={visit.name} />
          ))}
        </div>
        {action.error && <Failure error={action.error} />}
        <div className="form-footer">
          <button
            className="button danger"
            disabled={action.busy}
            onClick={() => {
              void action.run(async () => {
                await api(`/visits/${visit.id}`, { method: 'DELETE' });
                void refresh();
                notice('Воспоминание стёрто');
                onClose();
              });
            }}
          >
            <Trash2 size={16} />
            Удалить
          </button>
          <button
            className="button primary"
            onClick={() => {
              onClose();
              onEdit({ visit });
            }}
          >
            <Pencil size={16} />
            Редактировать
          </button>
        </div>
      </div>
    </Modal>
  );
}
export function Diary({ onAdd }: { onAdd: AddVisit }) {
  const visits = useAll<Visit>('/visits');
  const [q, setQ] = useState('');
  const [year, setYear] = useState('');
  const [region, setRegion] = useState('');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<Visit | null>(null);
  if (visits.isPending) return <Loading />;
  if (visits.error) return <Failure error={visits.error} retry={() => void visits.refetch()} />;
  const filtered = [...visits.data]
    .reverse()
    .filter(
      (v) =>
        (!year || v.visited_on.startsWith(year)) &&
        (!region || v.region_code === region) &&
        `${v.name} ${v.memory || ''}`.toLowerCase().includes(q.toLowerCase()),
    );
  return (
    <>
      <div className="section-heading">
        <div>
          <h2>Локации, которые стали историей</h2>
          <p>{visits.data.length} записей в вашем дневнике</p>
        </div>
        <button className="button primary" onClick={() => onAdd()}>
          <Plus size={18} />
          Добавить локацию
        </button>
      </div>
      <div className="filters">
        <input
          aria-label="Поиск в дневнике"
          type="search"
          placeholder="Поиск по локации или воспоминанию"
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setPage(1);
          }}
        />
        <Select
          label="Год посещения"
          value={year}
          onChange={(value) => {
            setYear(value);
            setPage(1);
          }}
          options={[
            { value: '', label: 'Все годы' },
            ...[...new Set(visits.data.map((v) => v.visited_on.slice(0, 4)))]
              .sort()
              .reverse()
              .map((y) => ({ value: y, label: y })),
          ]}
        />
        <Select
          label="Регион"
          value={region}
          onChange={(value) => {
            setRegion(value);
            setPage(1);
          }}
          options={[
            { value: '', label: 'Все регионы' },
            ...[...new Set(visits.data.map((v) => v.region_code))]
              .sort()
              .map((r) => ({ value: r, label: r })),
          ]}
        />
      </div>
      {filtered.length ? (
        <div className="card-grid">
          {filtered.slice(0, page * 12).map((v) => (
            <VisitCard key={v.id} visit={v} onEdit={onAdd} onOpen={setSelected} />
          ))}
        </div>
      ) : (
        <Empty
          title={visits.data.length ? 'Ничего не найдено' : 'Здесь будет ваша история'}
          action={
            !visits.data.length && (
              <button className="button primary" onClick={() => onAdd()}>
                Отметить первую локацию
              </button>
            )
          }
        >
          {visits.data.length
            ? 'Измените запрос или фильтры'
            : 'Начните с любимого города или недавней поездки'}
        </Empty>
      )}
      {filtered.length > page * 12 && (
        <button className="button secondary load-more" onClick={() => setPage(page + 1)}>
          Показать ещё
        </button>
      )}
      {selected && (
        <VisitDetails visit={selected} onClose={() => setSelected(null)} onEdit={onAdd} />
      )}
    </>
  );
}
export function TripEditor({
  trip,
  onClose,
  onSaved,
}: {
  trip?: Trip;
  onClose: () => void;
  onSaved?: (id: number) => void;
}) {
  const [title, setTitle] = useState(trip?.title || '');
  const [description, setDescription] = useState(trip?.description || '');
  const action = useAction();
  const notice = useNotice();
  return (
    <Modal title={trip ? 'Изменить путешествие' : 'Новое путешествие'} onClose={onClose}>
      <form
        className="form-stack"
        onSubmit={(e) => {
          e.preventDefault();
          void action.run(async () => {
            const result = await send<Trip>(
              `/trips${trip ? `/${trip.id}` : ''}`,
              { title, description: description || null },
              trip ? 'PATCH' : 'POST',
            );
            void refresh();
            notice(trip ? 'Путешествие обновлено' : 'Путешествие создано');
            onClose();
            onSaved?.(result.id);
          });
        }}
      >
        <label>
          Название
          <input
            autoFocus
            required
            maxLength={150}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Выходные в Карелии"
          />
        </label>
        <label>
          Описание
          <textarea
            rows={4}
            maxLength={5000}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Куда хотите поехать и что хочется увидеть"
          />
        </label>
        {action.error && <Failure error={action.error} />}
        <button className="button primary" disabled={action.busy}>
          {action.busy ? 'Сохраняем…' : 'Сохранить путешествие'}
        </button>
      </form>
    </Modal>
  );
}
export function Trips() {
  const trips = useAll<Trip>('/trips');
  const visits = useAll<Visit>('/visits?include_planned=true');
  const [create, setCreate] = useState(false);
  const [q, setQ] = useState('');
  const navigate = useNavigate();
  if (trips.isPending || visits.isPending) return <Loading />;
  if (trips.error || visits.error)
    return (
      <Failure
        error={trips.error || visits.error}
        retry={() => {
          void trips.refetch();
          void visits.refetch();
        }}
      />
    );
  const filtered = trips.data.filter((t) => t.title.toLowerCase().includes(q.toLowerCase()));
  return (
    <>
      <div className="section-heading">
        <div>
          <h2>Маршруты, которые вы планируете</h2>
          <p>Собирайте локации в путешествия и выстраивайте порядок остановок</p>
        </div>
        <button className="button primary" onClick={() => setCreate(true)}>
          <Plus size={18} />
          Новое путешествие
        </button>
      </div>
      <div className="filters">
        <input
          type="search"
          aria-label="Найти путешествие"
          placeholder="Найти путешествие"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </div>
      {filtered.length ? (
        <div className="card-grid">
          {filtered.map((t) => {
            const route = visits.data.filter((v) => v.trip_id === t.id);
            const photo = route.find((v) => v.photo_ids.length)?.photo_ids[0];
            const plannedOnly = route.length > 0 && route.every((v) => v.planned);
            const realVisit = route.find((v) => !v.planned);
            return (
              <Link className="trip-card panel" to={`/trips/${t.id}`} key={t.id}>
                {photo ? (
                  <ProtectedImage path={`/photos/${photo}`} alt={t.title} />
                ) : (
                  <div className="trip-art">
                    <MapPin size={44} />
                    <span>Новая дорога</span>
                  </div>
                )}
                <div className="trip-copy">
                  <span className="muted">
                    {plannedOnly
                      ? 'Маршрут в планах'
                      : realVisit
                        ? date(realVisit.visited_on)
                        : 'Пока без локаций'}
                  </span>
                  <h3>
                    {t.title}
                    <ArrowUpRight size={20} />
                  </h3>
                  <p className="line-clamp">
                    {t.description || 'Добавьте локации, чтобы спланировать маршрут'}
                  </p>
                  <span className="trip-count">
                    {route.length} локаций в маршруте
                    {route.some((v) => v.photo_ids.length)
                      ? ` · ${route.reduce((n, v) => n + v.photo_ids.length, 0)} фото`
                      : ''}
                  </span>
                </div>
              </Link>
            );
          })}
        </div>
      ) : (
        <Empty
          title={q ? 'Путешествие не найдено' : 'Следующий маршрут — за вами'}
          action={
            <button className="button primary" onClick={() => setCreate(true)}>
              Создать путешествие
            </button>
          }
        >
          Выходные за городом или большая поездка через всю страну — соберите маршрут целиком
        </Empty>
      )}
      {create && (
        <TripEditor onClose={() => setCreate(false)} onSaved={(id) => navigate(`/trips/${id}`)} />
      )}
    </>
  );
}
export function TripPage({ onAdd }: { onAdd: AddVisit }) {
  const { id } = useParams();
  const trip = useApi<Route>(`/trips/${id}`);
  const cities = useAll<Place>('/places?kind=city');
  const regions = useAll<Place>('/places?kind=region');
  const [edit, setEdit] = useState(false);
  const [selected, setSelected] = useState<Visit | null>(null);
  const [ordered, setOrdered] = useState<Visit[] | null>(null);
  const [dragId, setDragId] = useState<number | null>(null);
  const [overId, setOverId] = useState<number | null>(null);
  const action = useAction();
  const routeAction = useAction();
  const navigate = useNavigate();
  const notice = useNotice();
  useEffect(() => {
    if (trip.data) setOrdered(trip.data.visits);
  }, [trip.data]);
  const visits = ordered ?? trip.data?.visits ?? [];
  if (trip.isPending) return <Loading />;
  if (trip.error) return <Failure error={trip.error} retry={() => void trip.refetch()} />;
  const t = trip.data;
  const regionNames = new Map(regions.data?.map((region) => [region.region_code, region.name]));
  const existingPlaces = new Set(
    visits.map((visit) => visit.place_id).filter((place): place is string => !!place),
  );
  const moveVisit = (from: number, to: number) => {
    if (from === to || to < 0 || to >= visits.length) return;
    const next = [...visits];
    const [moved] = next.splice(from, 1);
    next.splice(to, 0, moved);
    setOrdered(next);
    void routeAction.run(async () => {
      try {
        await send(`/trips/${t.id}/order`, { visit_ids: next.map((v) => v.id) }, 'PUT');
        void refresh();
      } catch (error) {
        setOrdered(visits);
        throw error;
      }
    });
  };
  return (
    <>
      <Link className="back-link" to="/trips">
        <ArrowLeft size={17} />
        Все путешествия
      </Link>
      <div className="section-heading">
        <div>
          <h2>{t.title}</h2>
          <p className="memory">{t.description}</p>
        </div>
        <div className="button-group">
          <button className="button secondary" onClick={() => setEdit(true)}>
            <Pencil size={16} />
            Изменить
          </button>
        </div>
      </div>
      <TravelMap
        route={visits}
        routeLine={false}
        onAdd={(place) => onAdd({ place, tripId: t.id })}
      />
      <div className="route-add-row">
        <button className="button primary" onClick={() => onAdd({ tripId: t.id })}>
          <Plus size={16} />
          Добавить локацию в маршрут
        </button>
      </div>
      <div className="section-heading">
        <div>
          <h2>Маршрут путешествия</h2>
          <p>Точки идут по порядку — между соседними городами можно продолжить путь</p>
        </div>
        <span className="muted">{visits.length} локаций</span>
      </div>
      {routeAction.error && <Failure error={routeAction.error} />}
      {visits.length ? (
        <div className="route-list">
          {visits.map((v, i) => (
            <Fragment key={v.id}>
              {i > 0 && (
                <div className="route-arrow" aria-hidden="true">
                  <ArrowDown size={22} />
                </div>
              )}
              {i > 0 && cities.data && (
                <NearbyStops
                  from={visits[i - 1]}
                  to={v}
                  position={i}
                  tripId={t.id}
                  cities={cities.data}
                  regions={regionNames}
                  existing={existingPlaces}
                  onAdd={onAdd}
                />
              )}
              <article
                className={`route-item panel ${dragId === v.id ? 'dragging' : ''} ${overId === v.id && dragId !== v.id ? 'drag-over' : ''}`}
                key={v.id}
                draggable={!routeAction.busy}
                onDragStart={(e) => {
                  setDragId(v.id);
                  e.dataTransfer.effectAllowed = 'move';
                  e.dataTransfer.setData('text/plain', String(v.id));
                }}
                onDragEnd={() => {
                  setDragId(null);
                  setOverId(null);
                }}
                onDragOver={(e) => {
                  if (dragId === null) return;
                  e.preventDefault();
                  e.dataTransfer.dropEffect = 'move';
                  if (overId !== v.id) setOverId(v.id);
                }}
                onDrop={(e) => {
                  e.preventDefault();
                  const source = dragId ?? Number(e.dataTransfer.getData('text/plain'));
                  setDragId(null);
                  setOverId(null);
                  moveVisit(
                    visits.findIndex((item) => item.id === source),
                    i,
                  );
                }}
              >
                <span className="route-drag" title="Перетащите, чтобы изменить порядок">
                  <GripVertical size={18} />
                </span>
                <span className="route-number">{i + 1}</span>
                {v.photo_ids.length ? (
                  <ProtectedImage
                    className="route-thumb"
                    path={`/photos/${v.photo_ids[0]}`}
                    alt={v.name}
                  />
                ) : (
                  <div className="route-thumb no-photo">
                    <MapPin size={22} />
                  </div>
                )}
                <div className="route-info">
                  {v.planned ? (
                    <span className="route-planned">В планах</span>
                  ) : (
                    <time dateTime={v.visited_on}>{date(v.visited_on)}</time>
                  )}
                  <button
                    className="title-button"
                    onClick={() => (v.planned ? onAdd({ visit: v }) : setSelected(v))}
                  >
                    <h3>{v.name}</h3>
                  </button>
                  <p className="line-clamp">
                    {v.memory ||
                      (v.planned ? 'Пункт маршрута' : v.emotions.join(' · ') || 'Без заметки')}
                  </p>
                </div>
                <div className="route-actions">
                  <button
                    className="icon-button"
                    aria-label={`Поднять ${v.name}`}
                    title="Поднять выше"
                    disabled={i === 0 || routeAction.busy}
                    onClick={() => moveVisit(i, i - 1)}
                  >
                    <ArrowUp size={17} />
                  </button>
                  <button
                    className="icon-button"
                    aria-label={`Опустить ${v.name}`}
                    title="Опустить ниже"
                    disabled={i === visits.length - 1 || routeAction.busy}
                    onClick={() => moveVisit(i, i + 1)}
                  >
                    <ArrowDown size={17} />
                  </button>
                  <button
                    className="icon-button"
                    aria-label={`Редактировать ${v.name}`}
                    onClick={() => onAdd({ visit: v })}
                  >
                    <Pencil size={16} />
                  </button>
                  {v.planned && (
                    <button
                      className="icon-button"
                      aria-label={`Убрать ${v.name} из маршрута`}
                      title="Убрать из маршрута"
                      disabled={routeAction.busy}
                      onClick={() => {
                        void routeAction.run(async () => {
                          await api(`/visits/${v.id}`, { method: 'DELETE' });
                          void refresh();
                          notice('Локация убрана из маршрута');
                        });
                      }}
                    >
                      <Trash2 size={16} />
                    </button>
                  )}
                </div>
              </article>
            </Fragment>
          ))}
        </div>
      ) : (
        <Empty
          title="Маршрут начинается с первой локации"
          action={
            <button className="button primary" onClick={() => onAdd({ tripId: t.id })}>
              Добавить локацию в маршрут
            </button>
          }
        >
          Добавьте локации на карту маршрута без отметки о посещении
        </Empty>
      )}
      {action.error && <Failure error={action.error} />}
      <button
        className="text-button danger-text"
        disabled={action.busy}
        onClick={() => {
          void action.run(async () => {
            await api(`/trips/${t.id}`, { method: 'DELETE' });
            void refresh();
            notice('Путешествие удалено, воспоминания сохранены');
            navigate('/trips');
          });
        }}
      >
        Удалить путешествие
      </button>
      {edit && <TripEditor trip={t} onClose={() => setEdit(false)} />}{' '}
      {selected && (
        <VisitDetails visit={selected} onClose={() => setSelected(null)} onEdit={onAdd} />
      )}
    </>
  );
}
