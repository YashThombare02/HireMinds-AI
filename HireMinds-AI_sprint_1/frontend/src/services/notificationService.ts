import { api } from './api';
import type { AppNotification, NotificationList, NotificationPreferences } from '../types/pipeline';

export const notificationService = {
  async list(opts: { unreadOnly?: boolean; limit?: number; offset?: number } = {}): Promise<NotificationList> {
    const res = await api.get<NotificationList>('/notifications', {
      params: { unread_only: opts.unreadOnly || undefined, limit: opts.limit, offset: opts.offset },
    });
    return {
      items: Array.isArray(res.data?.items) ? res.data.items : [],
      total: res.data?.total ?? 0,
      unread_count: res.data?.unread_count ?? 0,
    };
  },

  async markRead(id: number): Promise<AppNotification> {
    const res = await api.post<AppNotification>(`/notifications/${id}/read`);
    return res.data;
  },

  async markAllRead(): Promise<{ updated: number }> {
    const res = await api.post<{ updated: number }>('/notifications/read-all');
    return res.data;
  },

  async getPreferences(): Promise<NotificationPreferences> {
    const res = await api.get<NotificationPreferences>('/notifications/preferences');
    return res.data;
  },

  async updatePreferences(prefs: Pick<NotificationPreferences, 'email_enabled' | 'muted_email_types'>): Promise<NotificationPreferences> {
    const res = await api.put<NotificationPreferences>('/notifications/preferences', prefs);
    return res.data;
  },
};
