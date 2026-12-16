import { useState } from 'react';
import { MapPin, Upload, X } from 'lucide-react';
import { api, send, today, useAll, refresh } from './api';
import type { Place, Photo, Trip, Visit } from './types';
import { PlaceSearch } from './PlaceSearch';
import { Select } from './Select';
import { Failure, Modal, ProtectedImage, useAction, useNotice } from './ui';
export interface VisitSeed {
  place?: Place;
  visit?: Visit;
  photo?: Photo;
  tripId?: number;
  planning?: boolean;
  position?: number;
}
export function VisitEditor({
  seed = {},
  onClose,
  onSaved,
}: {
  seed?: VisitSeed;
  onClose: () => void;
  onSaved: (visit: Visit) => void;
}) {
  const v = seed.visit;
  const planning = Boolean(seed.planning || (seed.tripId && !v) || v?.planned);
  const suggested = seed.photo?.suggestion;
  const initial = seed.place || v || suggested?.landmark || suggested?.city;
  const [place, setPlace] = useState<Place | null>(initial || null);
  const [custom, setCustom] = useState(
    initial?.place_id === null || (!initial && seed.photo?.latitude != null),
  );
  const [name, setName] = useState(initial?.name || '');
  const [lat, setLat] = useState(String(initial?.latitude ?? seed.photo?.latitude ?? ''));
  const [lng, setLng] = useState(String(initial?.longitude ?? seed.photo?.longitude ?? ''));
  const [day, setDay] = useState(v?.visited_on || seed.photo?.taken_at?.slice(0, 10) || today());
  const [memory, setMemory] = useState(v?.memory || '');
  const [rating, setRating] = useState(v?.rating || 0);
  const [emotions, setEmotions] = useState(v?.emotions.join(', ') || '');
  const [tripId, setTripId] = useState(String(v?.trip_id || seed.tripId || ''));
  const [photos, setPhotos] = useState<number[]>(
    v?.photo_ids || (seed.photo ? [seed.photo.id] : []),
  );
  const trips = useAll<Trip>('/trips');
  const drafts = useAll<Photo>('/photos?drafts=true', 100);
  const { busy, error, run } = useAction();
  const upload = useAction();
  const notice = useNotice();
  const changed = () => {
    onClose();
  };
  return (
    <Modal
      className="visit-editor-modal"
      title={
        planning
          ? v
            ? 'Изменить локацию маршрута'
            : 'Добавить локацию в маршрут'
          : v
            ? 'Редактировать воспоминание'
            : 'Я здесь был'
      }
      onClose={() => {
        if (!busy && !upload.busy) changed();
      }}
    >
      <form
        className="form-stack"
        onSubmit={(e) => {
          e.preventDefault();
          void run(async () => {
            if (!custom && !place) throw new Error('Выберите локацию из результатов поиска.');
            const location = custom
              ? {
                  point: {
                    name,
                    latitude: Number(lat),
                    longitude: Number(lng),
                    ...(initial?.place_id === null
                      ? {
                          kind: initial.kind === 'landmark' ? 'landmark' : 'custom',
                          city_id: initial.city_id,
                        }
                      : {}),
                  },
                }
              : { place_id: place!.place_id };
            if (planning) {
              await send<Visit>(
                `/visits${v ? `/${v.id}` : ''}`,
                {
                  location,
                  trip_id: Number(tripId),
                  ...(seed.position !== undefined && !v ? { position: seed.position } : {}),
                  ...(v ? {} : { planned: true }),
                },
                v ? 'PATCH' : 'POST',
              );
              void refresh();
              onClose();
              notice(v ? 'Локация маршрута обновлена' : 'Локация добавлена в маршрут');
              return;
            }
            const emotionList = emotions
              .split(',')
              .map((s) => s.trim())
              .filter(Boolean);
            if (emotionList.length > 12 || emotionList.some((s) => s.length > 40))
              throw new Error('Укажите до 12 эмоций, не больше 40 символов каждая.');
            const saved = await send<Visit>(
              `/visits${v ? `/${v.id}` : ''}`,
              {
                location,
                visited_on: day,
                memory: memory || null,
                rating: rating || null,
                emotions: emotionList,
                trip_id: tripId ? Number(tripId) : null,
                photo_ids: photos,
              },
              v ? 'PATCH' : 'POST',
            );
            void refresh();
            onClose();
            if (
              !v ||
              v.place_id !== saved.place_id ||
              v.city_id !== saved.city_id ||
              v.region_code !== saved.region_code ||
              v.latitude !== saved.latitude ||
              v.longitude !== saved.longitude
            )
              onSaved(saved);
            else notice('Воспоминание обновлено');
          });
        }}
      >
        <p className="muted">
          {planning
            ? 'Выберите локацию, которую хотите посетить в этом путешествии. Отметка о посещении не создаётся.'
            : 'Локация, день и немного того, что хочется запомнить.'}
        </p>
        <div className="segmented">
          <button
            type="button"
            className={!custom ? 'selected' : ''}
            onClick={() => setCustom(false)}
          >
            Из каталога
          </button>
          <button
            type="button"
            className={custom ? 'selected' : ''}
            onClick={() => setCustom(true)}
          >
            Своя локация
          </button>
        </div>
        {custom ? (
          <>
            <label>
              Название локации
              <input
                required
                maxLength={200}
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Смотровая площадка у озера"
              />
            </label>
            <div className="form-row">
              <label>
                Широта
                <input
                  type="number"
                  step="any"
                  min={-90}
                  max={90}
                  required
                  value={lat}
                  onChange={(e) => setLat(e.target.value)}
                />
              </label>
              <label>
                Долгота
                <input
                  type="number"
                  step="any"
                  min={-180}
                  max={180}
                  required
                  value={lng}
                  onChange={(e) => setLng(e.target.value)}
                />
              </label>
            </div>
            <button
              type="button"
              className="text-button"
              onClick={() => {
                if (!navigator.geolocation) {
                  upload.setError(new Error('Геолокация недоступна в этом браузере.'));
                  return;
                }
                navigator.geolocation.getCurrentPosition(
                  (p) => {
                    setLat(String(p.coords.latitude));
                    setLng(String(p.coords.longitude));
                  },
                  () =>
                    upload.setError(
                      new Error(
                        'Не удалось определить координаты. Разрешите геолокацию или укажите их вручную.',
                      ),
                    ),
                  { timeout: 10000 },
                );
              }}
            >
              <MapPin size={16} /> Моё местоположение
            </button>
          </>
        ) : (
          <>
            <PlaceSearch
              initial={place?.name}
              onSelect={setPlace}
              onInputChange={() => setPlace(null)}
            />
            {place && (
              <p className="selected-place">
                <MapPin size={16} />
                {place.name}
              </p>
            )}
          </>
        )}
        {!planning && (
          <>
            <div className="form-row">
              <label>
                Дата посещения
                <input
                  type="date"
                  required
                  max={today()}
                  value={day}
                  onChange={(e) => setDay(e.target.value)}
                />
              </label>
              <label>
                Путешествие
                <Select label="Путешествие" value={tripId} onChange={setTripId}
                  options={[{ value: '', label: 'Отдельное воспоминание' },
                    ...(trips.data || []).map((t) => ({ value: String(t.id), label: t.title }))]} />
              </label>
            </div>
            <label className="memory-editor-field">
              <span className="memory-editor-label">
                <span>Что запомнилось</span>
                <small>{memory.length.toLocaleString('ru-RU')}/10 000</small>
              </span>
              <textarea
                className="memory-editor"
                rows={4}
                maxLength={10000}
                spellCheck
                value={memory}
                onChange={(e) => setMemory(e.target.value)}
                placeholder="Что хочется сохранить об этом дне?"
              />
            </label>
            <div className="form-row">
              <label>
                Впечатление
                <Select label="Впечатление" value={String(rating)} onChange={(value) => setRating(Number(value))}
                  options={[{ value: '0', label: 'Без оценки' }, ...[5, 4, 3, 2, 1].map((n) => ({ value: String(n), label: `${n} из 5` }))]} />
              </label>
              <label>
                Эмоции через запятую
                <input
                  value={emotions}
                  onChange={(e) => setEmotions(e.target.value)}
                  placeholder="восторг, спокойствие"
                  maxLength={490}
                />
              </label>
            </div>
            <div className="editor-photos">
              <div className="editor-section-heading">
                <div>
                  <h3>Фотографии</h3>
                  <p>Добавьте детали, к которым захочется вернуться.</p>
                </div>
                <span className="editor-count">{photos.length}/30</span>
              </div>
              <div className="photo-picker">
                {photos.map((id) => (
                  <div key={id} className={id === photos[0] ? 'is-cover' : ''}>
                    <ProtectedImage path={`/photos/${id}`} alt="Фото воспоминания" />
                    <button type="button" className="photo-cover-choice" disabled={busy || upload.busy}
                      onClick={() => setPhotos([id, ...photos.filter((photo) => photo !== id)])}>
                      {id === photos[0] ? 'Обложка' : 'На обложку'}
                    </button>
                    <button
                      type="button"
                      className="icon-button"
                      aria-label="Открепить фото"
                      onClick={() => setPhotos(photos.filter((p) => p !== id))}
                    >
                      <X size={15} />
                    </button>
                  </div>
                ))}
              </div>
              <label className="upload-button">
                <Upload size={18} />
                {upload.busy ? 'Загружаем…' : 'Добавить фотографии'}
                <input
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  multiple
                  disabled={upload.busy || busy || photos.length >= 30}
                  onChange={(e) => {
                    const files = Array.from(e.target.files || []);
                    e.target.value = '';
                    void upload.run(async () => {
                      if (files.length + photos.length > 30)
                        throw new Error('В записи может быть не больше 30 фотографий.');
                      for (const file of files) {
                        if (file.size > 12 * 1024 * 1024)
                          throw new Error(`${file.name}: размер больше 12 МБ.`);
                        const body = new FormData();
                        body.append('file', file);
                        const photo = await api<Photo>('/photos', { method: 'POST', body });
                        setPhotos((prev) => [...prev, photo.id]);
                        void refresh();
                      }
                      void refresh();
                    });
                  }}
                />
              </label>
              <small>JPEG, PNG или WebP, до 12 МБ на снимок.</small>
              {drafts.data?.some((p) => !photos.includes(p.id)) && (
                <details>
                  <summary>Выбрать из загруженных</summary>
                  <div className="photo-picker">
                    {drafts.data
                      .filter((p) => !photos.includes(p.id))
                      .map((p) => (
                        <button
                          type="button"
                          key={p.id}
                          disabled={photos.length >= 30}
                          aria-label={`Прикрепить фото ${p.id}`}
                          onClick={() => setPhotos([...photos, p.id])}
                        >
                          <ProtectedImage path={`/photos/${p.id}`} alt="Загруженное фото" />
                        </button>
                      ))}
                  </div>
                </details>
              )}
            </div>
          </>
        )}
        {upload.error && <Failure error={upload.error} />} {error && <Failure error={error} />}
        <div className="form-footer">
          <button
            type="button"
            className="button secondary"
            onClick={changed}
            disabled={busy || upload.busy}
          >
            Отмена
          </button>
          <button className="button primary" disabled={busy || upload.busy}>
            {busy
              ? 'Сохраняем…'
              : planning
                ? v
                  ? 'Сохранить локацию'
                  : 'Добавить в маршрут'
                : v
                  ? 'Сохранить изменения'
                  : 'Сохранить воспоминание'}
          </button>
        </div>
      </form>
    </Modal>
  );
}
