import React, { useEffect, useRef, useState } from 'react';
import { Camera, Download, Plus, Trash2, Upload } from 'lucide-react';
import { api, downloadProtectedFile } from '../services/api';
import { euclideanDistance, extractDescriptorFromDataUrl, loadFaceModels } from '../services/faceEngine';
import { useAuth } from '../context/AuthContext';
import type { Student } from '../types';

export const StudentsPage: React.FC = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const [students, setStudents] = useState<Student[]>([]);
  const [classes, setClasses] = useState<string[]>([]);
  const [branches, setBranches] = useState<string[]>([]);

  const [form, setForm] = useState({
    id: '',
    name: '',
    cls: '',
    section: '',
    roll: '',
    branch: '',
    year: '',
    email: '',
    phone: '',
    parentPhone: '',
    parentName: '',
  });
  // Multi-angle enrollment: up to 3 angles (Front, Slight Left, Slight Right)
  const [capturedAngles, setCapturedAngles] = useState<{ label: string; photo: string; descriptor: number[] }[]>([]);
  const [newCls, setNewCls] = useState('');
  const [newBranch, setNewBranch] = useState('');
  const [statusMsg, setStatusMsg] = useState('');

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [camOpen, setCamOpen] = useState(false);

  const load = async () => {
    const [stu, cls, br] = await Promise.all([api.listStudents(), api.listClasses(), api.listBranches()]);
    setStudents(stu);
    setClasses(cls);
    setBranches(br);
  };

  useEffect(() => {
    loadFaceModels();
    load().catch(() => {});
    return () => {
      if (streamRef.current) streamRef.current.getTracks().forEach((t) => t.stop());
    };
  }, []);

  const openRegCam = async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      setStatusMsg('Browser camera API unavailable. Open FaceTrack via http://localhost:8000.');
      return;
    }
    try {
      let s: MediaStream;
      try {
        s = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: 'user' } });
      } catch {
        s = await navigator.mediaDevices.getUserMedia({ video: true });
      }
      streamRef.current = s;
      if (videoRef.current) {
        videoRef.current.srcObject = s;
        await videoRef.current.play();
      }
      setCamOpen(true);
    } catch (err: any) {
      setStatusMsg(`Laptop camera error: ${err.message || 'Check browser camera permission'}`);
    }
  };

  const closeRegCam = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setCamOpen(false);
  };

  const processNewPhoto = async (photoData: string, angleLabel: string) => {
    setStatusMsg(`Extracting face embedding (${angleLabel})...`);
    const desc = await extractDescriptorFromDataUrl(photoData);
    if (!desc) {
      setStatusMsg('No face detected in photo. Try clearer lighting.');
      return;
    }
    // Check duplicate face against existing students
    for (const st of students) {
      const existing = st.face?.descriptors?.[0] || st.face?.descriptor;
      if (existing && euclideanDistance(desc, existing) < 0.45) {
        setStatusMsg(`Duplicate face detected — already enrolled as ${st.name} (${st.id}).`);
        return;
      }
    }
    setCapturedAngles((prev) => [...prev.slice(-2), { label: angleLabel, photo: photoData, descriptor: desc }]);
    setStatusMsg(`Captured ${angleLabel} embedding (${capturedAngles.length + 1} angle(s) stored).`);
  };

  const captureFromCam = async () => {
    const v = videoRef.current;
    if (!v) return;
    const c = document.createElement('canvas');
    c.width = v.videoWidth || 640;
    c.height = v.videoHeight || 480;
    c.getContext('2d')?.drawImage(v, 0, 0);
    const angleNames = ['Front', 'Left Angle', 'Right Angle'];
    await processNewPhoto(c.toDataURL('image/jpeg', 0.85), angleNames[capturedAngles.length % 3]);
  };

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    if (!f) return;
    const reader = new FileReader();
    reader.onload = async (ev) => {
      const dataUrl = String(ev.target?.result || '');
      await processNewPhoto(dataUrl, `Upload #${capturedAngles.length + 1}`);
    };
    reader.readAsDataURL(f);
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.id.trim() || !form.name.trim()) return;
    const face =
      capturedAngles.length > 0
        ? {
            descriptor: capturedAngles[0].descriptor,
            descriptors: capturedAngles.map((a) => a.descriptor),
            photo: capturedAngles[0].photo,
            photos: capturedAngles.map((a) => a.photo),
          }
        : null;
    try {
      await api.createStudent({ ...form, face });
      setStatusMsg(`Registered ${form.name} with ${capturedAngles.length} face angle(s).`);
      setForm({ id: '', name: '', cls: '', section: '', roll: '', branch: '', year: '', email: '', phone: '', parentPhone: '', parentName: '' });
      setCapturedAngles([]);
      load();
    } catch (err: any) {
      setStatusMsg(err.message || 'Registration failed');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-head text-2xl font-bold text-white">
            Student <span className="text-emerald-400">Management</span>
          </h1>
          <p className="text-xs text-slate-400">Multi-angle face enrollment (up to 3 angles/descriptors per student) &amp; academic catalog</p>
        </div>
        <button
          onClick={() => downloadProtectedFile('/export/students.csv', 'ace_students.csv')}
          className="btn-outline text-xs"
        >
          <Download className="w-3.5 h-3.5" /> Export Students CSV
        </button>
      </div>

      {statusMsg && <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs">{statusMsg}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Registration Form */}
        <form onSubmit={handleRegister} className="card-glass p-5 space-y-4">
          <div className="font-semibold text-sm text-white">Enroll Student &amp; Multi-Angle Face</div>
          <div className="grid grid-cols-2 gap-3">
            <input required placeholder="Student ID * (e.g. ACE2301)" value={form.id} onChange={(e) => setForm({ ...form, id: e.target.value })} className="input-dark" />
            <input required placeholder="Full Name *" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="input-dark" />
            <select value={form.cls} onChange={(e) => setForm({ ...form, cls: e.target.value })} className="input-dark">
              <option value="">— Class —</option>
              {classes.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            <input placeholder="Roll Number" value={form.roll} onChange={(e) => setForm({ ...form, roll: e.target.value })} className="input-dark" />
            <select value={form.branch} onChange={(e) => setForm({ ...form, branch: e.target.value })} className="input-dark">
              <option value="">— Branch —</option>
              {branches.map((b) => <option key={b} value={b}>{b}</option>)}
            </select>
            <select value={form.year} onChange={(e) => setForm({ ...form, year: e.target.value })} className="input-dark">
              <option value="">— Year —</option>
              <option value="1st Year">1st Year</option>
              <option value="2nd Year">2nd Year</option>
              <option value="3rd Year">3rd Year</option>
              <option value="4th Year">4th Year</option>
            </select>
            <input placeholder="Student Email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className="input-dark" />
            <input placeholder="Student Phone" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} className="input-dark" />
            <input placeholder="Parent Name" value={form.parentName} onChange={(e) => setForm({ ...form, parentName: e.target.value })} className="input-dark" />
            <input placeholder="Parent Phone (+91...)" value={form.parentPhone} onChange={(e) => setForm({ ...form, parentPhone: e.target.value })} className="input-dark" />
          </div>

          {/* Multi-Angle Preview */}
          <div className="p-3 rounded-lg bg-[#1c2333] border border-white/10 space-y-2.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-mono text-slate-300">Enrolled Angles ({capturedAngles.length}/3)</span>
              <div className="flex gap-2">
                {!camOpen ? (
                  <button type="button" onClick={openRegCam} className="btn-outline py-1 px-2.5 text-xs">
                    <Camera className="w-3.5 h-3.5" /> Laptop Camera
                  </button>
                ) : (
                  <>
                    <button type="button" onClick={captureFromCam} className="btn-primary py-1 px-2.5 text-xs">Capture Angle</button>
                    <button type="button" onClick={closeRegCam} className="btn-danger py-1 px-2.5 text-xs">Close</button>
                  </>
                )}
                <label className="btn-outline py-1 px-2.5 text-xs cursor-pointer">
                  <Upload className="w-3.5 h-3.5" /> Upload
                  <input type="file" accept="image/*" onChange={handleUpload} className="hidden" />
                </label>
              </div>
            </div>
            {camOpen && <video ref={videoRef} autoPlay playsInline muted className="w-full max-h-48 rounded-lg object-cover bg-black" />}
            {capturedAngles.length > 0 && (
              <div className="flex gap-2">
                {capturedAngles.map((a, idx) => (
                  <div key={idx} className="text-center">
                    <img src={a.photo} alt={a.label} className="w-16 h-16 rounded-lg object-cover border border-emerald-400/50" />
                    <div className="text-[10px] font-mono text-emerald-300 mt-1">{a.label}</div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <button type="submit" className="btn-primary w-full">Register Student</button>
        </form>

        {/* Registered Students Table */}
        <div className="space-y-4">
          <div className="card-glass overflow-hidden">
            <div className="px-4 py-3 border-b border-white/10 flex justify-between items-center">
              <span className="font-semibold text-sm text-white">Enrolled Students ({students.length})</span>
            </div>
            <div className="overflow-x-auto max-h-[420px]">
              <table className="w-full text-left text-xs">
                <thead className="bg-white/5 text-slate-400 font-mono uppercase">
                  <tr>
                    <th className="px-3 py-2">ID</th>
                    <th className="px-3 py-2">Name</th>
                    <th className="px-3 py-2">Class</th>
                    <th className="px-3 py-2">Angles</th>
                    <th className="px-3 py-2">Parent</th>
                    {isAdmin && <th className="px-3 py-2">Action</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/5">
                  {students.map((s) => {
                    const angles = s.face?.descriptors?.length || (s.face?.descriptor ? 1 : 0);
                    return (
                      <tr key={s.id}>
                        <td className="px-3 py-2 font-mono">{s.id}</td>
                        <td className="px-3 py-2 font-medium text-white">{s.name}</td>
                        <td className="px-3 py-2">{s.cls || '—'}</td>
                        <td className="px-3 py-2 font-mono text-emerald-300">{angles > 0 ? `${angles} angle(s)` : 'None'}</td>
                        <td className="px-3 py-2 font-mono text-slate-400">{s.parentPhone || s.phone || '—'}</td>
                        {isAdmin && (
                          <td className="px-3 py-2">
                            <button
                              onClick={async () => {
                                if (confirm(`Delete ${s.name}?`)) {
                                  await api.deleteStudent(s.id);
                                  load();
                                }
                              }}
                              className="text-red-400 hover:text-red-300"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </td>
                        )}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {isAdmin && (
            <div className="card-glass p-4 space-y-3">
              <div className="font-semibold text-sm text-white">Classes &amp; Branches</div>
              <div className="flex gap-2">
                <input placeholder="New Class (e.g. CS401)" value={newCls} onChange={(e) => setNewCls(e.target.value)} className="input-dark" />
                <button
                  onClick={async () => {
                    if (newCls.trim()) {
                      await api.addClass(newCls.trim());
                      setNewCls('');
                      load();
                    }
                  }}
                  className="btn-primary text-xs shrink-0"
                >
                  <Plus className="w-3.5 h-3.5" /> Class
                </button>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {classes.map((c) => (
                  <span key={c} className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-white/5 border border-white/10 text-xs font-mono">
                    {c}
                    <button onClick={() => api.deleteClass(c).then(load)} className="text-slate-400 hover:text-red-400">×</button>
                  </span>
                ))}
              </div>
              <div className="flex gap-2 pt-2">
                <input placeholder="New Branch" value={newBranch} onChange={(e) => setNewBranch(e.target.value)} className="input-dark" />
                <button
                  onClick={async () => {
                    if (newBranch.trim()) {
                      await api.addBranch(newBranch.trim());
                      setNewBranch('');
                      load();
                    }
                  }}
                  className="btn-outline text-xs shrink-0"
                >
                  <Plus className="w-3.5 h-3.5" /> Branch
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
