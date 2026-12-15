import React, { useEffect, useState } from 'react';
import { Database, Shield, UserPlus } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import type { AuditLogItem, Student } from '../types';

export const SettingsAuditPage: React.FC = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const [settingsMap, setSettingsMap] = useState<Record<string, string>>({});
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [jobs, setJobs] = useState<any[]>([]);
  const [students, setStudents] = useState<Student[]>([]);
  const [newUser, setNewUser] = useState({ username: '', password: '', name: '', role: 'student', student_id: '', email: '' });
  const [msg, setMsg] = useState('');

  const load = async () => {
    const [cfg, logs, sched, stu] = await Promise.all([
      api.getSettings(),
      api.auditLogs(),
      api.schedulerStatus(),
      api.listStudents(),
    ]);
    setSettingsMap(cfg);
    setAuditLogs(logs);
    setJobs(sched.jobs || []);
    setStudents(stu);
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const saveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.updateSettings({
        college_name: settingsMap.college_name || 'ACE Engineering College',
        confidence_threshold: settingsMap.confidence_threshold || '0.55',
        liveness_min_score: settingsMap.liveness_min_score || '0.50',
        late_cutoff_time: settingsMap.late_cutoff_time || '09:15',
        att_threshold: settingsMap.att_threshold || '75',
      });
      setMsg('System settings saved.');
      load();
    } catch (err: any) {
      setMsg(err.message || 'Save failed');
    }
  };

  const createUser = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.registerUser(newUser);
      setMsg(`Created ${newUser.role} account '${newUser.username}'.`);
      setNewUser({ username: '', password: '', name: '', role: 'student', student_id: '', email: '' });
      load();
    } catch (err: any) {
      setMsg(err.message || 'User creation failed');
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-head text-2xl font-bold text-white">
          System Settings, <span className="text-emerald-400">Backups &amp; Audit Logs</span>
        </h1>
        <p className="text-xs text-slate-400">Configure recognition thresholds, APScheduler jobs, portal user accounts, and view audit trail</p>
      </div>

      {msg && <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs">{msg}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <form onSubmit={saveSettings} className="card-glass p-5 space-y-3">
          <div className="font-semibold text-sm text-white flex items-center gap-2">
            <Shield className="w-4 h-4 text-emerald-400" /> Admin Recognition &amp; College Settings
          </div>
          <div>
            <label className="block text-xs font-mono text-slate-400 mb-1">College / Institution Name</label>
            <input
              disabled={!isAdmin}
              value={settingsMap.college_name || 'ACE Engineering College'}
              onChange={(e) => setSettingsMap({ ...settingsMap, college_name: e.target.value })}
              className="input-dark"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-mono text-slate-400 mb-1">Confidence Threshold (0.40–0.95)</label>
              <input
                type="number"
                step="0.01"
                min="0.4"
                max="0.95"
                disabled={!isAdmin}
                value={settingsMap.confidence_threshold || '0.55'}
                onChange={(e) => setSettingsMap({ ...settingsMap, confidence_threshold: e.target.value })}
                className="input-dark"
              />
            </div>
            <div>
              <label className="block text-xs font-mono text-slate-400 mb-1">Liveness Min Score (0.20–0.95)</label>
              <input
                type="number"
                step="0.05"
                min="0.2"
                max="0.95"
                disabled={!isAdmin}
                value={settingsMap.liveness_min_score || '0.50'}
                onChange={(e) => setSettingsMap({ ...settingsMap, liveness_min_score: e.target.value })}
                className="input-dark"
              />
            </div>
            <div>
              <label className="block text-xs font-mono text-slate-400 mb-1">Default Late Cutoff (HH:MM)</label>
              <input
                type="time"
                disabled={!isAdmin}
                value={settingsMap.late_cutoff_time || '09:15'}
                onChange={(e) => setSettingsMap({ ...settingsMap, late_cutoff_time: e.target.value })}
                className="input-dark"
              />
            </div>
            <div>
              <label className="block text-xs font-mono text-slate-400 mb-1">Defaulter Threshold (%)</label>
              <input
                type="number"
                min="50"
                max="95"
                disabled={!isAdmin}
                value={settingsMap.att_threshold || '75'}
                onChange={(e) => setSettingsMap({ ...settingsMap, att_threshold: e.target.value })}
                className="input-dark"
              />
            </div>
          </div>
          {isAdmin && <button type="submit" className="btn-primary text-xs">Save Settings</button>}
        </form>

        <div className="space-y-4">
          {/* APScheduler & Backup */}
          <div className="card-glass p-5 space-y-3">
            <div className="flex items-center justify-between">
              <div className="font-semibold text-sm text-white flex items-center gap-2">
                <Database className="w-4 h-4 text-sky-400" /> APScheduler Jobs &amp; DB Backup
              </div>
              {isAdmin && (
                <button
                  onClick={async () => {
                    const res = await api.triggerBackup();
                    setMsg(res.ok ? `Backup created: ${res.file}` : `Backup failed: ${res.error}`);
                    load();
                  }}
                  className="btn-outline text-xs"
                >
                  Backup DB Now
                </button>
              )}
            </div>
            <div className="space-y-1.5 text-xs font-mono">
              {jobs.map((j) => (
                <div key={j.id} className="p-2 rounded bg-[#1c2333] flex justify-between gap-2">
                  <span className="text-emerald-300">{j.id}</span>
                  <span className="text-slate-400 truncate">{j.next_run_time || j.trigger}</span>
                </div>
              ))}
            </div>
          </div>

          {/* Create Portal User */}
          {isAdmin && (
            <form onSubmit={createUser} className="card-glass p-5 space-y-3">
              <div className="font-semibold text-sm text-white flex items-center gap-2">
                <UserPlus className="w-4 h-4 text-purple-400" /> Create Portal Account
              </div>
              <div className="grid grid-cols-2 gap-2">
                <input required placeholder="Username" value={newUser.username} onChange={(e) => setNewUser({ ...newUser, username: e.target.value })} className="input-dark" />
                <input required type="password" placeholder="Password" value={newUser.password} onChange={(e) => setNewUser({ ...newUser, password: e.target.value })} className="input-dark" />
                <input placeholder="Display Name" value={newUser.name} onChange={(e) => setNewUser({ ...newUser, name: e.target.value })} className="input-dark" />
                <select value={newUser.role} onChange={(e) => setNewUser({ ...newUser, role: e.target.value })} className="input-dark">
                  <option value="student">Student Portal</option>
                  <option value="parent">Parent Portal</option>
                  <option value="teacher">Teacher</option>
                  <option value="admin">Admin</option>
                </select>
                {(newUser.role === 'student' || newUser.role === 'parent') && (
                  <select value={newUser.student_id} onChange={(e) => setNewUser({ ...newUser, student_id: e.target.value })} className="input-dark col-span-2">
                    <option value="">— Link Student Record —</option>
                    {students.map((s) => <option key={s.id} value={s.id}>{s.name} ({s.id})</option>)}
                  </select>
                )}
              </div>
              <button type="submit" className="btn-outline text-xs">Create Account</button>
            </form>
          )}
        </div>
      </div>

      {/* Audit Logs */}
      <div className="card-glass overflow-hidden">
        <div className="px-5 py-3.5 border-b border-white/10 font-semibold text-sm text-white">
          System Audit Trail ({auditLogs.length})
        </div>
        <div className="overflow-x-auto max-h-80">
          <table className="w-full text-left text-xs">
            <thead className="bg-white/5 text-slate-400 font-mono uppercase">
              <tr>
                <th className="px-4 py-2">Timestamp</th>
                <th className="px-4 py-2">Actor</th>
                <th className="px-4 py-2">Action</th>
                <th className="px-4 py-2">Target</th>
                <th className="px-4 py-2">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5">
              {auditLogs.map((a) => (
                <tr key={a.id}>
                  <td className="px-4 py-2 font-mono text-slate-400">{a.created_at.slice(0, 19).replace('T', ' ')}</td>
                  <td className="px-4 py-2 font-mono text-emerald-300">{a.actor_username} ({a.actor_role})</td>
                  <td className="px-4 py-2 font-mono text-sky-300">{a.action}</td>
                  <td className="px-4 py-2 font-mono">{a.entity_type}:{a.entity_id}</td>
                  <td className="px-4 py-2 text-slate-300">{a.details}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
