import { useState } from 'react';
import { Download, LogOut, Monitor, Save, Upload, UserRound } from 'lucide-react';
import { api, date, refresh, send, setToken, useApi } from './api';
import type { AuthSession, MapData, Session, Settings, User } from './types';
import { download } from './Photos';
import { Failure, Loading, Modal, ProtectedImage, useAction, useNotice } from './ui';
import {
  getTelegramMiniAppData,
  TelegramLoginButton,
  type TelegramConfig,
  type TelegramCredential,
} from './TelegramLogin';
export function Profile({ user, onLogout }: { user: User; onLogout: () => void }) {
  const [name, setName] = useState(user.display_name || '');
  const [bio, setBio] = useState(user.bio || '');
  const [region, setRegion] = useState(user.home_region_code || '');
  const [security, setSecurity] = useState<'password' | 'email' | 'delete' | null>(null);
  const action = useAction();
  const notice = useNotice();
  const regions = useApi<MapData>('/map');
  const settings = useApi<Settings>('/settings');
  const sessions = useApi<AuthSession[]>('/auth/sessions');
  const telegramConfig = useApi<TelegramConfig>('/auth/telegram/config');
  const telegramOnly = user.email.endsWith('@telegram.invalid');
  return (
    <div className="profile-layout">
      <section className="panel profile-card">
        <span className="profile-eyebrow">Личный профиль</span>
        <div className="profile-avatar">
          {user.has_avatar ? (
            <ProtectedImage
              key={user.display_name + String(user.has_avatar)}
              path="/auth/me/avatar"
              alt="Ваш аватар"
            />
          ) : (
            <UserRound size={46} />
          )}
        </div>
        <h2>{user.display_name || 'Путешественник'}</h2>
        <p>{telegramOnly ? 'Вход через Telegram' : user.email}</p>
        <div className="profile-details">
          <span>ID для сравнения карт: {user.id}</span>
          <span>С нами с {date(user.created_at)}</span>
        </div>
        <div className="profile-card-actions">
          <label className="button secondary upload-button">
            <Upload size={16} />
            Изменить фото
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              disabled={action.busy}
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = '';
                if (file)
                  void action.run(async () => {
                    if (file.size > 2 * 1024 * 1024)
                      throw new Error('Выберите изображение до 2 МБ и 4 мегапикселей.');
                    const body = new FormData();
                    body.append('file', file);
                    await api('/auth/me/avatar', { method: 'PUT', body });
                    window.dispatchEvent(new Event('avatar-updated'));
                    void refresh();
                    notice('Аватар обновлён');
                  });
              }}
            />
          </label>
          {user.has_avatar && (
            <button
              className="text-button"
              disabled={action.busy}
              onClick={() =>
                void action.run(async () => {
                  await api('/auth/me/avatar', { method: 'DELETE' });
                  void refresh();
                })
              }
            >
              Удалить фото
            </button>
          )}
          <button
            className="button secondary"
            disabled={action.busy}
            onClick={() =>
              void action.run(async () => {
                const data = await api('/profile/export');
                download(
                  new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }),
                  'punktir-my-travels.json',
                );
                notice('Данные выгружены');
              })
            }
          >
            <Download size={16} />
            Скачать данные
          </button>
          <button
            className="text-button profile-logout"
            disabled={action.busy}
            onClick={() =>
              void action.run(async () => {
                await api('/auth/logout/current', { method: 'POST' });
                onLogout();
              })
            }
          >
            <LogOut size={16} />
            Выйти из аккаунта
          </button>
        </div>
      </section>
      <div className="profile-sections">
        {action.error && <Failure error={action.error} />}
        <form
          className="panel settings-panel form-stack"
          onSubmit={(e) => {
            e.preventDefault();
            void action.run(async () => {
              await send(
                '/auth/me',
                {
                  display_name: name.trim() || null,
                  bio: bio || null,
                  home_region_code: region || null,
                },
                'PATCH',
              );
              void refresh();
              notice('Профиль сохранён');
            });
          }}
        >
          <div className="settings-heading">
            <div>
              <span className="settings-kicker">Профиль</span>
              <h2>Основные данные</h2>
            </div>
            <p>Имя и домашний регион видны в вашей истории путешествий.</p>
          </div>
          <label>
            Имя
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={100}
              placeholder="Как вас зовут?"
              autoComplete="name"
            />
          </label>
          <label>
            О себе
            <textarea
              rows={3}
              value={bio}
              onChange={(e) => setBio(e.target.value)}
              maxLength={500}
              placeholder="Что вас вдохновляет путешествовать?"
            />
          </label>
          <label>
            Домашний регион
            <select value={region} onChange={(e) => setRegion(e.target.value)}>
              <option value="">Не указан</option>
              {regions.data?.regions.map((r) => (
                <option key={r.region_code} value={r.region_code}>
                  {r.name}
                </option>
              ))}
            </select>
          </label>
          <div>
            <button className="button primary" disabled={action.busy}>
              <Save size={16} />
              Сохранить профиль
            </button>
          </div>
        </form>
        <section className="panel settings-panel">
          <div className="settings-heading">
            <div>
              <span className="settings-kicker">Персонализация</span>
              <h2>Настройки</h2>
            </div>
            <p>Настройте внешний вид и то, чем делиться с другими.</p>
          </div>
          {settings.isPending ? (
            <Loading />
          ) : settings.error ? (
            <Failure error={settings.error} retry={() => void settings.refetch()} />
          ) : (
            <>
              <label className="setting-row">
                <span>
                  <strong>Оформление</strong>
                  <small>Светлая, тёмная или системная тема</small>
                </span>
                <select
                  aria-label="Оформление"
                  value={settings.data.map_theme}
                  disabled={action.busy}
                  onChange={(e) =>
                    void action.run(async () => {
                      await send('/settings', { map_theme: e.target.value }, 'PATCH');
                      void refresh();
                      notice('Оформление сохранено');
                    })
                  }
                >
                  <option value="dark">Тёмное</option>
                  <option value="light">Светлое</option>
                  <option value="system">Как на устройстве</option>
                </select>
              </label>
              {(
                [
                  [
                    'email_notifications',
                    'Письма на почту',
                    'Новости и уведомления о путешествиях',
                  ],
                  [
                    'private_profile',
                    'Скрывать мою карту от сравнения',
                    'Другие путешественники не смогут сравнить с вами города',
                  ],
                ] as const
              ).map(([key, title, description]) => (
                <label className="setting-row" key={key}>
                  <span>
                    <strong>{title}</strong>
                    <small>{description}</small>
                  </span>
                  <input
                    className="switch"
                    type="checkbox"
                    checked={settings.data[key]}
                    disabled={action.busy}
                    onChange={(e) =>
                      void action.run(async () => {
                        await send('/settings', { [key]: e.target.checked }, 'PATCH');
                        void refresh();
                        notice('Настройки сохранены');
                      })
                    }
                  />
                </label>
              ))}
            </>
          )}
        </section>
        <section className="panel settings-panel">
          <div className="settings-heading">
            <div>
              <span className="settings-kicker">Доступ</span>
              <h2>Вход и безопасность</h2>
            </div>
            <p>Способы входа, Telegram и активные устройства.</p>
          </div>
          <div className="setting-row">
            <span>
              <strong>Электронная почта</strong>
              <small>{telegramOnly ? 'Email не подключён · используется Telegram' : user.email}</small>
            </span>
            <button className="text-button" onClick={() => setSecurity('email')}>
              Изменить
            </button>
          </div>
          <div className="setting-row">
            <span>
              <strong>Пароль</strong>
              <small>Подтверждение кодом из письма</small>
            </span>
            <button className="text-button" onClick={() => setSecurity('password')}>
              Изменить
            </button>
          </div>
          <div className="telegram-connection">
            <div className="setting-row">
              <span>
                <strong>Telegram</strong>
                <small>
                  {user.telegram_id
                    ? `Подключён · ID ${user.telegram_id}`
                    : 'Войдите через Telegram на любом устройстве и сохраните один профиль'}
                </small>
              </span>
              {user.telegram_id ? (
                <span className="connected-badge">Подключён</span>
              ) : (
                <TelegramLoginButton
                  config={telegramConfig.data}
                  disabled={action.busy}
                  onCredential={(credential: TelegramCredential) =>
                    void action.run(async () => {
                      const path =
                        'oauth_code' in credential
                          ? '/auth/telegram/oauth/link'
                          : '/auth/telegram/link';
                      await send(path, credential);
                      await refresh();
                      notice('Telegram подключён к вашему профилю');
                    })
                  }
                />
              )}
            </div>
            {!user.telegram_id && getTelegramMiniAppData() && (
              <p className="muted telegram-mini-hint">
                Вы открыли приложение внутри Telegram — кнопка использует защищённые данные Mini App.
              </p>
            )}
          </div>
          <h3>Активные сеансы</h3>
          {sessions.isPending ? (
            <Loading />
          ) : sessions.error ? (
            <Failure error={sessions.error} retry={() => void sessions.refetch()} />
          ) : (
            sessions.data.map((s) => (
              <div className="session-row" key={s.id}>
                <Monitor size={20} />
                <span>
                  <strong>{s.current ? 'Это устройство' : 'Другой сеанс'}</strong>
                  <small title={s.user_agent || ''}>
                    {s.user_agent?.slice(0, 100) || 'Браузер'}
                    <br />
                    {s.ip} · {date(s.last_used_at || s.created_at)}
                  </small>
                </span>
                <button
                  className="text-button"
                  disabled={action.busy}
                  onClick={() =>
                    void action.run(async () => {
                      await api(`/auth/sessions/${s.id}`, { method: 'DELETE' });
                      if (s.current) onLogout();
                      else {
                        void refresh();
                        notice('Сеанс завершён');
                      }
                    })
                  }
                >
                  Завершить
                </button>
              </div>
            ))
          )}
          <button
            className="text-button danger-text"
            disabled={action.busy}
            onClick={() => {
              if (window.confirm('Завершить все сеансы, включая текущий?'))
                void action.run(async () => {
                  await api('/auth/logout', { method: 'POST' });
                  onLogout();
                });
            }}
          >
            Выйти на всех устройствах
          </button>
        </section>
        <section className="panel settings-panel">
          <h2>Удаление аккаунта</h2>
          <p className="muted">Все посещения, поездки и фотографии будут удалены безвозвратно.</p>
          <button className="text-button danger-text" onClick={() => setSecurity('delete')}>
            Удалить мой аккаунт
          </button>
        </section>
      </div>
      {security && (
        <SecurityModal
          kind={security}
          user={user}
          onClose={() => setSecurity(null)}
          onLogout={onLogout}
        />
      )}
    </div>
  );
}
function SecurityModal({
  kind,
  user,
  onClose,
  onLogout,
}: {
  kind: 'password' | 'email' | 'delete';
  user: User;
  onClose: () => void;
  onLogout: () => void;
}) {
  const [email, setEmail] = useState('');
  const [current, setCurrent] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [sent, setSent] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const action = useAction();
  const notice = useNotice();
  return (
    <Modal
      title={
        kind === 'password'
          ? 'Изменить пароль'
          : kind === 'email'
            ? 'Изменить почту'
            : 'Удалить аккаунт'
      }
      onClose={onClose}
    >
      <form
        className="form-stack"
        onSubmit={(e) => {
          e.preventDefault();
          void action.run(async () => {
            if (!sent) {
              await send(
                kind === 'password'
                  ? '/auth/password/change/code'
                  : kind === 'email'
                    ? '/auth/email/change/code'
                    : '/auth/delete/code',
                kind === 'email' ? { new_email: email } : {},
              );
              setSent(true);
              return;
            }
            if (kind === 'password') {
              const session = await send<Session>('/auth/password/change', {
                current_password: current,
                new_password: password,
                code,
              });
              setToken(session.access_token);
            } else if (kind === 'email') {
              await send('/auth/email/change', { new_email: email, password: current, code });
            } else {
              if (!confirmed) throw new Error('Поставьте отметку, если готовы удалить данные.');
              await send('/auth/me', { code }, 'DELETE');
              onLogout();
              return;
            }
            void refresh();
            notice(
              kind === 'password'
                ? 'Пароль изменён, прежние сеансы завершены'
                : 'Адрес почты изменён',
            );
            onClose();
          });
        }}
      >
        <p className="muted">
          {kind === 'delete'
            ? 'Это действие нельзя отменить. Сначала можно скачать данные в профиле.'
            : `Для подтверждения отправим код ${kind === 'email' ? 'на новый адрес' : `на ${user.email}`}.`}
        </p>
        {kind === 'email' && (
          <label>
            Новая почта
            <input
              type="email"
              required
              maxLength={254}
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                setSent(false);
              }}
            />
          </label>
        )}
        {sent && (
          <>
            {kind !== 'delete' && (
              <label>
                Текущий пароль
                <input
                  type="password"
                  autoComplete="current-password"
                  required
                  minLength={8}
                  maxLength={128}
                  value={current}
                  onChange={(e) => setCurrent(e.target.value)}
                />
              </label>
            )}
            {kind === 'password' && (
              <label>
                Новый пароль
                <input
                  type="password"
                  autoComplete="new-password"
                  required
                  minLength={8}
                  maxLength={128}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </label>
            )}
            <label>
              Код из письма
              <input
                inputMode="numeric"
                autoComplete="one-time-code"
                pattern="[0-9]{6}"
                maxLength={6}
                required
                value={code}
                onChange={(e) => setCode(e.target.value)}
              />
            </label>
            {kind === 'delete' && (
              <label className="check-label">
                <input
                  type="checkbox"
                  required
                  checked={confirmed}
                  onChange={(e) => setConfirmed(e.target.checked)}
                />
                Я понимаю, что все мои данные будут удалены
              </label>
            )}
          </>
        )}
        {action.error && <Failure error={action.error} />}
        <button
          className={`button ${kind === 'delete' ? 'danger' : 'primary'}`}
          disabled={action.busy}
        >
          {action.busy
            ? 'Подождите…'
            : !sent
              ? 'Получить код'
              : kind === 'delete'
                ? 'Удалить аккаунт навсегда'
                : 'Применить изменение'}
        </button>
        {sent && (
          <button
            className="text-button"
            type="button"
            onClick={() => {
              setSent(false);
              setCode('');
            }}
          >
            Запросить новый код
          </button>
        )}
      </form>
    </Modal>
  );
}
