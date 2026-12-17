import { useState } from 'react';
import { Check, Lock, MapPin } from 'lucide-react';
import { date, refresh, send, useApi } from './api';
import type { Achievement, Collection } from './types';
import type { AddVisit } from './Journal';
import { Empty, Failure, Loading, Progress, useAction } from './ui';
export const badge: Record<string, string> = {
  first: 'achievement-first-v2',
  cities: 'achievement-cities-v2',
  regions: 'achievement-regions-v2',
  landmarks: 'achievement-landmarks-v2',
  districts: 'achievement-districts-v2',
  collection: 'achievement-collection-v2',
  country: 'achievement-country-v2',
};
export function AchievementCard({ a }: { a: Achievement }) {
  return (
    <article className={`achievement-card panel ${a.unlocked ? 'unlocked' : 'locked'}`}>
      <div className="badge-wrap">
        <img
          src={`/assets/${badge[a.key] || 'achievement-landmarks-v2'}.webp`}
          alt=""
          width={512}
          height={512}
          loading="lazy"
          decoding="async"
        />
        {a.unlocked ? (
          <span className="badge-state">
            <Check size={14} />
          </span>
        ) : (
          <span className="badge-state">
            <Lock size={13} />
          </span>
        )}
      </div>
      <h3>{a.name}</h3>
      <p>{a.description}</p>
      <Progress value={a.current} total={a.target} label={a.name} />
      <span className="achievement-caption">
        {a.unlocked ? 'Получено' : `${a.current} / ${a.target}`}
        {a.unlocked_at && ` · ${date(a.unlocked_at)}`}
      </span>
    </article>
  );
}
export function Achievements() {
  const result = useApi<Achievement[]>('/achievements');
  const [filter, setFilter] = useState('all');
  const action = useAction();
  if (result.isPending) return <Loading />;
  if (result.error) return <Failure error={result.error} retry={() => void result.refetch()} />;
  const items = result.data.filter(
    (a) => filter === 'all' || (filter === 'unlocked' ? a.unlocked : !a.unlocked),
  );
  const count = result.data.filter((a) => a.unlocked).length;
  return (
    <>
      <div className="progress-hero panel">
        <img
          src="/assets/premium-compass-v2.webp"
          alt=""
          width={512}
          height={512}
          decoding="async"
        />
        <div>
          <h2>Каждое открытие имеет значение</h2>
          <p>Ваши путешествия превращаются в достижения</p>
          <span>
            {count} из {result.data.length} достижений получено
          </span>
          <Progress value={count} total={result.data.length} />
        </div>
      </div>
      <div className="section-heading">
        <div className="segmented">
          {[
            ['all', 'Все'],
            ['unlocked', 'Полученные'],
            ['locked', 'Впереди'],
          ].map(([key, title]) => (
            <button
              key={key}
              className={filter === key ? 'selected' : ''}
              onClick={() => setFilter(key)}
            >
              {title}
            </button>
          ))}
        </div>
        {result.data.some((a) => a.unlocked && !a.seen) && (
          <button
            className="text-button"
            disabled={action.busy}
            onClick={() =>
              void action.run(async () => {
                await send('/achievements/seen', {});
                void refresh();
              })
            }
          >
            Отметить просмотренными
          </button>
        )}
      </div>
      {action.error && <Failure error={action.error} />}
      <div className="achievement-grid">
        {items.map((a) => (
          <AchievementCard key={a.key} a={a} />
        ))}
      </div>
      {!items.length && (
        <Empty title="Все открытия ещё впереди">
          Добавьте посещение, чтобы получить первое достижение
        </Empty>
      )}
    </>
  );
}
export function Collections({ onAdd }: { onAdd: AddVisit }) {
  const result = useApi<Collection[]>('/collections');
  if (result.isPending) return <Loading />;
  if (result.error) return <Failure error={result.error} retry={() => void result.refetch()} />;
  return (
    <>
      <div className="section-heading">
        <div>
          <h2>Страна в деталях</h2>
          <p>Знакомые маршруты и новые поводы отправиться в путь</p>
        </div>
      </div>
      <div className="collection-grid">
        {result.data.map((c, i) => (
          <article className="panel collection-card" key={c.key}>
            <div className={`collection-art collection-art-${i % 3}`}>
              <img
                src={`/assets/${['achievement-collection-v2', 'achievement-country-v2', 'achievement-regions-v2', 'achievement-landmarks-v2', 'achievement-districts-v2'][i % 5]}.webp`}
                alt=""
                width={512}
                height={512}
                loading="lazy"
                decoding="async"
              />
              {c.completed && (
                <span className="chip">
                  <Check size={15} />
                  Собрана
                </span>
              )}
            </div>
            <div className="collection-copy">
              <h3>{c.name}</h3>
              <div className="progress-label">
                <span>Открыто локаций</span>
                <strong>
                  {c.visited} / {c.total}
                </strong>
              </div>
              <Progress value={c.visited} total={c.total} />
              <details>
                <summary>Посмотреть локации</summary>
                <ul className="collection-places">
                  {c.items.map((p) => (
                    <li key={p.place_id}>
                      <span>
                        {c.visited_ids.includes(p.place_id!) ? (
                          <Check size={17} />
                        ) : (
                          <MapPin size={17} />
                        )}
                        <span>{p.name}</span>
                      </span>
                      <button
                        className="text-button"
                        disabled={c.visited_ids.includes(p.place_id!)}
                        onClick={() => onAdd({ place: p })}
                      >
                        {c.visited_ids.includes(p.place_id!) ? 'В дневнике' : 'Уже были здесь?'}
                      </button>
                    </li>
                  ))}
                </ul>
              </details>
            </div>
          </article>
        ))}
      </div>
    </>
  );
}

export function ProgressPage({ onAdd }: { onAdd: AddVisit }) {
  return (
    <div className="progress-page">
      <Achievements />
      <Collections onAdd={onAdd} />
    </div>
  );
}
