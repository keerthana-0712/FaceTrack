import React, { createContext, useContext, useEffect, useState } from 'react';
import type { AuthUser } from '../types';
import { api, clearAuthSession, getToken, setAuthSession } from '../services/api';
import { flushOfflineQueue, getOfflineQueue } from '../services/offlineQueue';

interface AuthContextValue {
  user: AuthUser | null;
  token: string | null;
  loading: boolean;
  isOnline: boolean;
  offlineCount: number;
  collegeName: string;
  login: (username: string, password: string) => Promise<AuthUser>;
  logout: () => void;
  syncOfflineNow: () => Promise<{ synced: number; remaining: number }>;
  refreshQueueCount: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<AuthUser | null>(() => {
    try {
      const raw = localStorage.getItem('facetrack_user');
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  });
  const [token, setToken] = useState<string | null>(() => getToken());
  const [loading, setLoading] = useState(true);
  const [isOnline, setIsOnline] = useState(navigator.onLine);
  const [offlineCount, setOfflineCount] = useState(0);
  const [collegeName, setCollegeName] = useState('ACE Engineering College');

  const refreshQueueCount = async () => {
    const q = await getOfflineQueue();
    setOfflineCount(q.length);
  };

  const syncOfflineNow = async () => {
    const res = await flushOfflineQueue();
    await refreshQueueCount();
    return res;
  };

  useEffect(() => {
    refreshQueueCount();
    const onQueue = () => refreshQueueCount();
    const onUnauth = () => {
      setToken(null);
      setUser(null);
    };
    const onOnline = async () => {
      setIsOnline(true);
      await syncOfflineNow();
    };
    const onOffline = () => setIsOnline(false);

    window.addEventListener('facetrack:queue-changed', onQueue);
    window.addEventListener('facetrack:unauthorized', onUnauth);
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);

    const bootstrap = async () => {
      try {
        const h = await api.health();
        if (h.college) setCollegeName(h.college);
        setIsOnline(true);
        if (getToken()) {
          const me = await api.me();
          setUser(me);
          localStorage.setItem('facetrack_user', JSON.stringify(me));
          await flushOfflineQueue();
          await refreshQueueCount();
        }
      } catch {
        setIsOnline(false);
      } finally {
        setLoading(false);
      }
    };
    bootstrap();

    const heartbeat = setInterval(async () => {
      try {
        await api.health();
        setIsOnline(true);
        if (getToken()) {
          const q = await getOfflineQueue();
          if (q.length > 0) await syncOfflineNow();
        }
      } catch {
        setIsOnline(false);
      }
    }, 15000);

    return () => {
      window.removeEventListener('facetrack:queue-changed', onQueue);
      window.removeEventListener('facetrack:unauthorized', onUnauth);
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
      clearInterval(heartbeat);
    };
  }, []);

  const login = async (username: string, password: string) => {
    const res = await api.login(username, password);
    setAuthSession(res.token, res.user);
    setToken(res.token);
    setUser(res.user);
    return res.user;
  };

  const logout = () => {
    clearAuthSession();
    setToken(null);
    setUser(null);
  };

  return (
    <AuthContext.Provider
      value={{ user, token, loading, isOnline, offlineCount, collegeName, login, logout, syncOfflineNow, refreshQueueCount }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
