import React, { useEffect, useState } from 'react';
import { Bell, Send } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import type { NotificationLogItem, Student } from '../types';

export const NotificationsPage: React.FC = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const [bridge, setBridge] = useState<any>(null);
  const [notifyStatus, setNotifyStatus] = useState<any>(null);
  const [autoCfg, setAutoCfg] = useState<any>({ enabled: true, cutoffTime: '17:00', requireSession: true });
  const [logs, setLogs] = useState<NotificationLogItem[]>([]);
  const [students, setStudents] = useState<Student[]>([]);
  const [msg, setMsg] = useState('');

  const load = async () => {
    const [b, ns, ac, lg, stu] = await Promise.all([
      api.bridgeStatus(),
      api.notifyStatus(),
      api.getAutoNotifyConfig(),
      api.notifyLog(),
      api.listStudents(),
    ]);
    setBridge(b);
    setNotifyStatus(ns);
    setAutoCfg(ac);
    setLogs(lg);
    setStudents(stu);
  };

  useEffect(() => {
    load().catch(() => {});
    const id = setInterval(() => {
      api.bridgeStatus().then(setBridge).catch(() => {});
    }, 5000);
    return () => clearInterval(id);
  }, []);

  const saveSchedule = async () => {
    await api.saveAutoNotifyConfig({ enabled: autoCfg.enabled, cutoffTime: autoCfg.cutoffTime, requireSession: autoCfg.requireSession, delaySec: 2 });
    setMsg(`APScheduler daily alert cutoff saved (${autoCfg.cutoffTime}).`);
    load();
  };

  const runNow = async () => {
    setMsg('Running end-of-day absent notification sweep...');
    const res = await api.runAutoNotifyNow();
    setMsg(`Auto-run complete: ${res.sent || 0} sent, ${res.skipped || 0} skipped, ${res.failed || 0} failed (${res.reason || 'done'}).`);
    load();
  };

  const sendOne = async (sid: string) => {
    try {
      const res = await api.notifySend({ studentId: sid });
      if (res.mode === 'manual' && res.waUrl) {
        window.open(res.waUrl, '_blank');
        setMsg(`Opened WhatsApp Web fallback for ${res.name}.`);
      } else {
        setMsg(`Alert delivered to ${res.name} via ${res.channel} (${res.mode}).`);
      }
      load();
    } catch (err: any) {
      setMsg(err.message || 'Send failed');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-head text-2xl font-bold text-white">
            Automated <span className="text-emerald-400">Parent Notifications</span>
          </h1>
          <p className="text-xs text-slate-400">
            Fallback priority chain: <span className="text-emerald-300 font-mono">1. WhatsApp Bridge</span> →{' '}
            <span className="text-sky-300 font-mono">2. SMS (Twilio)</span> →{' '}
            <span className="text-purple-300 font-mono">3. Email (SMTP/SendGrid)</span>
          </p>
        </div>
        <button
          onClick={async () => {
            const res = await api.notifySendAll();
            setMsg(`Dispatched alerts for ${res.sent}/${res.total} absent students.`);
            load();
          }}
          className="btn-primary text-xs"
        >
          <Send className="w-3.5 h-3.5" /> Send Absent Alerts Now
        </button>
      </div>

      {msg && <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs">{msg}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* WhatsApp Bridge Card */}
        <div className="card-glass p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold text-sm text-white">Channel 1: Self-Hosted WhatsApp Bridge</h2>
            <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-mono ${bridge?.state === 'connected' ? 'bg-emerald-500/15 text-emerald-300' : 'bg-amber-500/15 text-amber-300'}`}>
              {bridge?.reachable ? bridge.state : 'offline'}
            </span>
          </div>

          {bridge?.state === 'connected' ? (
            <div className="text-xs text-slate-300">
              Connected as <strong className="text-emerald-300">{bridge.name}</strong> (+{bridge.phone}). Automatic absent alerts send directly.
            </div>
          ) : bridge?.state === 'qr' && bridge.qrDataUrl ? (
            <div className="text-center space-y-2">
              <img src={bridge.qrDataUrl} alt="WhatsApp QR" className="w-48 h-48 mx-auto rounded-lg bg-white p-2" />
              <p className="text-xs text-slate-400">WhatsApp → Linked Devices → Link a Device → Scan QR</p>
            </div>
          ) : (
            <div className="text-xs text-slate-400">
              Bridge offline. Start <code className="text-emerald-300">node whatsapp-bridge/bridge.js</code> or rely on SMS / Email fallbacks.
            </div>
          )}

          <div className="text-[11px] font-mono text-slate-400 pt-2 border-t border-white/10">
            Fallback Channels — Twilio SMS: {notifyStatus?.twilioConfigured ? 'Ready' : 'Not configured'} | Email SMTP/SendGrid:{' '}
            {notifyStatus?.emailConfigured ? 'Ready' : 'Not configured'}
          </div>

          {isAdmin && (
            <div className="flex gap-2">
              <button onClick={() => api.bridgeReconnect().then(load)} className="btn-outline text-xs">Reconnect</button>
              <button onClick={() => api.bridgeLogout().then(load)} className="btn-danger text-xs">Unlink / New QR</button>
            </div>
          )}
        </div>

        {/* APScheduler Config */}
        <div className="card-glass p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold text-sm text-white flex items-center gap-2">
              <Bell className="w-4 h-4 text-emerald-400" /> APScheduler End-of-Day Auto-Alerts
            </h2>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-mono text-slate-400 mb-1">End-of-Day Cutoff Time</label>
              <input
                type="time"
                disabled={!isAdmin}
                value={autoCfg.cutoffTime || '17:00'}
                onChange={(e) => setAutoCfg({ ...autoCfg, cutoffTime: e.target.value })}
                className="input-dark"
              />
            </div>
            <label className="flex items-center gap-2 text-xs text-slate-200 pt-5 cursor-pointer">
              <input
                type="checkbox"
                disabled={!isAdmin}
                checked={Boolean(autoCfg.enabled)}
                onChange={(e) => setAutoCfg({ ...autoCfg, enabled: e.target.checked })}
              />
              Enable Daily Auto-Alerts
            </label>
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              disabled={!isAdmin}
              checked={Boolean(autoCfg.requireSession)}
              onChange={(e) => setAutoCfg({ ...autoCfg, requireSession: e.target.checked })}
            />
            Require at least 1 class attendance record today (prevents holiday spam)
          </label>

          {autoCfg.lastRun && (
            <div className="p-2.5 rounded-lg bg-[#1c2333] text-[11px] font-mono text-slate-300">
              Last Run ({autoCfg.lastRun.runAt}): {autoCfg.lastRun.sent} sent, {autoCfg.lastRun.skipped} skipped, {autoCfg.lastRun.failed} failed — {autoCfg.lastRun.reason}
            </div>
          )}

          <div className="flex gap-2">
            {isAdmin && <button onClick={saveSchedule} className="btn-primary text-xs">Save Schedule</button>}
            <button onClick={runNow} className="btn-outline text-xs">Run Auto-Check Now</button>
          </div>
        </div>
      </div>

      {/* Quick Send Per Student + Delivery Log */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="card-glass overflow-hidden">
          <div className="px-4 py-3 border-b border-white/10 font-semibold text-sm text-white">Students Quick Alert</div>
          <div className="divide-y divide-white/5 max-h-80 overflow-y-auto">
            {students.map((s) => (
              <div key={s.id} className="px-4 py-2.5 flex items-center justify-between text-xs">
                <div>
                  <div className="font-medium text-white">{s.name} ({s.id})</div>
                  <div className="font-mono text-slate-400">{s.parentPhone || s.parentEmail || 'No contact'}</div>
                </div>
                <button onClick={() => sendOne(s.id)} className="btn-outline py-1 px-2.5 text-xs">Send Alert</button>
              </div>
            ))}
          </div>
        </div>

        <div className="card-glass overflow-hidden">
          <div className="px-4 py-3 border-b border-white/10 font-semibold text-sm text-white">Notification Delivery Log</div>
          <div className="divide-y divide-white/5 max-h-80 overflow-y-auto">
            {logs.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-500">No alerts sent yet</div>
            ) : (
              logs.map((l) => (
                <div key={l.id} className="p-3 text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-white">{l.student_name} · {l.phone}</span>
                    <span className={`font-mono text-[10px] uppercase px-2 py-0.5 rounded-full ${l.status === 'sent' ? 'bg-emerald-500/15 text-emerald-300' : 'bg-red-500/15 text-red-300'}`}>
                      {l.mode} ({l.status})
                    </span>
                  </div>
                  <div className="text-slate-400 line-clamp-2">{l.message}</div>
                  {l.error && <div className="text-red-400 font-mono text-[11px]">{l.error}</div>}
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
