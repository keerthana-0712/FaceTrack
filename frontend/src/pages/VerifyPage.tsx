import React, { useEffect, useState } from 'react';
import { api } from '../services/api';
import type { AttendanceRecord, Student, VerificationItem } from '../types';

export const VerifyPage: React.FC = () => {
  const [queue, setQueue] = useState<VerificationItem[]>([]);
  const [students, setStudents] = useState<Student[]>([]);
  const [attendance, setAttendance] = useState<AttendanceRecord[]>([]);
  const [classes, setClasses] = useState<string[]>([]);
  const [selectedStudentMap, setSelectedStudentMap] = useState<Record<number, string>>({});
  const [dateVal, setDateVal] = useState(() => new Date().toISOString().split('T')[0]);
  const [clsFilter, setClsFilter] = useState('');
  const [search, setSearch] = useState('');
  const [msg, setMsg] = useState('');

  const load = async () => {
    const [q, stu, att, c] = await Promise.all([
      api.listVerifications('pending'),
      api.listStudents(),
      api.listAttendance({ date: dateVal }),
      api.listClasses(),
    ]);
    setQueue(q);
    setStudents(stu);
    setAttendance(att);
    setClasses(c);
    const map: Record<number, string> = {};
    q.forEach((item) => {
      if (item.candidateId) map[item.id] = item.candidateId;
    });
    setSelectedStudentMap(map);
  };

  useEffect(() => {
    load().catch(() => {});
  }, [dateVal]);

  const handleResolve = async (id: number, action: 'approve' | 'reject') => {
    try {
      await api.resolveVerification(id, {
        action,
        studentId: selectedStudentMap[id] || undefined,
      });
      setMsg(action === 'approve' ? 'Verification approved and attendance marked.' : 'Verification item rejected.');
      load();
    } catch (err: any) {
      setMsg(err.message || 'Action failed');
    }
  };

  const handleManualSet = async (studentId: string, status: string) => {
    try {
      await api.manualAttendance({ studentId, date: dateVal, cls: clsFilter || undefined, status });
      setMsg(`Updated ${studentId} -> ${status.toUpperCase()} for ${dateVal}`);
      load();
    } catch (err: any) {
      setMsg(err.message || 'Update failed');
    }
  };

  const attMap = new Map(attendance.map((a) => [a.studentId, a]));
  const filteredStudents = students.filter((s) => {
    if (clsFilter && s.cls !== clsFilter) return false;
    if (search && !`${s.name} ${s.id} ${s.roll}`.toLowerCase().includes(search.toLowerCase())) return false;
    return true;
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-head text-2xl font-bold text-white">
          Manual <span className="text-emerald-400">Verification &amp; Roll-Call</span>
        </h1>
        <p className="text-xs text-slate-400">Review uncertain captures and override attendance manually (logged to Audit Trail)</p>
      </div>

      {msg && <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs">{msg}</div>}

      {/* Review Queue */}
      <div className="card-glass p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold text-sm text-white">Pending Recognition Queue ({queue.length})</h2>
          <button onClick={() => api.clearVerifications().then(load)} className="btn-outline text-xs">
            Clear Queue
          </button>
        </div>

        {queue.length === 0 ? (
          <div className="text-xs text-slate-500 text-center py-6">No pending face captures to review.</div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {queue.map((item) => {
              const stu = students.find((s) => s.id === (selectedStudentMap[item.id] || item.candidateId));
              return (
                <div key={item.id} className="p-4 rounded-xl bg-[#1c2333] border border-white/10 space-y-3">
                  <div className="flex justify-between text-[11px] font-mono text-slate-400">
                    <span>{item.date} · {item.time}</span>
                    <span>{item.cls || 'General'}</span>
                  </div>
                  <div className="flex items-center gap-3">
                    {item.snapshot ? (
                      <img src={item.snapshot} alt="Snapshot" className="w-16 h-16 rounded-lg object-cover border border-white/15" />
                    ) : (
                      <div className="w-16 h-16 rounded-lg bg-black/40 flex items-center justify-center text-xs font-mono text-slate-500">CAM</div>
                    )}
                    {stu?.face?.photo ? (
                      <img src={stu.face.photo} alt="Enrolled" className="w-16 h-16 rounded-lg object-cover border border-emerald-400/40" />
                    ) : (
                      <div className="w-16 h-16 rounded-lg bg-white/5 flex items-center justify-center text-xs font-mono text-slate-500">ID</div>
                    )}
                    <div className="min-w-0">
                      <div className="text-sm font-semibold text-white truncate">{item.candidateName}</div>
                      <div className="text-[11px] font-mono text-amber-300">
                        Conf: {(parseFloat(item.confidence) * 100).toFixed(0)}% · Live: {item.liveness_score.toFixed(2)}
                      </div>
                    </div>
                  </div>
                  <select
                    value={selectedStudentMap[item.id] || ''}
                    onChange={(e) => setSelectedStudentMap({ ...selectedStudentMap, [item.id]: e.target.value })}
                    className="input-dark text-xs"
                  >
                    <option value="">— Assign Student —</option>
                    {students.map((s) => (
                      <option key={s.id} value={s.id}>{s.name} ({s.id})</option>
                    ))}
                  </select>
                  <div className="flex gap-2">
                    <button onClick={() => handleResolve(item.id, 'approve')} className="btn-primary flex-1 text-xs py-1.5">Approve</button>
                    <button onClick={() => handleResolve(item.id, 'reject')} className="btn-danger text-xs py-1.5">Reject</button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Roll-Call Override */}
      <div className="card-glass p-5 space-y-4">
        <div className="flex flex-wrap gap-3 items-center justify-between">
          <h2 className="font-semibold text-sm text-white">Manual Attendance Override</h2>
          <div className="flex flex-wrap gap-2">
            <input type="date" value={dateVal} onChange={(e) => setDateVal(e.target.value)} className="input-dark w-auto" />
            <select value={clsFilter} onChange={(e) => setClsFilter(e.target.value)} className="input-dark w-auto">
              <option value="">All Classes</option>
              {classes.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            <input placeholder="Search student..." value={search} onChange={(e) => setSearch(e.target.value)} className="input-dark w-44" />
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-white/5 text-slate-400 font-mono uppercase">
              <tr>
                <th className="px-3 py-2.5">Student</th>
                <th className="px-3 py-2.5">Class</th>
                <th className="px-3 py-2.5">Current Status</th>
                <th className="px-3 py-2.5">Method / Time</th>
                <th className="px-3 py-2.5">Set Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5">
              {filteredStudents.map((s) => {
                const rec = attMap.get(s.id);
                const status = rec?.status || 'absent';
                return (
                  <tr key={s.id}>
                    <td className="px-3 py-2.5 font-medium text-white">
                      {s.name} <span className="text-slate-500 font-mono">({s.id})</span>
                    </td>
                    <td className="px-3 py-2.5">{s.cls || '—'}</td>
                    <td className="px-3 py-2.5 uppercase font-mono">{status}</td>
                    <td className="px-3 py-2.5 font-mono text-slate-400">{rec ? `${rec.method} · ${rec.time}` : '—'}</td>
                    <td className="px-3 py-2.5">
                      <div className="flex flex-wrap gap-1.5">
                        <button onClick={() => handleManualSet(s.id, 'present')} className="px-2 py-1 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 hover:bg-emerald-500/25">Present</button>
                        <button onClick={() => handleManualSet(s.id, 'late')} className="px-2 py-1 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30 hover:bg-amber-500/25">Late</button>
                        <button onClick={() => handleManualSet(s.id, 'od')} className="px-2 py-1 rounded bg-purple-500/15 text-purple-300 border border-purple-500/30 hover:bg-purple-500/25">OD</button>
                        <button onClick={() => handleManualSet(s.id, 'absent')} className="px-2 py-1 rounded bg-red-500/15 text-red-300 border border-red-500/30 hover:bg-red-500/25">Absent</button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
