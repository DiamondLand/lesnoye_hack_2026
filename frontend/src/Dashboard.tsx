import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Building2, Camera, MapPin, Plus } from 'lucide-react';
import { useAll, useApi } from './api';
import type { Achievement, Photo, Stats, Visit } from './types';
import type { AddVisit } from './Journal';
import { VisitCard, VisitDetails } from './Journal';
import { TravelMap } from './TravelMap';
import { badge } from './ProgressPages';
import { CountUp, Empty, Failure, Loading, Progress } from './ui';
import { PlaceSearch } from './PlaceSearch';
export function Dashboard({ onAdd }: { onAdd: AddVisit }) {
  const [selectedVisit, setSelectedVisit] = useState<Visit | null>(null);
  const stats = useApi<Stats>('/stats');
  const visits = useAll<Visit>('/visits');
  const photos = useAll<Photo>('/photos', 100);
  const achievements = useApi<Achievement[]>('/achievements');
  if (stats.isPending) return <Loading />;
  if (stats.error) return <Failure error={stats.error} retry={() => void stats.refetch()} />;
  const s = stats.data;
  return (
    <>
      <section className="hero panel" aria-label="Ваш прогресс">
        <div className="hero-main">
          <p className="hero-lead">Вы открыли</p>
          <p className="hero-percent">
            <CountUp value={Math.round(s.country_percent)} />
            <span>% России</span>
          </p>
          <div className="hero-level">
            <img src="/assets/premium-crest-v2.webp" alt="" width={512} height={512} />
            <div>
              <strong>{s.level}</strong>
              <Progress value={s.regions} total={s.next_level_regions || s.total_regions} />
              <small>
                {s.next_level_regions
                  ? `${s.regions} / ${s.next_level_regions} регионов до нового уровня`
                  : 'Вся страна открыта'}
              </small>
            </div>
          </div>
        </div>
        <dl className="hero-metrics">
          <div>
            <dt>
              <MapPin size={18} />
              регионов
            </dt>
            <dd>
              <CountUp value={s.regions} />
            </dd>
          </div>
          <div>
            <dt>
              <Building2 size={18} />
              городов
            </dt>
            <dd>
              <CountUp value={s.cities} />
            </dd>
          </div>
          <div>
            <dt>
              <Camera size={18} />
              фотографий
            </dt>
            <dd>{photos.data ? <CountUp value={photos.data.length} /> : '—'}</dd>
          </div>
        </dl>
      </section>
      <div className="dashboard-grid">
        <TravelMap onAdd={(place) => onAdd({ place })} />
        <aside className="panel achievement-preview">
          <div className="panel-heading">
            <h2>Достижения</h2>
            <Link to="/progress" aria-label="Все достижения и коллекции">
              <ArrowRight size={19} />
            </Link>
          </div>
          {achievements.isPending ? (
            <Loading />
          ) : achievements.error ? (
            <Failure error={achievements.error} retry={() => void achievements.refetch()} />
          ) : (
            <div className="mini-badges">
              {[...achievements.data]
                .sort((a, b) => Number(b.unlocked) - Number(a.unlocked))
                .slice(0, 4)
                .map((a) => (
                  <Link to="/progress" className={a.unlocked ? '' : 'locked'} key={a.key}>
                    <img
                      src={`/assets/${badge[a.key]}.webp`}
                      alt=""
                      width={512}
                      height={512}
                      loading="lazy"
                      decoding="async"
                    />
                    <strong>{a.name}</strong>
                    <small>{a.unlocked ? 'Получено' : `${a.current} / ${a.target}`}</small>
                  </Link>
                ))}
            </div>
          )}
          <div className="next-adventure">
            <span>Куда дальше?</span>
            <p></p>
            <button className="button primary" onClick={() => onAdd()}>
              <Plus size={17} />
              Уже были здесь?
            </button>
          </div>
        </aside>
      </div>
      <section className="quick-search panel">
        <div>
          <h2>У каждой локации — своя история</h2>
          <p>Найдите город или локацию и добавьте её на карту</p>
        </div>
        <PlaceSearch label="Поиск по России" onSelect={(place) => onAdd({ place })} />
      </section>
      <div className="section-heading">
        <div>
          <h2>Последние воспоминания</h2>
          <p>Моменты, которые остаются с вами</p>
        </div>
        <Link className="text-button" to="/diary">
          Весь дневник
          <ArrowRight size={17} />
        </Link>
      </div>
      {visits.isPending ? (
        <Loading />
      ) : visits.error ? (
        <Failure error={visits.error} retry={() => void visits.refetch()} />
      ) : visits.data.length ? (
        <div className="card-grid">
          {visits.data
            .slice(-3)
            .reverse()
            .map((v) => (
              <VisitCard key={v.id} visit={v} onEdit={onAdd} onOpen={setSelectedVisit} />
            ))}
        </div>
      ) : (
        <Empty
          title="На вашей карте пока нет отметок"
          action={
            <button className="button primary" onClick={() => onAdd()}>
              Добавить первую локацию
            </button>
          }
        >
          Вспомните поездку, которую хочется сохранить
          <br />
          Дальнее путешествие или прогулка по соседнему городу — всё считается
        </Empty>
      )}
      {selectedVisit && (
        <VisitDetails
          visit={selectedVisit}
          onClose={() => setSelectedVisit(null)}
          onEdit={(seed) => {
            setSelectedVisit(null);
            onAdd(seed);
          }}
        />
      )}
      <section className="districts panel">
        <div className="panel-heading">
          <h2>Открывая страну</h2>
          <span className="muted">По федеральным округам</span>
        </div>
        <div className="district-grid">
          {s.districts.map((d) => (
            <div key={d.name}>
              <div className="progress-label">
                <span>{d.name}</span>
                <strong>
                  {d.visited}/{d.total}
                </strong>
              </div>
              <Progress value={d.visited} total={d.total} label={d.name} />
            </div>
          ))}
        </div>
      </section>
    </>
  );
}
