import React, { useEffect, useState } from 'react';
import { Bar, BarChart, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { FileSpreadsheet, FileText } from 'lucide-react';
import { api, downloadProtectedFile } from '../services/api';
import type { AnalyticsSummary, HeatmapResponse } from '../types';

export const AnalyticsPage: React.FC = () => {
  const [summary, setSummary] = useState<AnalyticsSummary | null>(null);
  const [heatmap, setHeatmap] = useState<HeatmapResponse | null>(null);
  const [days, setDays] = useState(14);

  useEffect(() => {
    Promise.all([api.analyticsSummary(), api.analyticsHeatmap(days)])
      .then(([sum, hm]) => {
        setSummary(sum);
        setHeatmap(hm);
      })
      .catch(() => {});
  }, [days]);

  const students = summary?.students || [];
  const defaulters = summary?.defaulters || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-head text-2xl font-bold text-white">
            Analytics, <span className="text-emerald-400">Heatmap &amp; Defaulters</span>
          </h1>
          <p className="text-xs text-slate-400">
            Attendance % per student · Defaulters below {summary?.att_threshold ?? 75}% · Class × Date Heatmap · Weekly/Monthly PDF Reports
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button onClick={() => downloadProtectedFile('/export/excel', 'ace_analytics.xlsx')} className="btn-primary text-xs">
            <FileSpreadsheet className="w-3.5 h-3.5" /> Excel (.xlsx)
          </button>
          <button onClick={() => downloadProtectedFile('/export/pdf/summary?period=Weekly', 'ace_weekly_report.pdf')} className="btn-outline text-xs">
            <FileText className="w-3.5 h-3.5" /> Weekly PDF
          </button>
          <button onClick={() => downloadProtectedFile('/export/pdf/summary?period=Monthly', 'ace_monthly_report.pdf')} className="btn-outline text-xs">
            <FileText className="w-3.5 h-3.5" /> Monthly PDF
          </button>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div className="card-glass p-4 border-t-2 border-t-emerald-400">
          <div className="text-[11px] font-mono uppercase text-slate-400">Avg Attendance</div>
          <div className="font-head text-3xl font-bold text-emerald-400 mt-1">{summary?.avg_pct ?? 0}%</div>
        </div>
        <div className="card-glass p-4 border-t-2 border-t-orange-400">
          <div className="text-[11px] font-mono uppercase text-slate-400">Defaulters (&lt;{summary?.att_threshold ?? 75}%)</div>
          <div className="font-head text-3xl font-bold text-orange-400 mt-1">{defaulters.length}</div>
        </div>
        <div className="card-glass p-4 border-t-2 border-t-sky-400">
          <div className="text-[11px] font-mono uppercase text-slate-400">Active Class Days</div>
          <div className="font-head text-3xl font-bold text-sky-400 mt-1">{summary?.total_days ?? 0}</div>
        </div>
        <div className="card-glass p-4 border-t-2 border-t-purple-400">
          <div className="text-[11px] font-mono uppercase text-slate-400">Enrolled Students</div>
          <div className="font-head text-3xl font-bold text-purple-400 mt-1">{summary?.total_students ?? 0}</div>
        </div>
      </div>

      {/* Class-wise Heatmap */}
      <div className="card-glass p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold text-sm text-white">Class-wise Attendance Heatmap (Date × Class)</h2>
          <select value={days} onChange={(e) => setDays(Number(e.target.value))} className="input-dark w-auto text-xs">
            <option value={7}>Last 7 Days</option>
            <option value={14}>Last 14 Days</option>
            <option value={30}>Last 30 Days</option>
          </select>
        </div>
        {heatmap && (
          <div className="overflow-x-auto">
            <table className="w-full text-[11px] font-mono">
              <thead>
                <tr className="text-slate-400">
                  <th className="text-left py-2 pr-3">Class</th>
                  {heatmap.dates.map((d) => (
                    <th key={d} className="px-1 py-2 text-center">{d.slice(5)}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {heatmap.classes.map((row) => (
                  <tr key={row.cls}>
                    <td className="py-1.5 pr-3 text-white font-semibold">{row.cls}</td>
                    {row.days.map((c) => (
                      <td key={c.date} className="p-0.5">
                        <div
                          title={`${row.cls} on ${c.date}: ${c.present}/${c.total} (${c.pct}%)`}
                          className="h-7 min-w-[34px] rounded flex items-center justify-center text-[10px]"
                          style={{
                            backgroundColor:
                              c.pct >= 75
                                ? 'rgba(0,229,160,0.4)'
                                : c.pct >= 50
                                ? 'rgba(255,193,7,0.4)'
                                : c.pct > 0
                                ? 'rgba(255,68,68,0.4)'
                                : 'rgba(255,255,255,0.05)',
                          }}
                        >
                          {c.pct > 0 ? `${c.pct}%` : '·'}
                        </div>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Bar Chart + Defaulter Table */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="card-glass p-5">
          <h2 className="font-semibold text-sm text-white mb-4">Student Attendance %</h2>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={students.slice(0, 15)} layout="vertical">
                <XAxis type="number" domain={[0, 100]} stroke="#64748b" fontSize={11} />
                <YAxis type="category" dataKey="name" width={110} stroke="#94a3b8" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: '#10141c', border: '1px solid #334155', fontSize: 12 }} />
                <Bar dataKey="pct" radius={[0, 6, 6, 0]}>
                  {students.slice(0, 15).map((s) => (
                    <Cell key={s.id} fill={s.pct >= 75 ? '#00e5a0' : s.pct >= 50 ? '#ffc107' : '#ff4444'} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card-glass overflow-hidden">
          <div className="px-5 py-3.5 border-b border-white/10 flex justify-between items-center">
            <h2 className="font-semibold text-sm text-white">Defaulter Report (&lt;{summary?.att_threshold ?? 75}%)</h2>
            <span className="text-xs font-mono text-orange-400">{defaulters.length} at risk</span>
          </div>
          <div className="overflow-x-auto max-h-72">
            <table className="w-full text-left text-xs">
              <thead className="bg-white/5 text-slate-400 font-mono uppercase">
                <tr>
                  <th className="px-3 py-2">Student</th>
                  <th className="px-3 py-2">Class</th>
                  <th className="px-3 py-2">Present</th>
                  <th className="px-3 py-2">Absent</th>
                  <th className="px-3 py-2">%</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {defaulters.length === 0 ? (
                  <tr><td colSpan={5} className="px-3 py-8 text-center text-slate-500">No defaulters right now</td></tr>
                ) : (
                  defaulters.map((d) => (
                    <tr key={d.id}>
                      <td className="px-3 py-2 text-white font-medium">{d.name} <span className="font-mono text-slate-500">({d.id})</span></td>
                      <td className="px-3 py-2">{d.cls}</td>
                      <td className="px-3 py-2 text-emerald-400">{d.present}</td>
                      <td className="px-3 py-2 text-red-400">{d.absent}</td>
                      <td className="px-3 py-2 font-mono font-bold text-red-400">{d.pct}%</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
};
