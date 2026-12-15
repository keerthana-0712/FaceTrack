import React, { useEffect, useState } from 'react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import type { AnalyticsSummary, AttendanceRecord, LeaveRequest } from '../types';

export const StudentPortalPage: React.FC = () => {
  const { user, collegeName } = useAuth();
  const [summary, setSummary] = useState<AnalyticsSummary | null>(null);
  const [records, setRecords] = useState<AttendanceRecord[]>([]);
  const [leaves, setLeaves] = useState<LeaveRequest[]>([]);
  const [leaveType, setLeaveType] = useState<'medical' | 'od' | 'personal'>('medical');
  const [startDate, setStartDate] = useState(() => new Date().toISOString().split('T')[0]);
  const [endDate, setEndDate] = useState(() => new Date().toISOString().split('T')[0]);
  const [reason, setReason] = useState('');
  const [msg, setMsg] = useState('');

  const load = async () => {
    try {
      const [sum, att, lv] = await Promise.all([api.analyticsSummary(), api.listAttendance(), api.listLeaves()]);
      setSummary(sum);
      setRecords(att);
      setLeaves(lv);
    } catch {}
  };

  useEffect(() => {
    load();
  }, []);

  const handleApplyLeave = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg('');
    try {
      await api.submitLeave({
        student_id: user?.student_id || undefined,
        leave_type: leaveType,
        start_date: startDate,
        end_date: endDate,
        reason,
      });
      setReason('');
      setMsg('Leave / OD request submitted successfully.');
      load();
    } catch (err: any) {
      setMsg(err.message || 'Submission failed');
    }
  };

  const myStats = summary?.students?.[0];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-head text-2xl font-bold text-white">
          Student &amp; Parent <span className="text-emerald-400">Portal</span>
        </h1>
        <p className="text-xs text-slate-400">
          {collegeName} · Linked Student ID: <span className="font-mono text-emerald-300">{user?.student_id || 'Unlinked'}</span>
        </p>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div className="card-glass p-4 border-t-2 border-t-emerald-400">
          <div className="text-[11px] font-mono uppercase text-slate-400">Overall Attendance</div>
          <div className="font-head text-3xl font-bold text-emerald-400 mt-1">{myStats?.pct ?? 0}%</div>
          <div className="text-xs text-slate-400 mt-1">{myStats?.status_label || '—'}</div>
        </div>
        <div className="card-glass p-4 border-t-2 border-t-sky-400">
          <div className="text-[11px] font-mono uppercase text-slate-400">Days Present</div>
          <div className="font-head text-3xl font-bold text-sky-400 mt-1">{myStats?.present ?? 0}</div>
          <div className="text-xs text-slate-400 mt-1">of {myStats?.total_days ?? 0} days</div>
        </div>
        <div className="card-glass p-4 border-t-2 border-t-amber-400">
          <div className="text-[11px] font-mono uppercase text-slate-400">Late Arrivals</div>
          <div className="font-head text-3xl font-bold text-amber-400 mt-1">{myStats?.late ?? 0}</div>
          <div className="text-xs text-slate-400 mt-1">After class cutoff</div>
        </div>
        <div className="card-glass p-4 border-t-2 border-t-purple-400">
          <div className="text-[11px] font-mono uppercase text-slate-400">OD / Excused</div>
          <div className="font-head text-3xl font-bold text-purple-400 mt-1">{myStats?.od_excused ?? 0}</div>
          <div className="text-xs text-slate-400 mt-1">Approved leaves</div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="card-glass p-5">
          <h2 className="font-semibold text-sm text-white mb-4">Apply for Medical Leave / On-Duty (OD)</h2>
          {msg && <div className="mb-3 p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs">{msg}</div>}
          <form onSubmit={handleApplyLeave} className="space-y-3">
            <div>
              <label className="block text-xs font-mono text-slate-400 mb-1">Request Type</label>
              <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as any)} className="input-dark">
                <option value="medical">Medical Leave (Excused)</option>
                <option value="od">On-Duty / Event (OD)</option>
                <option value="personal">Personal Leave</option>
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-mono text-slate-400 mb-1">From Date</label>
                <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className="input-dark" required />
              </div>
              <div>
                <label className="block text-xs font-mono text-slate-400 mb-1">To Date</label>
                <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} className="input-dark" required />
              </div>
            </div>
            <div>
              <label className="block text-xs font-mono text-slate-400 mb-1">Reason</label>
              <textarea
                rows={3}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Describe medical reason, workshop, hackathon, etc."
                className="input-dark"
                required
              />
            </div>
            <button type="submit" className="btn-primary w-full">
              Submit Request
            </button>
          </form>
        </div>

        <div className="card-glass p-5">
          <h2 className="font-semibold text-sm text-white mb-4">My Leave / OD Applications</h2>
          <div className="space-y-2.5 max-h-72 overflow-y-auto">
            {leaves.length === 0 ? (
              <p className="text-xs text-slate-500 text-center py-6">No leave or OD applications yet.</p>
            ) : (
              leaves.map((lv) => (
                <div key={lv.id} className="p-3 rounded-lg bg-[#1c2333] border border-white/5 flex items-start justify-between gap-3">
                  <div>
                    <div className="text-xs font-semibold text-white uppercase">
                      {lv.leave_type} · {lv.start_date} → {lv.end_date}
                    </div>
                    <div className="text-xs text-slate-400 mt-0.5">{lv.reason}</div>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-mono uppercase shrink-0 ${
                      lv.status === 'approved'
                        ? 'bg-emerald-500/15 text-emerald-300'
                        : lv.status === 'rejected'
                        ? 'bg-red-500/15 text-red-300'
                        : 'bg-amber-500/15 text-amber-300'
                    }`}
                  >
                    {lv.status}
                  </span>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      <div className="card-glass overflow-hidden">
        <div className="px-5 py-3.5 border-b border-white/10 font-semibold text-sm text-white">Recent Attendance History</div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-white/5 text-slate-400 font-mono uppercase">
              <tr>
                <th className="px-4 py-2.5">Date</th>
                <th className="px-4 py-2.5">Time</th>
                <th className="px-4 py-2.5">Class / Subject</th>
                <th className="px-4 py-2.5">Method</th>
                <th className="px-4 py-2.5">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5">
              {records.slice(0, 30).map((r, i) => (
                <tr key={i}>
                  <td className="px-4 py-2 font-mono">{r.date}</td>
                  <td className="px-4 py-2 font-mono">{r.time || '—'}</td>
                  <td className="px-4 py-2">{r.cls} {r.subject ? `· ${r.subject}` : ''}</td>
                  <td className="px-4 py-2 font-mono text-slate-400">{r.method}</td>
                  <td className="px-4 py-2 uppercase font-mono text-emerald-300">{r.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
