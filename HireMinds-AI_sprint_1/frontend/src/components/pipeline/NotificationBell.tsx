import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Bell, CheckCheck } from 'lucide-react';
import { notificationService } from '../../services/notificationService';
import { getErrorMessage } from '../../services/api';
import type { AppNotification } from '../../types/pipeline';
import { parseServerDate } from '../../utils/datetime';

const POLL_MS = 60_000;

export const NotificationBell: React.FC = () => {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<AppNotification[]>([]);
  const [unread, setUnread] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);

  const refresh = useCallback(async () => {
    try {
      const data = await notificationService.list({ limit: 20 });
      setItems(data.items);
      setUnread(data.unread_count);
      setError(null);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoaded(true);
    }
  }, []);

  // Poll only while the tab is visible; refresh immediately when it becomes visible again.
  useEffect(() => {
    let timer: ReturnType<typeof setInterval> | undefined;
    const start = () => {
      if (timer === undefined) timer = setInterval(refresh, POLL_MS);
    };
    const stop = () => {
      if (timer !== undefined) {
        clearInterval(timer);
        timer = undefined;
      }
    };
    const onVisibility = () => {
      if (document.visibilityState === 'visible') {
        refresh();
        start();
      } else {
        stop();
      }
    };
    refresh();
    if (document.visibilityState === 'visible') start();
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      stop();
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [refresh]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const handleClick = async (n: AppNotification) => {
    setOpen(false);
    if (!n.is_read) {
      // Optimistic: the badge should drop even if the request is slow.
      setItems((prev) => prev.map((x) => (x.id === n.id ? { ...x, is_read: true } : x)));
      setUnread((c) => Math.max(0, c - 1));
      try {
        await notificationService.markRead(n.id);
      } catch {
        refresh();
      }
    }
    if (n.link && n.link.startsWith('/')) navigate(n.link);
  };

  const handleReadAll = async () => {
    try {
      await notificationService.markAllRead();
      setItems((prev) => prev.map((x) => ({ ...x, is_read: true })));
      setUnread(0);
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  return (
    <div className="relative" ref={rootRef}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-label={unread > 0 ? `Notifications, ${unread} unread` : 'Notifications'}
        aria-haspopup="true"
        aria-expanded={open}
        className="relative p-2 rounded-lg text-slate-600 hover:text-slate-950 hover:bg-slate-100 transition-colors cursor-pointer"
      >
        <Bell className="w-4 h-4" />
        {unread > 0 && (
          <span className="absolute -top-0.5 -right-0.5 min-w-[16px] h-4 px-1 rounded-full bg-rose-500 text-white text-[10px] font-bold flex items-center justify-center">
            {unread > 99 ? '99+' : unread}
          </span>
        )}
      </button>

      {open && (
        <div
          role="menu"
          aria-label="Notifications"
          className="absolute right-0 mt-2 w-80 max-w-[90vw] bg-white border border-slate-200 rounded-xl shadow-2xl z-50 overflow-hidden"
        >
          <div className="flex items-center justify-between px-4 py-3 border-b border-slate-200">
            <h3 className="text-sm font-semibold text-slate-950">Notifications</h3>
            <button
              type="button"
              onClick={handleReadAll}
              disabled={unread === 0}
              className="text-[11px] text-indigo-700 hover:text-indigo-700 disabled:text-slate-500 disabled:cursor-not-allowed flex items-center gap-1 cursor-pointer"
            >
              <CheckCheck className="w-3.5 h-3.5" /> Mark all read
            </button>
          </div>

          <div className="max-h-96 overflow-y-auto">
            {!loaded ? (
              <p className="p-4 text-xs text-slate-500">Loading...</p>
            ) : error && items.length === 0 ? (
              <p className="p-4 text-xs text-rose-700">{error}</p>
            ) : items.length === 0 ? (
              <p className="p-4 text-xs text-slate-500">You have no notifications yet.</p>
            ) : (
              <ul className="divide-y divide-slate-200/60">
                {items.map((n) => (
                  <li key={n.id}>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => handleClick(n)}
                      className={`w-full text-left px-4 py-3 hover:bg-slate-100/60 transition-colors cursor-pointer ${
                        n.is_read ? '' : 'bg-indigo-500/5'
                      }`}
                    >
                      <div className="flex items-start gap-2">
                        {!n.is_read && (
                          <span className="mt-1.5 w-2 h-2 rounded-full bg-indigo-400 shrink-0" aria-label="Unread" />
                        )}
                        <div className="min-w-0">
                          <p className={`text-xs ${n.is_read ? 'text-slate-700' : 'font-semibold text-slate-950'}`}>
                            {n.title}
                          </p>
                          <p className="text-[11px] text-slate-600 mt-0.5 line-clamp-2">{n.message}</p>
                          <p className="text-[10px] text-slate-500 mt-1">{parseServerDate(n.created_at).toLocaleString()}</p>
                        </div>
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="border-t border-slate-200 px-4 py-3">
            <Link
              to="/settings/notifications"
              role="menuitem"
              onClick={() => setOpen(false)}
              className="text-xs font-medium text-indigo-700 hover:underline"
            >
              Notification settings
            </Link>
          </div>
        </div>
      )}
    </div>
  );
};
