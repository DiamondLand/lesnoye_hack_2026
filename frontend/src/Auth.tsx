import { useState } from 'react';
import { ArrowRight, MapPin, Eye, EyeOff } from 'lucide-react';
import { ApiError, send, setToken, queryClient, useApi } from './api';
import type { Session } from './types';
import { Failure, useAction } from './ui';
import {
  getTelegramMiniAppData,
  TelegramLoginButton,
  type TelegramConfig,
  type TelegramCredential,
} from './TelegramLogin';
export function Auth({ onLogin }: { onLogin: () => void }) {
  const [mode, setMode] = useState<'login' | 'register' | 'password'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [sent, setSent] = useState(false);
  const [show, setShow] = useState(false);
  const [sentAt, setSentAt] = useState(0);
  const [telegramCredential, setTelegramCredential] = useState<TelegramCredential | null>(null);
  const { busy, error, run, setError } = useAction();
  const telegramConfig = useApi<TelegramConfig>('/auth/telegram/config');
  const miniAppData = getTelegramMiniAppData();
  const title =
    mode === 'login'
      ? 'С возвращением'
      : mode === 'register'
        ? 'Ваша история начинается здесь'
        : 'Восстановить доступ';
  function change(next: typeof mode) {
    setMode(next);
    setSent(false);
    setPassword('');
    setCode('');
    setError(null);
  }
  async function login(session: Session) {
    setToken(session.access_token);
    queryClient.clear();
    onLogin();
  }
  function continueWithTelegram(credential: TelegramCredential) {
    void run(async () => {
      try {
        await login(await send<Session>('/auth/telegram', credential));
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) {
          setTelegramCredential(credential);
          setMode('register');
          setSent(false);
          setError(new Error('Telegram подтверждён. Укажите почту — мы создадим единый профиль.'));
          return;
        }
        throw error;
      }
    });
  }
  return (
    <main className="auth-page">
      <section className="auth-story">
        <a href="#/" className="brand">
          Пунктир<span>·</span>
        </a>
        <div className="auth-story-copy">
          <span className="story-tag">
            <MapPin size={16} /> Места остаются с нами
          </span>
          <h1>
            Вся страна.
            <br />
            Твоя история.
          </h1>
          <p>
            Соберите места, в которых побывали,
            <br />и моменты, к которым хочется вернуться.
          </p>
        </div>
        <p className="auth-caption">Личная карта ваших путешествий по России</p>
      </section>
      <section className="auth-form-wrap">
        <form
          className="auth-form"
          onSubmit={(e) => {
            e.preventDefault();
            void run(async () => {
              if (mode !== 'login' && !sent) {
                await send('/auth/code', { email, purpose: mode });
                setSent(true);
                setSentAt(Date.now());
                return;
              }
              await login(
                await send<Session>(
                  `/auth/${mode}`,
                  mode === 'login'
                    ? { email, password }
                    : mode === 'register'
                      ? {
                          email,
                          password,
                          code,
                          ...(telegramCredential ? { telegram: telegramCredential } : {}),
                        }
                      : { email, new_password: password, code },
                ),
              );
            });
          }}
        >
          <div className="small-brand">
            Пунктир<span>·</span>
          </div>
          <h2>{title}</h2>
          <p className="muted">
            {mode === 'login'
              ? 'Войдите, чтобы продолжить путешествие.'
              : mode === 'register'
                ? 'Отмечайте открытия. Сохраняйте впечатления.'
                : 'Отправим код подтверждения на вашу почту.'}
          </p>
          <label>
            Электронная почта
            <input
              type="email"
              autoComplete="email"
              required
              maxLength={254}
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                setSent(false);
              }}
              placeholder="you@example.ru"
            />
          </label>
          {(mode === 'login' || sent) && (
            <>
              <label>
                {mode === 'password' ? 'Новый пароль' : 'Пароль'}
                <div className="password-field">
                  <input
                    type={show ? 'text' : 'password'}
                    required
                    minLength={8}
                    maxLength={128}
                    autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Не меньше 8 символов"
                  />
                  <button
                    type="button"
                    className="icon-button"
                    aria-label={show ? 'Скрыть пароль' : 'Показать пароль'}
                    onClick={() => setShow(!show)}
                  >
                    {show ? <EyeOff /> : <Eye />}
                  </button>
                </div>
              </label>
              {sent && (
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
                    placeholder="6 цифр"
                  />
                  <small>Письмо отправлено на {email}. Код действует 10 минут.</small>
                </label>
              )}
            </>
          )}
          {error && <Failure error={error} />}
          <button className="button primary" disabled={busy}>
            {busy
              ? 'Подождите…'
              : mode === 'login'
                ? 'Войти'
                : !sent
                  ? 'Получить код'
                  : mode === 'register'
                    ? 'Создать аккаунт'
                    : 'Сохранить пароль'}
            <ArrowRight size={18} />
          </button>
          {(miniAppData || telegramConfig.data?.client_id) && (
            <>
              <div className="auth-divider"><span>или</span></div>
              <TelegramLoginButton
                config={telegramConfig.data}
                disabled={busy}
                onCredential={continueWithTelegram}
              />
              {telegramCredential && mode === 'register' && (
                <small className="telegram-linked-hint">
                  Telegram будет привязан к новому профилю после подтверждения почты.
                </small>
              )}
            </>
          )}
          {sent && (
            <button
              className="text-button"
              type="button"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  if (Date.now() - sentAt < 60_000)
                    throw new Error('Повторная отправка доступна через минуту после предыдущей.');
                  await send('/auth/code', { email, purpose: mode });
                  setSentAt(Date.now());
                })
              }
            >
              Отправить код ещё раз
            </button>
          )}
          {mode === 'login' ? (
            <>
              <button className="text-button" type="button" onClick={() => change('password')}>
                Не помню пароль
              </button>
              <div className="auth-switch">
                Ещё нет аккаунта?{' '}
                <button type="button" className="text-button" onClick={() => change('register')}>
                  Зарегистрироваться
                </button>
              </div>
            </>
          ) : (
            <button className="text-button" type="button" onClick={() => change('login')}>
              Вернуться ко входу
            </button>
          )}
        </form>
      </section>
    </main>
  );
}
