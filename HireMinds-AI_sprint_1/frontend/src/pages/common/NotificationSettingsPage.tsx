import React, { useEffect, useState } from 'react';
import { AppLayout } from '../../components/layout/AppLayout';
import { Card } from '../../components/ui/Card';
import { Button } from '../../components/ui/Button';
import { Alert } from '../../components/ui/Alert';
import { LoadingSpinner } from '../../components/ui/LoadingSpinner';
import { notificationService } from '../../services/notificationService';
import { getErrorMessage } from '../../services/api';

// In-app notifications are always on; these are the emails a person can mute one by one.
const TYPES: { key: string; label: string; hint: string }[] = [
  { key: 'new_application', label: 'New applications', hint: 'Recruiters: someone applied to your job' },
  { key: 'application_shortlisted', label: 'Shortlisted', hint: 'You passed screening' },
  { key: 'application_not_progressed', label: 'Not progressed', hint: 'An application stopped at a stage' },
  { key: 'assessment_invited', label: 'Assessment invitations', hint: 'A test is waiting for you' },
  { key: 'interview_invited', label: 'Interview invitations', hint: 'An official interview is waiting for you' },
  { key: 'candidate_recommended', label: 'Recommended candidates', hint: 'Recruiters: a candidate passed every stage' },
  { key: 'application_moved', label: 'Other stage changes', hint: 'Manual moves and overrides' },
];

export const NotificationSettingsPage: React.FC = () => {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [emailEnabled, setEmailEnabled] = useState(true);
  const [emailAvailable, setEmailAvailable] = useState(true);
  const [muted, setMuted] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    notificationService
      .getPreferences()
      .then((p) => {
        setEmailEnabled(p.email_enabled);
        setEmailAvailable(p.email_available);
        setMuted(new Set(p.muted_email_types));
      })
      .catch((e) => setError(getErrorMessage(e)))
      .finally(() => setLoading(false));
  }, []);

  const toggleType = (key: string) => {
    setSaved(false);
    setMuted((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const p = await notificationService.updatePreferences({
        email_enabled: emailEnabled,
        muted_email_types: Array.from(muted),
      });
      setEmailEnabled(p.email_enabled);
      setMuted(new Set(p.muted_email_types));
      setSaved(true);
    } catch (e) {
      setError(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <AppLayout>
      <div className="max-w-2xl mx-auto space-y-5">
        <div>
          <h1 className="text-2xl font-bold text-slate-950">Notification settings</h1>
          <p className="text-sm text-slate-600 mt-1">
            You always see notifications in the bell. Choose which ones also reach your email.
          </p>
        </div>

        {error && <Alert variant="error">{error}</Alert>}
        {!loading && !emailAvailable && (
          <Alert variant="warning">Email is not set up on this server, so only in-app notifications are sent.</Alert>
        )}

        {loading ? (
          <LoadingSpinner />
        ) : (
          <Card>
            <label className="flex items-center justify-between gap-4 pb-4 border-b border-slate-200">
              <span>
                <span className="block text-sm font-semibold text-slate-900">Send me emails</span>
                <span className="block text-xs text-slate-600">Password reset emails are always sent.</span>
              </span>
              <input
                type="checkbox"
                checked={emailEnabled}
                onChange={(e) => {
                  setEmailEnabled(e.target.checked);
                  setSaved(false);
                }}
                className="h-4 w-4 accent-indigo-500"
                aria-label="Send me emails"
              />
            </label>

            <ul className="divide-y divide-slate-200">
              {TYPES.map((t) => (
                <li key={t.key} className="py-3">
                  <label className="flex items-center justify-between gap-4">
                    <span>
                      <span className="block text-sm text-slate-800">{t.label}</span>
                      <span className="block text-xs text-slate-500">{t.hint}</span>
                    </span>
                    <input
                      type="checkbox"
                      checked={!muted.has(t.key)}
                      disabled={!emailEnabled}
                      onChange={() => toggleType(t.key)}
                      className="h-4 w-4 accent-indigo-500"
                      aria-label={`Email me about ${t.label}`}
                    />
                  </label>
                </li>
              ))}
            </ul>

            <div className="pt-4 flex items-center gap-3">
              <Button onClick={save} disabled={saving}>
                {saving ? 'Saving...' : 'Save settings'}
              </Button>
              {saved && <span className="text-xs text-emerald-700">Saved</span>}
            </div>
          </Card>
        )}
      </div>
    </AppLayout>
  );
};
