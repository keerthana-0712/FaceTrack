import React, { useEffect, useState } from 'react';
import { Trash2, Video } from 'lucide-react';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import type { CameraSource, TimetableSlot } from '../types';

export const TimetableCamerasPage: React.FC = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const [slots, setSlots] = useState<TimetableSlot[]>([]);
  const [cameras, setCameras] = useState<CameraSource[]>([]);
  const [classes, setClasses] = useState<string[]>([]);
  const [previewCamId, setPreviewCamId] = useState<number | null>(null);

  const [slotForm, setSlotForm] = useState({
    cls: 'CS301',
    subject: '',
    teacher_username: 'teacher',
    day_of_week: -1,
    start_time: '09:00',
    end_time: '10:00',
    late_after_minutes: 15,
    room: 'Block A-301',
  });

  const [camForm, setCamForm] = useState({
    name: '',
    location: '',
    cls: 'CS301',
    source_type: 'rtsp' as 'webcam' | 'rtsp' | 'http',
    stream_url: '',
    is_active: true,
  });

  const load = async () => {
    const [tt, cams, cls] = await Promise.all([api.listTimetable(), api.listCameras(), api.listClasses()]);
    setSlots(tt);
    setCameras(cams);
    setClasses(cls);
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const addSlot = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!slotForm.subject.trim()) return;
    await api.createSlot(slotForm);
    setSlotForm({ ...slotForm, subject: '' });
    load();
  };

  const addCamera = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!camForm.name.trim()) return;
    await api.createCamera(camForm);
    setCamForm({ name: '', location: '', cls: 'CS301', source_type: 'rtsp', stream_url: '', is_active: true });
    load();
  };

  const dayNames = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-head text-2xl font-bold text-white">
          Timetable &amp; <span className="text-emerald-400">IP/RTSP Cameras</span>
        </h1>
        <p className="text-xs text-slate-400">Configure period-wise subjects with late-arrival cutoff rules and classroom RTSP/HTTP cameras</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Timetable */}
        <div className="card-glass p-5 space-y-4">
          <h2 className="font-semibold text-sm text-white">Timetable Periods &amp; Late Cutoff</h2>
          <form onSubmit={addSlot} className="grid grid-cols-2 gap-2.5">
            <select value={slotForm.cls} onChange={(e) => setSlotForm({ ...slotForm, cls: e.target.value })} className="input-dark">
              {classes.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            <input required placeholder="Subject Name *" value={slotForm.subject} onChange={(e) => setSlotForm({ ...slotForm, subject: e.target.value })} className="input-dark" />
            <input type="time" value={slotForm.start_time} onChange={(e) => setSlotForm({ ...slotForm, start_time: e.target.value })} className="input-dark" />
            <input type="time" value={slotForm.end_time} onChange={(e) => setSlotForm({ ...slotForm, end_time: e.target.value })} className="input-dark" />
            <input type="number" min={0} max={60} value={slotForm.late_after_minutes} onChange={(e) => setSlotForm({ ...slotForm, late_after_minutes: Number(e.target.value) })} placeholder="Late after (min)" className="input-dark" />
            <input placeholder="Room (e.g. A-301)" value={slotForm.room} onChange={(e) => setSlotForm({ ...slotForm, room: e.target.value })} className="input-dark" />
            <button type="submit" className="btn-primary col-span-2 text-xs">Add Period Slot</button>
          </form>

          <div className="space-y-2 max-h-80 overflow-y-auto">
            {slots.map((s) => (
              <div key={s.id} className="p-3 rounded-lg bg-[#1c2333] border border-white/10 flex items-center justify-between text-xs">
                <div>
                  <div className="font-semibold text-white">{s.cls} · {s.subject}</div>
                  <div className="font-mono text-slate-400">
                    {s.day_of_week === -1 ? 'Daily' : dayNames[s.day_of_week]} · {s.start_time}–{s.end_time} · Late &gt; {s.late_after_minutes}m · {s.room}
                  </div>
                </div>
                <button onClick={() => api.deleteSlot(s.id).then(load)} className="text-red-400 hover:text-red-300">
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            ))}
          </div>
        </div>

        {/* IP / RTSP Cameras */}
        <div className="card-glass p-5 space-y-4">
          <h2 className="font-semibold text-sm text-white">Multi-Camera Sources (Laptop Cam / RTSP / IP)</h2>
          <form onSubmit={addCamera} className="grid grid-cols-2 gap-2.5">
            <input required placeholder="Camera Name *" value={camForm.name} onChange={(e) => setCamForm({ ...camForm, name: e.target.value })} className="input-dark" />
            <input placeholder="Location (e.g. Block A)" value={camForm.location} onChange={(e) => setCamForm({ ...camForm, location: e.target.value })} className="input-dark" />
            <select value={camForm.source_type} onChange={(e) => setCamForm({ ...camForm, source_type: e.target.value as any })} className="input-dark">
              <option value="rtsp">RTSP IP Camera</option>
              <option value="http">HTTP / MJPEG Camera</option>
              <option value="webcam">Built-in Laptop Camera</option>
            </select>
            <select value={camForm.cls} onChange={(e) => setCamForm({ ...camForm, cls: e.target.value })} className="input-dark">
              {classes.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            <input
              placeholder="rtsp://user:pass@192.168.1.50:554/stream1"
              value={camForm.stream_url}
              onChange={(e) => setCamForm({ ...camForm, stream_url: e.target.value })}
              className="input-dark col-span-2"
            />
            <button type="submit" className="btn-primary col-span-2 text-xs">Add Classroom Camera</button>
          </form>

          <div className="space-y-2">
            {cameras.map((c) => (
              <div key={c.id} className="p-3 rounded-lg bg-[#1c2333] border border-white/10 flex items-center justify-between gap-2 text-xs">
                <div className="min-w-0">
                  <div className="font-semibold text-white flex items-center gap-1.5">
                    <Video className="w-3.5 h-3.5 text-emerald-400" /> {c.name}
                  </div>
                  <div className="font-mono text-slate-400 truncate">
                    {c.source_type.toUpperCase()} · {c.cls} · {c.stream_url || 'Browser WebRTC'}
                  </div>
                </div>
                <div className="flex gap-2 shrink-0">
                  {c.source_type !== 'webcam' && (
                    <button onClick={() => setPreviewCamId(previewCamId === c.id ? null : c.id)} className="btn-outline py-1 px-2 text-[11px]">
                      {previewCamId === c.id ? 'Hide' : 'Snapshot'}
                    </button>
                  )}
                  {isAdmin && c.source_type !== 'webcam' && (
                    <button onClick={() => api.deleteCamera(c.id).then(load)} className="text-red-400 hover:text-red-300">
                      <Trash2 className="w-4 h-4" />
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>

          {previewCamId && (
            <div className="p-3 rounded-lg bg-black border border-white/10">
              <div className="text-[11px] font-mono text-slate-400 mb-2">OpenCV Snapshot Preview (Camera #{previewCamId})</div>
              <img src={`/api/cameras/${previewCamId}/snapshot?t=${Date.now()}`} alt="RTSP snapshot" className="w-full max-h-56 object-contain rounded" />
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
