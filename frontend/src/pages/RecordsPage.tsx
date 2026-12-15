import React, { useEffect, useState } from 'react';
import { FileSpreadsheet, FileText } from 'lucide-react';
import { api, downloadProtectedFile } from '../services/api';
import type { AttendanceRecord } from '../types';

export const RecordsPage: React.FC = () => {
  const [records, setRecords] = useState<AttendanceRecord[]>([]);
  const [classes, setClasses] = useState<string[]>([]);
  const [branches, setBranches] = useState<string[]>([]);
  const [cls, setCls] = useState('');
  const [branch, setBranch] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [search, setSearch] = useState('');

  const load = async () => {
    const [att, c, b] = await Promise.all([api.listAttendance({ cls }), api.listClasses(), api.listBranches()]);
    setRecords(att);
    setClasses(c);
    setBranches(b);
  };

  useEffect(() => {
    load().catch(() => {});
  }, [cls]);

  const filtered = records.filter((r) => {
    if (dateFrom && r.date < dateFrom) return false;
    if (dateTo && r.date > dateTo) return false;
    if (search) {
      const q = search.toLowerCase();
      if (!r.name.toLowerCase().includes(q) && !r.studentId.toLowerCase().includes(q)) return false;
    }
    return true;
  });

  const buildFilterQs = () => {
    const p = new URLSearchParams();
    if (dateFrom) p.set('date_from', dateFrom);
    if (dateTo) p.set('date_to', dateTo);
    if (cls) p.set('cls', cls);
    if (branch) p.set('branch', branch);
    const s = p.toString();
    return s ? `?${s}` : '';
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-head text-2xl font-bold text-white">
            Attendance <span className="text-emerald-400">Records &amp; Exports</span>
          </h1>
          <p className="text-xs text-slate-400">Filter by date range, class, branch, or student and export Excel / College PDF Register</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => downloadProtectedFile(`/export/excel${buildFilterQs()}`, 'ace_attendance.xlsx')}
            className="btn-primary text-xs"
          >
            <FileSpreadsheet className="w-3.5 h-3.5" /> Export Excel (.xlsx)
          </button>
          <button
            onClick={() => downloadProtectedFile(`/export/pdf/register${buildFilterQs()}`, 'ace_attendance_register.pdf')}
            className="btn-outline text-xs"
          >
            <FileText className="w-3.5 h-3.5" /> College PDF Register
          </button>
          <button
            onClick={() => downloadProtectedFile(`/export/attendance.csv${buildFilterQs()}`, 'facetrack_attendance.csv')}
            className="btn-outline text-xs"
          >
            CSV
          </button>
        </div>
      </div>

      <div className="card-glass p-4 grid grid-cols-2 md:grid-cols-5 gap-3">
        <input placeholder="Search student/ID..." value={search} onChange={(e) => setSearch(e.target.value)} className="input-dark" />
        <select value={cls} onChange={(e) => setCls(e.target.value)} className="input-dark">
          <option value="">All Classes</option>
          {classes.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
        <select value={branch} onChange={(e) => setBranch(e.target.value)} className="input-dark">
          <option value="">All Branches</option>
          {branches.map((b) => <option key={b} value={b}>{b}</option>)}
        </select>
        <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="input-dark" />
        <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="input-dark" />
      </div>

      <div className="card-glass overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-white/5 text-slate-400 font-mono uppercase">
              <tr>
                <th className="px-4 py-2.5">Date</th>
                <th className="px-4 py-2.5">Time</th>
                <th className="px-4 py-2.5">Student</th>
                <th className="px-4 py-2.5">Class / Subject</th>
                <th className="px-4 py-2.5">Conf / Live</th>
                <th className="px-4 py-2.5">Method</th>
                <th className="px-4 py-2.5">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5">
              {filtered.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-500">No records found</td>
                </tr>
              ) : (
                filtered.slice(0, 250).map((r, i) => (
                  <tr key={r.id || i} className="hover:bg-white/[0.02]">
                    <td className="px-4 py-2 font-mono">{r.date}</td>
                    <td className="px-4 py-2 font-mono">{r.time || '—'}</td>
                    <td className="px-4 py-2 font-medium text-white">
                      {r.name} <span className="text-slate-500 font-mono">({r.studentId})</span>
                    </td>
                    <td className="px-4 py-2">{r.cls} {r.subject ? `· ${r.subject}` : ''}</td>
                    <td className="px-4 py-2 font-mono text-emerald-300">
                      {r.confidence} / {(r.liveness_score ?? 1).toFixed(2)}
                    </td>
                    <td className="px-4 py-2 font-mono text-sky-300">{r.method}</td>
                    <td className="px-4 py-2 uppercase font-mono">{r.status}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
