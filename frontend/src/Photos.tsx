import { useState } from 'react';
import { Camera, Download, Plus, Trash2, Upload } from 'lucide-react';
import { api, date, refresh, useAll } from './api';
import type { Photo, Visit } from './types';
import type { AddVisit } from './Journal';
import { Empty, Failure, Loading, Modal, ProtectedImage, useAction, useNotice } from './ui';
export function Photos({ onAdd }: { onAdd: AddVisit }) {
  const result = useAll<Photo>('/photos', 100);
  const visits = useAll<Visit>('/visits');
  const [drafts, setDrafts] = useState(false);
  const [selected, setSelected] = useState<Photo | null>(null);
  const action = useAction();
  const notice = useNotice();
  const [uploaded, setUploaded] = useState('');
  if (result.isPending) return <Loading />;
  if (result.error) return <Failure error={result.error} retry={() => void result.refetch()} />;
  const filtered = result.data
    .filter((p) => !drafts || !p.visit_id)
    .slice()
    .reverse();
  return (
    <>
      <div className="section-heading">
        <div>
          <h2>Путешествия в кадре</h2>
          <p>Загрузите фотографии и сохраните места, где они были сделаны</p>
        </div>
        <label className="button primary upload-button">
          <Upload size={17} />
          {action.busy ? 'Загрузка…' : 'Загрузить фото'}
          <input
            type="file"
            multiple
            accept="image/jpeg,image/png,image/webp"
            disabled={action.busy}
            onChange={(e) => {
              const files = Array.from(e.target.files || []);
              e.target.value = '';
              void action.run(async () => {
                for (let i = 0; i < files.length; i++) {
                  const f = files[i];
                  setUploaded(`Загружаем ${i + 1} из ${files.length}`);
                  if (f.size > 12 * 1024 * 1024) throw new Error(`${f.name}: размер больше 12 МБ.`);
                  const body = new FormData();
                  body.append('file', f);
                  await api('/photos', { method: 'POST', body });
                  void refresh();
                }
                setUploaded('');
                notice(`Фотографий загружено: ${files.length}`);
              });
            }}
          />
        </label>
      </div>
      <div className="section-heading">
        <div className="segmented">
          <button className={!drafts ? 'selected' : ''} onClick={() => setDrafts(false)}>
            Все фото · {result.data.length}
          </button>
          <button className={drafts ? 'selected' : ''} onClick={() => setDrafts(true)}>
            Без места · {result.data.filter((p) => !p.visit_id).length}
          </button>
        </div>
        <small>JPEG, PNG, WebP · до 12 МБ</small>
      </div>
      {action.busy && <p role="status">{uploaded}</p>}
      {action.error && <Failure error={action.error} />}
      <div className="album-grid">
        {filtered.map((p) => (
          <button className="album-photo" key={p.id} onClick={() => setSelected(p)}>
            <ProtectedImage
              path={`/photos/${p.id}`}
              alt={p.suggestion?.city?.name || `Фотография ${p.id}`}
            />
            <span>
              <Camera size={15} />
              {p.visit_id ? 'В дневнике' : 'Добавить локацию'}
            </span>
          </button>
        ))}
      </div>
      {!filtered.length && (
        <Empty
          title={
            drafts ? 'Все фотографии нашли свою локацию' : 'Воспоминания начинаются с одного кадра'
          }
        >
          Загрузите снимки из поездки. Если в них есть координаты, мы предложим локацию.
        </Empty>
      )}
      {selected && (
        <Modal title="Ваше фото" onClose={() => setSelected(null)}>
          <div className="form-stack">
            <ProtectedImage
              className="full-photo"
              path={`/photos/${selected.id}`}
              alt="Фотография путешествия"
            />
            <p>
              {selected.suggestion?.landmark?.name ||
                selected.suggestion?.city?.name ||
                selected.suggestion?.region?.name ||
                'Локация не определена'}
              {selected.taken_at && ` · ${date(selected.taken_at)}`}
            </p>
            {!selected.visit_id && (
              <p className="muted">
                Проверьте локацию и дату перед сохранением. Оригинальные GPS-данные могут
                отсутствовать.
              </p>
            )}
            {action.error && <Failure error={action.error} />}
            <div className="button-group">
              <button
                className="button primary"
                onClick={() => {
                  const visit = visits.data?.find((v) => v.id === selected.visit_id);
                  if (selected.visit_id && !visit) {
                    action.setError(new Error('Запись ещё загружается. Повторите попытку.'));
                    return;
                  }
                  setSelected(null);
                  onAdd(visit ? { visit } : { photo: selected });
                }}
              >
                <Plus size={16} />
                {selected.visit_id ? 'Открыть запись' : 'Добавить в дневник'}
              </button>
              <button
                className="button secondary"
                disabled={action.busy}
                onClick={() =>
                  void action.run(async () => {
                    const blob = await api<Blob>(`/photos/${selected.id}`);
                    download(blob, `punktir-photo-${selected.id}.jpg`);
                  })
                }
              >
                <Download size={16} />
                Скачать
              </button>
              <button
                className="button danger"
                disabled={action.busy}
                onClick={() => {
                  if (window.confirm('Удалить фотографию без возможности восстановления?'))
                    void action.run(async () => {
                      await api(`/photos/${selected.id}`, { method: 'DELETE' });
                      void refresh();
                      setSelected(null);
                      notice('Фотография удалена');
                    });
                }}
              >
                <Trash2 size={16} />
                Удалить
              </button>
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}
export function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
