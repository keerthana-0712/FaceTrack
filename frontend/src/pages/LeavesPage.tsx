import React, { useEffect, useState } from 'react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import type { LeaveRequest, Student } from '../types';

export const LeavesPage: React.FC = () => {
  const { user } = useAuth();
  const isStaff = user?.role === 'admin' || user?.role === 'teacher';
  const [leaves, setLeaves] = useState<LeaveRequest[]>([]);
  const [students, setStudents] = useState<Student[]>([]);
  const [studentId, setStudentId] = useState(user?.student_id || '');
  const [leaveType, setLeaveType] = useState<'medical' | 'od' | 'personal'>('medical');
  const [startDate, setStartDate] = useState(() => new Date().toISOString().split('T')[0]);
  const [endDate, setEndDate] = useState(() => new Date().toISOString().split('T')[0]);
  const [reason, setReason] = useState('');
  const [msg, setMsg] = useState('');

  const load = async () => {
    const [lv, stu] = await Promise.all([api.listLeaves('all'), api.listStudents()]);
    setLeaves(lv);
    setStudents(stu);
    if (!studentId && stu.length > 0) setStudentId(stu[0].id);
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.submitLeave({ student_id: studentId || undefined, leave_type: leaveType, start_date: startDate, end_date: endDate, reason });
      setReason('');
      setMsg('Leave / OD application submitted.');
      load();
    } catch (err: any) {
      setMsg(err.message || 'Failed');
    }
  };

  const review = async (id: number, action: 'approve' | 'reject') => {
    await api.reviewLeave(id, action, action === 'approve' ? 'Approved by staff' : 'Rejected by staff');
    setMsg(`Request #${id} ${action}d — attendance updated automatically.`);
    load();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-head text-2xl font-bold text-white">
          Leave &amp; <span className="text-emerald-400">On-Duty (OD) Workflow</span>
        </h1>
        <p className="text-xs text-slate-400">Approving requests automatically updates attendance to Excused or OD</p>
      </div>

      {msg && <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs">{msg}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <form onSubmit={submit} className="card-glass p-5 space-y-3">
          <h2 className="font-semibold text-sm text-white">Submit Leave / OD Request</h2>
          {isStaff && (
            <select value={studentId} onChange={(e) => setStudentId(e.target.value)} className="input-dark">
              {students.map((s) => <option key={s.id} value={s.id}>{s.name} ({s.id})</option>)}
            </select>
          )}
          <select value={leaveType} onChange={(e) => setLeaveType(e.target.value as any)} className="input-dark">
            <option value="medical">Medical Leave (Excused)</option>
            <option value="od">On-Duty / Event (OD)</option>
            <option value="personal">Personal Leave</option>
          </select>
          <div className="grid grid-cols-2 gap-2">
            <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className="input-dark" required />
            <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} className="input-dark" required />
          </div>
          <textarea required rows={3} placeholder="Reason / Event details..." value={reason} onChange={(e) => setReason(e.target.value)} className="input-dark" />
          <button type="submit" className="btn-primary w-full text-xs">Submit Request</button>
        </form>

        <div className="card-glass lg:col-span-2 overflow-hidden">
          <div className="px-5 py-3.5 border-b border-white/10 font-semibold text-sm text-white">
            Applications ({leaves.length})
          </div>
          <div className="divide-y divide-white/5 max-h-[460px] overflow-y-auto">
            {leaves.length === 0 ? (
              <div className="p-8 text-center text-xs text-slate-500">No leave or OD requests yet.</div>
            ) : (
              leaves.map((lv) => (
                <div key={lv.id} className="p-4 flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="text-sm font-semibold text-white">
                      {lv.student_name} <span className="font-mono text-xs text-slate-400">({lv.student_id} · {lv.cls})</span>
                    </div>
                    <div className="text-xs font-mono text-sky-300 mt-0.5 uppercase">
                      {lv.leave_type} · {lv.start_date} to {lv.end_date}
                    </div>
                    <div className="text-xs text-slate-300 mt-1">{lv.reason}</div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span
                      className={`px-2.5 py-0.5 rounded-full text-[10px] font-mono uppercase ${
                        lv.status === 'approved'
                          ? 'bg-emerald-500/15 text-emerald-300'
                          : lv.status === 'rejected'
                          ? 'bg-red-500/15 text-red-300'
                          : 'bg-amber-500/15 text-amber-300'
                      }`}
                    >
                      {lv.status}
                    </span>
                    {isStaff && lv.status === 'pending' && (
                      <>
                        <button onClick={() => review(lv.id, 'approve')} className="btn-primary py-1 px-2.5 text-xs">Approve</button>
                        <button onClick={() => review(lv.id, 'reject')} className="btn-danger py-1 px-2.5 text-xs">Reject</button>
                      </>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
