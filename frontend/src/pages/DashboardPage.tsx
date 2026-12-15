import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bar, BarChart, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../services/api';
import type { AnalyticsSummary, AttendanceRecord, HeatmapResponse } from '../types';

export const DashboardPage: React.FC = () => {
  const [summary, setSummary] = useState<AnalyticsSummary | null>(null);
  const [todayRows, setTodayRows] = useState<AttendanceRecord[]>([]);
  const [allRecords, setAllRecords] = useState<AttendanceRecord[]>([]);
  const [heatmap, setHeatmap] = useState<HeatmapResponse | null>(null);

  const load = async () => {
    const today = new Date().toISOString().split('T')[0];
    try {
      const [sum, att, heat] = await Promise.all([
        api.analyticsSummary(),
        api.listAttendance(),
        api.analyticsHeatmap(7),
      ]);
      setSummary(sum);
      setAllRecords(att);
      setTodayRows(att.filter((r) => r.date === today));
      setHeatmap(heat);
    } catch {}
  };

  useEffect(() => {
    load();
    const id = setInterval(load, 15000);
    return () => clearInterval(id);
  }, []);

  // Last 7 days trend
  const weeklyData = Array.from({ length: 7 }).map((_, idx) => {
    const d = new Date();
    d.setDate(d.getDate() - (6 - idx));
    const ds = d.toISOString().split('T')[0];
    const label = d.toLocaleDateString('en-US', { weekday: 'short' });
    const count = new Set(allRecords.filter((r) => r.date === ds).map((r) => r.studentId)).size;
    return { day: label, present: count };
  });

  const distData = [
    { name: 'Present', value: Math.max(0, (summary?.present_today || 0) - (summary?.late_today || 0)), color: '#00e5a0' },
    { name: 'Late', value: summary?.late_today || 0, color: '#ffc107' },
    { name: 'Absent', value: summary?.absent_today || 0, color: '#ff4444' },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="font-head text-2xl font-bold text-white">
            Attendance <span className="text-emerald-400">Dashboard</span>
          </h1>
          <p className="text-xs text-slate-400">{summary?.college_name || 'ACE Engineering College'} — Real-time overview</p>
        </div>
        <div className="flex gap-2">
          <Link to="/detect" className="btn-primary text-xs">
            Open Live Camera
          </Link>
          <Link to="/verify" className="btn-outline text-xs">
            Manual Verify
          </Link>
        </div>
      </div>

      {/* KPIs */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
        {[
          { label: 'Present Today', val: summary?.present_today ?? 0, sub: 'Marked today', color: 'border-t-emerald-400 text-emerald-400' },
          { label: 'Late Arrivals', val: summary?.late_today ?? 0, sub: 'After cutoff time', color: 'border-t-amber-400 text-amber-400' },
          { label: 'Absent Today', val: summary?.absent_today ?? 0, sub: 'Unmarked today', color: 'border-t-red-400 text-red-400' },
          { label: 'Enrolled', val: summary?.total_students ?? 0, sub: 'Total students', color: 'border-t-sky-400 text-sky-400' },
          { label: 'Defaulters', val: summary?.defaulters_count ?? 0, sub: `Below ${summary?.att_threshold ?? 75}%`, color: 'border-t-orange-400 text-orange-400' },
        ].map((k) => (
          <div key={k.label} className={`card-glass p-4 border-t-2 ${k.color.split(' ')[0]}`}>
            <div className="text-[11px] font-mono uppercase text-slate-400">{k.label}</div>
            <div className={`font-head text-3xl font-bold mt-1 ${k.color.split(' ')[1]}`}>{k.val}</div>
            <div className="text-xs text-slate-400 mt-1">{k.sub}</div>
          </div>
        ))}
      </div>

      {/* Today's Table + Live Feed */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="card-glass lg:col-span-2 overflow-hidden">
          <div className="px-5 py-3.5 border-b border-white/10 flex items-center justify-between">
            <h2 className="font-semibold text-sm text-white">Today&apos;s Attendance Log</h2>
            <Link to="/records" className="text-xs text-emerald-400 hover:underline">
              View All Records →
            </Link>
          </div>
          <div className="overflow-x-auto max-h-80">
            <table className="w-full text-left text-xs">
              <thead className="bg-white/5 text-slate-400 font-mono uppercase">
                <tr>
                  <th className="px-4 py-2.5">Student</th>
                  <th className="px-4 py-2.5">Class / Subject</th>
                  <th className="px-4 py-2.5">Time</th>
                  <th className="px-4 py-2.5">Method</th>
                  <th className="px-4 py-2.5">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {todayRows.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="px-4 py-8 text-center text-slate-500">
                      No attendance marked today yet.
                    </td>
                  </tr>
                ) : (
                  todayRows.slice(0, 20).map((r, i) => (
                    <tr key={`${r.studentId}-${i}`} className="hover:bg-white/[0.02]">
                      <td className="px-4 py-2.5 font-medium text-white">
                        {r.name} <span className="text-slate-500 font-mono">({r.studentId})</span>
                      </td>
                      <td className="px-4 py-2.5 text-slate-300">
                        {r.cls}
                        {r.subject ? ` · ${r.subject}` : ''}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-slate-300">{r.time}</td>
                      <td className="px-4 py-2.5 font-mono text-sky-300">{r.method}</td>
                      <td className="px-4 py-2.5">
                        <span
                          className={`px-2 py-0.5 rounded-full font-mono text-[10px] uppercase ${
                            r.status === 'late'
                              ? 'bg-amber-500/15 text-amber-300'
                              : r.status === 'od' || r.status === 'excused'
                              ? 'bg-purple-500/15 text-purple-300'
                              : 'bg-emerald-500/15 text-emerald-300'
                          }`}
                        >
                          {r.status}
                        </span>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card-glass p-5">
          <h2 className="font-semibold text-sm text-white mb-3">7-Day Class Heatmap Preview</h2>
          {!heatmap || heatmap.classes.length === 0 ? (
            <div className="text-xs text-slate-500 py-8 text-center">No class heatmap data</div>
          ) : (
            <div className="space-y-2.5">
              {heatmap.classes.map((row) => (
                <div key={row.cls} className="flex items-center gap-2">
                  <span className="w-16 text-xs font-mono text-slate-300 shrink-0">{row.cls}</span>
                  <div className="grid grid-cols-7 gap-1 flex-1">
                    {row.days.map((d) => (
                      <div
                        key={d.date}
                        title={`${row.cls} · ${d.date}: ${d.present}/${d.total} (${d.pct}%)`}
                        className="h-6 rounded flex items-center justify-center text-[10px] font-mono"
                        style={{
                          backgroundColor:
                            d.pct >= 75
                              ? 'rgba(0,229,160,0.35)'
                              : d.pct >= 50
                              ? 'rgba(255,193,7,0.35)'
                              : d.pct > 0
                              ? 'rgba(255,68,68,0.35)'
                              : 'rgba(255,255,255,0.06)',
                        }}
                      >
                        {d.pct > 0 ? `${d.pct}%` : '—'}
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="card-glass p-5">
          <h2 className="font-semibold text-sm text-white mb-4">Weekly Attendance Trend</h2>
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={weeklyData}>
                <XAxis dataKey="day" stroke="#64748b" fontSize={11} />
                <YAxis stroke="#64748b" fontSize={11} allowDecimals={false} />
                <Tooltip contentStyle={{ backgroundColor: '#10141c', border: '1px solid #334155', fontSize: 12 }} />
                <Bar dataKey="present" fill="#00e5a0" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card-glass p-5">
          <h2 className="font-semibold text-sm text-white mb-4">Today&apos;s Status Distribution</h2>
          <div className="h-60 flex items-center justify-center">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={distData} dataKey="value" nameKey="name" innerRadius={55} outerRadius={85} paddingAngle={3}>
                  {distData.map((entry) => (
                    <Cell key={entry.name} fill={entry.color} />
                  ))}
                </Pie>
                <Tooltip contentStyle={{ backgroundColor: '#10141c', border: '1px solid #334155', fontSize: 12 }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  );
};
