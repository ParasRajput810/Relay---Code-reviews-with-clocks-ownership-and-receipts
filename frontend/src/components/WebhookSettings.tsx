import { useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api } from '../lib/api';

/**
 * Teams webhook for the ACTIVE sprint.
 *
 * Backend (app/api/v1/admin_sprints.py):
 *   GET  /admin/teams        -> { configured, sprint, hint }
 *   PUT  /admin/teams        body { webhook } (verifies then encrypts & saves)
 *   POST /admin/teams/test
 * Webhook is stored encrypted against the active sprint. No .env fallback.
 */

type TeamsStatus = {
  configured: boolean;
  sprint: string | null;
  hint?: string;
};

export function WebhookSettings() {
  const qc = useQueryClient();

  const [status, setStatus] = useState<TeamsStatus | null>(null);
  const [url, setUrl] = useState('');
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const loadStatus = async () => {
    try {
      const s = await api.get<TeamsStatus>('/admin/teams');
      setStatus({ configured: !!s.configured, sprint: s.sprint ?? null, hint: s.hint });
    } catch {
      setStatus({ configured: false, sprint: null });
    }
  };

  useEffect(() => {
    loadStatus();
  }, []);

  const looksLikeTeamsWebhook = (u: string) => {
    try {
      const h = new URL(u).hostname;
      return (
        h.endsWith('webhook.office.com') ||
        h.endsWith('logic.azure.com') ||
        h.endsWith('powerplatform.com')
      );
    } catch {
      return false;
    }
  };

  const save = async () => {
    const trimmed = url.trim();
    if (trimmed && !looksLikeTeamsWebhook(trimmed)) {
      setNote('That does not look like a Teams webhook URL.');
      return;
    }
    setBusy(true);
    setNote(null);
    try {
      const res = await api.put<TeamsStatus>('/admin/teams', { webhook: trimmed });
      setNote(res.configured ? 'Webhook saved and verified.' : 'Webhook removed.');
      setUrl('');
      await loadStatus();
      qc.invalidateQueries({ queryKey: ['board'] });
    } catch (e: any) {
      setNote(e?.message || 'Could not save the webhook.');
    } finally {
      setBusy(false);
    }
  };

  const test = async () => {
    setBusy(true);
    setNote(null);
    try {
      await api.post('/admin/teams/test', {});
      setNote('Test sent. Check the channel.');
    } catch (e: any) {
      setNote(e?.message || 'Test failed.');
    } finally {
      setBusy(false);
    }
  };

  const configured = !!status?.configured;

  return (
    <div className="card" style={{ padding: 22, display: 'grid', gap: 12 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
        <i
          className="ct-dot"
          style={{ background: configured ? 'var(--fresh)' : 'var(--warning)' }}
        />
        <b style={{ fontSize: 14 }}>
          Teams webhook{status?.sprint ? ` — ${status.sprint}` : ''}
        </b>
      </div>

      <p style={{ fontSize: 12, color: 'var(--ink-4)', lineHeight: 1.6 }}>
        {configured
          ? 'A webhook is set for the active sprint. Paste a new one to replace it, or leave blank and save to remove it.'
          : 'No webhook yet. In Teams: channel → More options (⋯) → Workflows → “Post to a channel when a webhook request is received” → copy the URL and paste it here.'}
      </p>

      <input
        type="url"
        placeholder="https://…webhook.office.com/… or …powerplatform.com/…"
        value={url}
        onChange={(e) => setUrl(e.target.value)}
      />

      <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
        <button className="btn btn-primary" disabled={busy} onClick={save}>
          {busy ? 'Saving…' : 'Save webhook'}
        </button>
        {configured && (
          <button className="btn" disabled={busy} onClick={test}>
            Send a test message
          </button>
        )}
        {note && <span style={{ fontSize: 12, color: 'var(--ink-3)' }}>{note}</span>}
      </div>
    </div>
  );
}