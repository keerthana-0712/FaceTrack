import React, { useEffect, useRef, useState } from 'react';
import { Camera, CheckCircle2, ShieldAlert, Users, WifiOff } from 'lucide-react';
import { api } from '../services/api';
import { buildMultiAngleMatcher, detectMultiFaces, LivenessTracker, loadFaceModels } from '../services/faceEngine';
import { enqueueOfflineAttendance } from '../services/offlineQueue';
import { useAuth } from '../context/AuthContext';
import type { AttendanceRecord, CameraSource, Student, TimetableSlot } from '../types';

export const LiveDetectPage: React.FC = () => {
  const { isOnline, refreshQueueCount } = useAuth();
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const livenessRef = useRef<LivenessTracker>(new LivenessTracker());
  const loopTimerRef = useRef<number | null>(null);
  const detectingRef = useRef(false);

  const [modelsReady, setModelsReady] = useState(false);
  const [students, setStudents] = useState<Student[]>([]);
  const [classes, setClasses] = useState<string[]>([]);
  const [slots, setSlots] = useState<TimetableSlot[]>([]);
  const [cameras, setCameras] = useState<CameraSource[]>([]);
  const [localDevices, setLocalDevices] = useState<MediaDeviceInfo[]>([]);

  const [selectedCameraId, setSelectedCameraId] = useState<string>('webcam');
  const [selectedCls, setSelectedCls] = useState<string>('');
  const [selectedSlotId, setSelectedSlotId] = useState<string>('');
  const [mode, setMode] = useState<'auto' | 'manual' | 'verify'>('auto');
  const [confThreshold, setConfThreshold] = useState<number>(55);
  const [minLiveness, setMinLiveness] = useState<number>(0.5);
  const [requireLiveness, setRequireLiveness] = useState<boolean>(true);

  const [camActive, setCamActive] = useState(false);
  const [detecting, setDetecting] = useState(false);
  const [livenessInfo, setLivenessInfo] = useState<{ score: number; blink: boolean; motion: number }>({
    score: 0,
    blink: false,
    motion: 0,
  });
  const [facesInFrame, setFacesInFrame] = useState(0);
  const [feed, setFeed] = useState<{ name: string; id: string; status: string; conf: string; time: string; offline?: boolean }[]>([]);
  const [notice, setNotice] = useState<string>('');
  const markedSessionRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    loadFaceModels().then(setModelsReady);
    refreshLocalCameras();
    Promise.all([
      api.listStudents(),
      api.listClasses(),
      api.listTimetable(),
      api.listCameras(),
      api.getSettings(),
    ])
      .then(([stu, cls, tt, cams, cfg]) => {
        setStudents(stu);
        setClasses(cls);
        setSlots(tt);
        setCameras(cams);
        if (cfg.confidence_threshold) setConfThreshold(Math.round(parseFloat(cfg.confidence_threshold) * 100));
        if (cfg.liveness_min_score) setMinLiveness(parseFloat(cfg.liveness_min_score));
      })
      .catch(() => {});

    return () => stopCamera();
  }, []);

  const refreshLocalCameras = async () => {
    try {
      if (!navigator.mediaDevices?.enumerateDevices) return;
      const all = await navigator.mediaDevices.enumerateDevices();
      setLocalDevices(all.filter((d) => d.kind === 'videoinput'));
    } catch {}
  };

  const activeCamera = cameras.find((c) => String(c.id) === selectedCameraId);
  const isIpStream = Boolean(activeCamera && activeCamera.source_type !== 'webcam');

  const startCamera = async () => {
    setNotice('');
    livenessRef.current.reset();
    if (isIpStream && activeCamera) {
      setCamActive(true);
      setNotice(`Connected to classroom IP/RTSP camera: ${activeCamera.name}`);
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      setNotice('Browser camera API unavailable. Open FaceTrack on http://localhost:8000 in Chrome or Edge.');
      return;
    }
    const chosenDeviceId = selectedCameraId.startsWith('device:') ? selectedCameraId.slice(7) : undefined;
    try {
      let stream: MediaStream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: chosenDeviceId
            ? { deviceId: { exact: chosenDeviceId }, width: { ideal: 1280 }, height: { ideal: 720 } }
            : { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: 'user' },
        });
      } catch {
        stream = await navigator.mediaDevices.getUserMedia({
          video: chosenDeviceId ? { deviceId: { exact: chosenDeviceId } } : true,
        });
      }
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      await refreshLocalCameras();
      const trackLabel = stream.getVideoTracks()[0]?.label || 'Built-in Laptop Camera';
      setCamActive(true);
      setNotice(`Laptop camera active (${trackLabel}) — detects up to 10 students simultaneously in one frame.`);
    } catch (err: any) {
      setNotice(`Laptop camera error: ${err.message || 'Check browser camera permissions'}`);
    }
  };

  const stopCamera = () => {
    detectingRef.current = false;
    setDetecting(false);
    if (loopTimerRef.current) clearTimeout(loopTimerRef.current);
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    if (videoRef.current) videoRef.current.srcObject = null;
    setCamActive(false);
    setFacesInFrame(0);
  };

  const captureCrop = (box: { x: number; y: number; width: number; height: number } | null): string | undefined => {
    const v = videoRef.current;
    if (!v || !v.videoWidth) return undefined;
    const c = document.createElement('canvas');
    if (box) {
      const pad = Math.round(Math.max(box.width, box.height) * 0.35);
      const sx = Math.max(0, Math.round(box.x - pad));
      const sy = Math.max(0, Math.round(box.y - pad));
      const sw = Math.min(v.videoWidth - sx, Math.round(box.width + pad * 2));
      const sh = Math.min(v.videoHeight - sy, Math.round(box.height + pad * 2));
      c.width = 160;
      c.height = 160;
      c.getContext('2d')?.drawImage(v, sx, sy, sw, sh, 0, 0, 160, 160);
    } else {
      c.width = 240;
      c.height = 180;
      c.getContext('2d')?.drawImage(v, 0, 0, 240, 180);
    }
    return c.toDataURL('image/jpeg', 0.72);
  };

  const handleBatchDetections = async (forceMark = false) => {
    const v = videoRef.current;
    if (!v || !modelsReady) return;
    const detections = await detectMultiFaces(v);
    setFacesInFrame(detections.length);

    // Draw boxes
    const canvas = canvasRef.current;
    if (canvas) {
      const w = v.offsetWidth || 640;
      const h = v.offsetHeight || 480;
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext('2d');
      if (ctx) {
        ctx.clearRect(0, 0, w, h);
        const sx = w / (v.videoWidth || w);
        const sy = h / (v.videoHeight || h);
        const matcher = buildMultiAngleMatcher(students, 1 - confThreshold / 100);

        // Compute liveness from primary face landmarks
        let liveScore = 1.0;
        let blink = false;
        let motion = 0;
        if (detections.length > 0) {
          const ev = livenessRef.current.evaluate(detections[0].landmarks);
          liveScore = ev.score;
          blink = ev.blinkDetected;
          motion = ev.motionDelta;
          setLivenessInfo({ score: liveScore, blink, motion });
        }

        const batchToMark: AttendanceRecord[] = [];
        const today = new Date().toISOString().split('T')[0];
        const timeStr = new Date().toTimeString().slice(0, 5);
        const chosenSlot = slots.find((s) => String(s.id) === selectedSlotId);

        for (const det of detections.slice(0, 10)) {
          const box = det.detection.box;
          let label = 'Unknown';
          let color = '#ff4444';
          let matchId = '';
          let conf = 0;

          if (matcher) {
            const best = matcher.findBestMatch(det.descriptor);
            if (best.label !== 'unknown') {
              conf = Math.max(0, 1 - best.distance);
              if (conf >= confThreshold / 100) {
                const [sid, sname] = best.label.split('|');
                matchId = sid;
                label = `${sname} ${(conf * 100).toFixed(0)}%`;
                color = '#00e5a0';
              }
            }
          }

          ctx.strokeStyle = color;
          ctx.lineWidth = 2;
          ctx.strokeRect(box.x * sx, box.y * sy, box.width * sx, box.height * sy);
          ctx.fillStyle = color;
          ctx.fillRect(box.x * sx, box.y * sy - 22, Math.max(110, label.length * 7.5), 20);
          ctx.fillStyle = color === '#ff4444' ? '#fff' : '#000';
          ctx.font = '600 11px DM Mono, monospace';
          ctx.fillText(label, box.x * sx + 6, box.y * sy - 7);

          const shouldProcess = mode === 'auto' || forceMark || mode === 'verify';
          if (!shouldProcess) continue;

          const livenessPassed = !requireLiveness || liveScore >= minLiveness;
          if (!livenessPassed) {
            setNotice(`Spoof protection active: blink or move slightly (liveness ${liveScore.toFixed(2)} < ${minLiveness.toFixed(2)})`);
            continue;
          }

          if (mode === 'verify' || !matchId) {
            if (forceMark || mode === 'verify') {
              const key = `ver:${matchId || 'unk'}:${today}`;
              if (!markedSessionRef.current.has(key)) {
                markedSessionRef.current.add(key);
                api.createVerification({
                  candidateId: matchId,
                  candidateName: matchId ? label.split(' ')[0] : 'Unknown',
                  cls: selectedCls || chosenSlot?.cls || 'General',
                  subject: chosenSlot?.subject || '',
                  timetable_slot_id: chosenSlot?.id || null,
                  date: today,
                  time: timeStr,
                  confidence: conf.toFixed(2),
                  liveness_score: liveScore,
                  snapshot: captureCrop(box),
                }).catch(() => {});
              }
            }
            continue;
          }

          const dedupKey = `${matchId}:${today}:${chosenSlot?.id || selectedCls || 'day'}`;
          if (!markedSessionRef.current.has(dedupKey)) {
            markedSessionRef.current.add(dedupKey);
            const stuObj = students.find((x) => x.id === matchId);
            batchToMark.push({
              studentId: matchId,
              name: stuObj?.name || matchId,
              cls: selectedCls || chosenSlot?.cls || stuObj?.cls || 'General',
              subject: chosenSlot?.subject || '',
              timetable_slot_id: chosenSlot?.id || null,
              date: today,
              time: timeStr,
              confidence: conf.toFixed(2),
              liveness_score: liveScore,
              status: 'present',
              method: 'live',
              camera_id: selectedCameraId,
            });
          }
        }

        if (batchToMark.length > 0) {
          if (isOnline) {
            try {
              // Validate liveness on backend endpoint
              if (requireLiveness) {
                await api.verifyLiveness({
                  liveness_score: liveScore,
                  blink_detected: blink,
                  motion_delta: motion,
                  camera_id: selectedCameraId,
                });
              }
              const res = await api.bulkAttendance(batchToMark);
              const saved = res.records || batchToMark;
              setFeed((prev) => [
                ...saved.map((r) => ({ name: r.name, id: r.studentId, status: r.status, conf: r.confidence, time: r.time })),
                ...prev,
              ].slice(0, 25));
              setNotice(`Marked ${saved.length} student(s) in one frame!`);
            } catch {
              for (const rec of batchToMark) await enqueueOfflineAttendance(rec);
              await refreshQueueCount();
              setFeed((prev) => [
                ...batchToMark.map((r) => ({ name: r.name, id: r.studentId, status: r.status, conf: r.confidence, time: r.time, offline: true })),
                ...prev,
              ].slice(0, 25));
              setNotice(`Backend unreachable — buffered ${batchToMark.length} mark(s) to Offline Edge Queue.`);
            }
          } else {
            for (const rec of batchToMark) await enqueueOfflineAttendance(rec);
            await refreshQueueCount();
            setFeed((prev) => [
              ...batchToMark.map((r) => ({ name: r.name, id: r.studentId, status: r.status, conf: r.confidence, time: r.time, offline: true })),
              ...prev,
            ].slice(0, 25));
            setNotice(`Offline Edge Mode: buffered ${batchToMark.length} mark(s) for auto-sync.`);
          }
        }
      }
    }
  };

  const runLoop = async () => {
    if (!detectingRef.current) return;
    await handleBatchDetections(false);
    if (detectingRef.current) {
      loopTimerRef.current = window.setTimeout(runLoop, 900);
    }
  };

  const toggleDetection = () => {
    if (detecting) {
      detectingRef.current = false;
      setDetecting(false);
      if (loopTimerRef.current) clearTimeout(loopTimerRef.current);
    } else {
      detectingRef.current = true;
      setDetecting(true);
      runLoop();
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-head text-2xl font-bold text-white">
            Live Multi-Face <span className="text-emerald-400">Detection</span>
          </h1>
          <p className="text-xs text-slate-400">
            Detects 5–10+ students per frame · Liveness anti-spoofing · Timetable late tracking · Offline edge queue
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs font-mono">
          <span className={`px-2.5 py-1 rounded-full border ${modelsReady ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30' : 'bg-amber-500/10 text-amber-300 border-amber-500/30'}`}>
            {modelsReady ? 'Local Models Loaded' : 'Loading Local Models...'}
          </span>
          <span className="px-2.5 py-1 rounded-full bg-sky-500/10 text-sky-300 border border-sky-500/30 inline-flex items-center gap-1">
            <Users className="w-3.5 h-3.5" /> {facesInFrame} in frame
          </span>
        </div>
      </div>

      {notice && (
        <div className="p-3 rounded-lg bg-sky-500/10 border border-sky-500/30 text-sky-200 text-xs flex items-center gap-2">
          {!isOnline && <WifiOff className="w-4 h-4 text-amber-300 shrink-0" />}
          {notice}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 space-y-4">
          {/* Selectors */}
          <div className="card-glass p-4 grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block text-[11px] font-mono text-slate-400 mb-1">Camera Source (Laptop Cam / IP)</label>
              <select
                value={selectedCameraId}
                onChange={(e) => {
                  if (camActive) stopCamera();
                  setSelectedCameraId(e.target.value);
                }}
                className="input-dark"
              >
                <option value="webcam">
                  {localDevices.length === 1 && localDevices[0].label
                    ? `Built-in Laptop Camera (${localDevices[0].label})`
                    : 'Built-in Laptop Camera'}
                </option>
                {localDevices.length > 1 &&
                  localDevices.map((d, i) => (
                    <option key={d.deviceId || i} value={`device:${d.deviceId}`}>
                      {d.label || `Laptop Camera ${i + 1}`}
                    </option>
                  ))}
                {cameras.filter((c) => c.source_type !== 'webcam').map((c) => (
                  <option key={c.id} value={String(c.id)}>
                    {c.name} ({c.source_type.toUpperCase()})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[11px] font-mono text-slate-400 mb-1">Session Class</label>
              <select value={selectedCls} onChange={(e) => setSelectedCls(e.target.value)} className="input-dark">
                <option value="">Auto (Student&apos;s Class)</option>
                {classes.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[11px] font-mono text-slate-400 mb-1">Timetable Period / Subject</label>
              <select value={selectedSlotId} onChange={(e) => setSelectedSlotId(e.target.value)} className="input-dark">
                <option value="">General / Daily Cutoff</option>
                {slots.map((s) => (
                  <option key={s.id} value={String(s.id)}>
                    {s.cls} · {s.subject} ({s.start_time}–{s.end_time})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Video Box */}
          <div className="card-glass p-4 space-y-3">
            <div className="relative aspect-video bg-black rounded-lg overflow-hidden border border-white/10 flex items-center justify-center">
              {isIpStream && camActive && activeCamera ? (
                <img src={`/api/cameras/${activeCamera.id}/stream`} alt="IP Camera Feed" className="w-full h-full object-contain" />
              ) : (
                <>
                  <video ref={videoRef} autoPlay playsInline muted className={`w-full h-full object-cover ${camActive ? 'block' : 'hidden'}`} />
                  <canvas ref={canvasRef} className="absolute inset-0 w-full h-full pointer-events-none" />
                </>
              )}
              {!camActive && (
                <div className="text-center text-slate-500 text-xs flex flex-col items-center gap-2">
                  <Camera className="w-10 h-10 opacity-40" />
                  Click Start Laptop Camera to begin multi-face recognition
                </div>
              )}
            </div>

            <div className="flex flex-wrap gap-2">
              {!camActive ? (
                <button onClick={startCamera} className="btn-primary text-xs">
                  Start Laptop Camera
                </button>
              ) : (
                <>
                  {!isIpStream && (
                    <>
                      <button onClick={toggleDetection} className="btn-primary text-xs">
                        {detecting ? 'Pause Detection' : 'Start Multi-Face Detection'}
                      </button>
                      <button onClick={() => handleBatchDetections(true)} className="btn-outline text-xs">
                        Capture &amp; Mark Frame
                      </button>
                    </>
                  )}
                  <button onClick={stopCamera} className="btn-danger text-xs">
                    Stop Camera
                  </button>
                </>
              )}
            </div>
          </div>
        </div>

        {/* Settings & Feed */}
        <div className="space-y-4">
          <div className="card-glass p-4 space-y-3">
            <div className="font-semibold text-sm text-white">Recognition &amp; Liveness</div>
            <div>
              <label className="flex justify-between text-xs font-mono text-slate-400 mb-1">
                <span>Min Confidence</span>
                <span className="text-emerald-400">{confThreshold}%</span>
              </label>
              <input
                type="range"
                min={40}
                max={95}
                value={confThreshold}
                onChange={(e) => setConfThreshold(Number(e.target.value))}
                className="w-full accent-emerald-400"
              />
            </div>
            <div>
              <label className="block text-xs font-mono text-slate-400 mb-1">Detection Mode</label>
              <select value={mode} onChange={(e) => setMode(e.target.value as any)} className="input-dark">
                <option value="auto">Auto-Mark (5–10 faces/frame)</option>
                <option value="manual">Manual Frame Capture</option>
                <option value="verify">Route to Manual Verify Queue</option>
              </select>
            </div>
            <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
              <input type="checkbox" checked={requireLiveness} onChange={(e) => setRequireLiveness(e.target.checked)} />
              Enforce Liveness Anti-Spoofing (min {minLiveness.toFixed(2)})
            </label>

            <div className="p-3 rounded-lg bg-[#1c2333] border border-white/10 text-xs space-y-1">
              <div className="flex items-center justify-between">
                <span className="text-slate-400 font-mono">Liveness Score</span>
                <span className={`font-mono font-bold ${livenessInfo.score >= minLiveness ? 'text-emerald-400' : 'text-amber-400'}`}>
                  {livenessInfo.score.toFixed(2)}
                </span>
              </div>
              <div className="flex items-center justify-between text-[11px] text-slate-400">
                <span>Blink Detected: {livenessInfo.blink ? 'Yes' : 'Waiting'}</span>
                <span>Motion Δ: {livenessInfo.motion}</span>
              </div>
              <div className="flex items-center gap-1.5 text-[11px] pt-1">
                {livenessInfo.score >= minLiveness ? (
                  <><CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" /> <span className="text-emerald-300">Live subject verified</span></>
                ) : (
                  <><ShieldAlert className="w-3.5 h-3.5 text-amber-400" /> <span className="text-amber-300">Blink/move slightly for anti-spoof</span></>
                )}
              </div>
            </div>
          </div>

          <div className="card-glass p-4">
            <div className="font-semibold text-sm text-white mb-3">Live Recognition Feed</div>
            <div className="space-y-2 max-h-72 overflow-y-auto">
              {feed.length === 0 ? (
                <div className="text-xs text-slate-500 text-center py-6">Recognized students appear here</div>
              ) : (
                feed.map((f, idx) => (
                  <div key={idx} className="p-2.5 rounded-lg bg-[#1c2333] border border-white/5 flex items-center justify-between text-xs">
                    <div>
                      <div className="font-medium text-white">{f.name}</div>
                      <div className="text-[11px] font-mono text-slate-400">
                        {f.id} · {f.time} {f.offline ? '· QUEUED OFFLINE' : ''}
                      </div>
                    </div>
                    <span className={`px-2 py-0.5 rounded-full font-mono text-[10px] uppercase ${f.status === 'late' ? 'bg-amber-500/15 text-amber-300' : 'bg-emerald-500/15 text-emerald-300'}`}>
                      {f.status}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
