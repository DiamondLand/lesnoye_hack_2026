import { useEffect, useState } from 'react';
import { Send } from 'lucide-react';

export type TelegramCredential = { init_data: string } | { id_token: string };

export interface TelegramConfig {
  enabled: boolean;
  client_id: string | null;
}

interface TelegramLoginResult {
  id_token?: string;
  error?: string;
}

interface TelegramLoginApi {
  auth: (
    options: {
      client_id: number;
      scope: string[];
      lang?: string;
      origin?: string;
      redirect_uri?: string;
    },
    callback: (result: TelegramLoginResult) => void,
  ) => void;
}

declare global {
  interface Window {
    Telegram?: {
      WebApp?: { initData?: string; ready: () => void; expand: () => void };
      Login?: TelegramLoginApi;
    };
  }
}

export function getTelegramMiniAppData(): string | null {
  const webApp = window.Telegram?.WebApp;
  const initData = webApp?.initData?.trim();
  if (!webApp || !initData) return null;
  webApp.ready();
  webApp.expand();
  return initData;
}

type Props = {
  config?: TelegramConfig;
  disabled?: boolean;
  onCredential: (credential: TelegramCredential) => void;
};

/** Official Telegram Login OIDC button, with Mini App initData support. */
export function TelegramLoginButton({ config, disabled, onCredential }: Props) {
  const [sdkReady, setSdkReady] = useState(Boolean(window.Telegram?.Login));
  const miniApp = getTelegramMiniAppData();

  useEffect(() => {
    if (miniApp || sdkReady || !config?.client_id) return;
    const existing = document.querySelector<HTMLScriptElement>('script[data-telegram-login]');
    if (existing) {
      existing.addEventListener('load', () => setSdkReady(Boolean(window.Telegram?.Login)), {
        once: true,
      });
      return;
    }
    const script = document.createElement('script');
    script.src = 'https://oauth.telegram.org/js/telegram-login.js';
    script.async = true;
    script.dataset.telegramLogin = 'true';
    script.onload = () => setSdkReady(Boolean(window.Telegram?.Login));
    document.head.appendChild(script);
  }, [config?.client_id, miniApp, sdkReady]);

  const open = () => {
    if (miniApp) {
      onCredential({ init_data: miniApp });
      return;
    }
    const clientId = Number(config?.client_id);
    const login = window.Telegram?.Login;
    if (!login || !Number.isSafeInteger(clientId) || clientId <= 0) return;
    login.auth(
      {
        client_id: clientId,
        scope: ['openid', 'profile'],
        lang: 'ru',
        origin: window.location.origin,
        redirect_uri: window.location.origin,
      },
      (result) => {
      if (result.id_token) onCredential({ id_token: result.id_token });
      },
    );
  };

  const configured = Boolean(config?.client_id);
  return (
    <button
      type="button"
      className="telegram-login-button"
      disabled={disabled || (!miniApp && (!configured || !sdkReady))}
      onClick={open}
    >
      <Send size={17} />
      {miniApp
        ? 'Продолжить в Telegram'
        : !configured
          ? 'Войти через Telegram'
          : sdkReady
            ? 'Войти через Telegram'
            : 'Загрузка Telegram…'}
    </button>
  );
}
