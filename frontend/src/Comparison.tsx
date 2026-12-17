import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Check, Copy, MapPin, Users } from 'lucide-react';
import { api, ApiError, useApi } from './api';
import type { MapData, Place, User } from './types';
import type { AddVisit } from './Journal';
import { Empty, Failure, Loading, useNotice } from './ui';
import { mapColors, RussiaMap } from './TravelMap';
import { Select } from './Select';
interface Side {
  user_id: number;
  display_name: string | null;
  city_count: number;
  cities: Place[];
  visited_region_codes: string[];
}
interface ComparisonData {
  me: Side;
  friend: Side;
  common_cities: Place[];
  only_me: Place[];
  only_friend: Place[];
  winner: 'me' | 'friend' | 'tie';
  difference: number;
}
export function Comparison({ user, onAdd }: { user: User; onAdd: AddVisit }) {
  const [input, setInput] = useState('');
  const [friendId, setFriendId] = useState<number | null>(null);
  const [filter, setFilter] = useState<'common_cities' | 'only_me' | 'only_friend'>(
    'common_cities',
  );
  const [view, setView] = useState<'both' | 'me' | 'friend'>('both');
  const [copyError, setCopyError] = useState<Error | null>(null);
  const notice = useNotice();
  const result = useQuery({
    queryKey: ['comparison', friendId],
    queryFn: ({ signal }) =>
      api<ComparisonData>(`/map/compare?friend_id=${friendId}`, { signal, cache: 'no-cache' }),
    enabled: !!friendId,
    staleTime: 0,
    gcTime: 0,
    refetchInterval: ({ state }) => {
      const { error } = state;
      if (error instanceof ApiError && [401, 403, 404, 422].includes(error.status)) return false;
      return error ? 10_000 : 3_000;
    },
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    refetchOnReconnect: true,
    retry: false,
  });
  const map = useApi<MapData>('/map');
  const data = result.data;
  const newCities = new Set(data?.only_friend.map((city) => city.place_id));
  const colors: Record<string, string> = {};
  if (data) {
    const mine = new Set(data.me.visited_region_codes),
      friend = new Set(data.friend.visited_region_codes);
    for (const code of new Set([...mine, ...friend]))
      colors[code] =
        view === 'me'
          ? mine.has(code)
            ? mapColors.cities
            : mapColors.empty
          : view === 'friend'
            ? friend.has(code)
              ? mapColors.friend
              : mapColors.empty
            : mine.has(code) && friend.has(code)
              ? mapColors.common
              : mine.has(code)
                ? mapColors.cities
                : mapColors.friend;
  }
  return (
    <>
      <section className="panel comparison-intro">
        <div>
          <Users size={30} />
          <h2>
            У каждого своя карта
            <br />
            Что у вас общего?
          </h2>
          <p>Сравните посещённые города с другом и найдите идеи для следующей поездки</p>
        </div>
        <div className="compare-form">
          <p>
            Ваш ID: <strong>{user.id}</strong>{' '}
            <button
              className="text-button"
              onClick={() => {
                if (!navigator.clipboard) {
                  setCopyError(new Error('Выделите ID и скопируйте вручную'));
                  return;
                }
                navigator.clipboard
                  .writeText(String(user.id))
                  .then(() => notice('ID скопирован'))
                  .catch(() =>
                    setCopyError(
                      new Error('Не удалось скопировать ID — выделите его и скопируйте вручную'),
                    ),
                  );
              }}
            >
              <Copy size={14} />
              Скопировать
            </button>
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const nextId = Number(input);
              if (nextId === friendId) void result.refetch({ cancelRefetch: false });
              else setFriendId(nextId);
            }}
          >
            <label>
              ID друга
              <input
                type="number"
                min={1}
                required
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Например, 42"
              />
            </label>
            <button
              className="button primary"
              disabled={result.isLoading && Number(input) === friendId}
            >
              Сравнить карты
            </button>
          </form>
          <small>
            Друг найдёт свой ID здесь или в профиле
            <br />
            Его профиль должен быть открыт для сравнения
          </small>
          {copyError && <Failure error={copyError} />}
        </div>
      </section>
      {result.isLoading ? (
        <Loading />
      ) : result.error ? (
        <Failure error={result.error} retry={() => void result.refetch()} />
      ) : result.isPaused && !data ? (
        <p role="status">Сравнение загрузится, когда появится связь</p>
      ) : data ? (
        <>
          <div className="comparison-score">
            <div>
              <span className="legend-dot" style={{ background: mapColors.cities }} />
              <span>{data.me.display_name || 'Вы'}</span>
              <strong>{data.me.city_count}</strong>
              <small>городов</small>
            </div>
            <div className="comparison-common">
              <Check size={20} />
              <strong>{data.common_cities.length}</strong>
              <small>общих городов</small>
            </div>
            <div>
              <span className="legend-dot" style={{ background: mapColors.friend }} />
              <span>{data.friend.display_name || `Путешественник ${data.friend.user_id}`}</span>
              <strong>{data.friend.city_count}</strong>
              <small>городов</small>
            </div>
          </div>
          <p className="compare-result">
            {data.winner === 'tie'
              ? 'Вы открыли одинаковое количество городов'
              : data.winner === 'me'
                ? `Вы посетили на ${data.difference} городов больше`
                : `У друга на ${data.difference} городов больше — впереди новые открытия!`}
          </p>
          <section className="panel map-panel">
            <div className="map-toolbar">
              <div className="segmented">
                {(
                  [
                    ['both', 'Вместе'],
                    ['me', 'Моя карта'],
                    ['friend', 'Карта друга'],
                  ] as const
                ).map(([v, title]) => (
                  <button
                    key={v}
                    className={view === v ? 'selected' : ''}
                    onClick={() => setView(v)}
                  >
                    {title}
                  </button>
                ))}
              </div>
            </div>
            <RussiaMap
              key={friendId}
              label="Сравнение карт путешествий"
              regions={map.data?.regions}
              colors={colors}
              markers={
                view === 'me'
                  ? data.me.cities
                  : view === 'friend'
                    ? data.friend.cities
                    : [...data.me.cities, ...data.friend.cities]
              }
              canAddPlace={(p) => newCities.has(p.place_id)}
              onPlace={(p) => onAdd({ place: p })}
            />
            <div className="map-footer">
              <div className="map-legend">
                <span>
                  <i style={{ background: mapColors.cities }} />
                  Вы
                </span>
                <span>
                  <i style={{ background: mapColors.friend }} />
                  Друг
                </span>
                <span>
                  <i style={{ background: mapColors.common }} />
                  Оба
                </span>
              </div>
            </div>
          </section>
          <div className="section-heading">
            <h2>Города двух историй</h2>
            <Select
              label="Какие города показать"
              value={filter}
              onChange={(value) => setFilter(value as typeof filter)}
              options={[
                { value: 'common_cities', label: `Общие города (${data.common_cities.length})` },
                { value: 'only_me', label: `Только у меня (${data.only_me.length})` },
                { value: 'only_friend', label: `Только у друга (${data.only_friend.length})` },
              ]}
            />
          </div>
          <div className="compare-cities">
            {data[filter].map((p) => (
              <button
                key={p.place_id}
                className="panel"
                disabled={!newCities.has(p.place_id)}
                onClick={() => onAdd({ place: p })}
              >
                <MapPin size={20} />
                <span>
                  <strong>{p.name}</strong>
                  <small>{p.region_code}</small>
                </span>
                {newCities.has(p.place_id) ? (
                  <span className="text-button">Уже были здесь?</span>
                ) : (
                  <span className="text-button">
                    <Check size={15} />В дневнике
                  </span>
                )}
              </button>
            ))}
          </div>
          {!data[filter].length && (
            <Empty title="Таких городов пока нет">
              Попробуйте другую вкладку или добавьте новые посещения
            </Empty>
          )}
        </>
      ) : (
        <Empty title="Путешествовать интереснее вместе">
          Введите ID друга, чтобы увидеть ваши общие локации
          <br />
          Личные фотографии, заметки и даты поездок остаются приватными
        </Empty>
      )}
    </>
  );
}
