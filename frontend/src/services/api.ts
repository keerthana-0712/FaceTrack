import type {
  AnalyticsSummary,
  AttendanceRecord,
  AuditLogItem,
  AuthUser,
  CameraSource,
  HeatmapResponse,
  LeaveRequest,
  NotificationLogItem,
  Student,
  TimetableSlot,
  VerificationItem,
} from '../types';

const API_BASE = '/api';

export function getToken(): string | null {
  return localStorage.getItem('facetrack_token');
}

export function setAuthSession(token: string, user: AuthUser): void {
  localStorage.setItem('facetrack_token', token);
  localStorage.setItem('facetrack_user', JSON.stringify(user));
}

export function clearAuthSession(): void {
  localStorage.removeItem('facetrack_token');
  localStorage.removeItem('facetrack_user');
}

export async function apiFetch<T = any>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...((options.headers as Record<string, string>) || {}),
  };
  if (token) headers['Authorization'] = `Bearer ${token}`;

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    if (res.status === 401 && !path.includes('/auth/login')) {
      clearAuthSession();
      window.dispatchEvent(new Event('facetrack:unauthorized'));
    }
    let detail = res.statusText;
    try {
      const err = await res.json();
      detail = err.detail || err.error || detail;
    } catch {}
    throw new Error(detail);
  }
  const ct = res.headers.get('content-type') || '';
  if (ct.includes('application/json')) return res.json();
  return (await res.text()) as unknown as T;
}

export async function downloadProtectedFile(path: string, filename: string): Promise<void> {
  const token = getToken();
  const res = await fetch(`${API_BASE}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) throw new Error(`Export failed (${res.status})`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const api = {
  health: () => apiFetch<{ status: string; college: string; database: string; students: number; attendanceRecords: number }>('/health'),
  login: (username: string, password: string) =>
    apiFetch<{ ok: boolean; token: string; user: AuthUser }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  me: () => apiFetch<AuthUser>('/auth/me'),
  listUsers: () => apiFetch<any[]>('/auth/users'),
  registerUser: (body: any) => apiFetch('/auth/register', { method: 'POST', body: JSON.stringify(body) }),

  listStudents: () => apiFetch<Student[]>('/students'),
  createStudent: (s: Student) => apiFetch('/students', { method: 'POST', body: JSON.stringify(s) }),
  updateStudent: (id: string, s: Student) => apiFetch(`/students/${encodeURIComponent(id)}`, { method: 'PUT', body: JSON.stringify(s) }),
  deleteStudent: (id: string) => apiFetch(`/students/${encodeURIComponent(id)}`, { method: 'DELETE' }),

  listClasses: () => apiFetch<string[]>('/classes'),
  addClass: (name: string) => apiFetch('/classes', { method: 'POST', body: JSON.stringify({ name }) }),
  deleteClass: (name: string) => apiFetch(`/classes/${encodeURIComponent(name)}`, { method: 'DELETE' }),

  listBranches: () => apiFetch<string[]>('/branches'),
  addBranch: (name: string) => apiFetch('/branches', { method: 'POST', body: JSON.stringify({ name }) }),
  deleteBranch: (name: string) => apiFetch(`/branches/${encodeURIComponent(name)}`, { method: 'DELETE' }),

  listTimetable: (cls?: string) => apiFetch<TimetableSlot[]>(`/timetable${cls ? `?cls=${encodeURIComponent(cls)}` : ''}`),
  getActiveSlot: (cls?: string) => apiFetch<{ active: TimetableSlot | null }>(`/timetable/active${cls ? `?cls=${encodeURIComponent(cls)}` : ''}`),
  createSlot: (body: Omit<TimetableSlot, 'id'>) => apiFetch('/timetable', { method: 'POST', body: JSON.stringify(body) }),
  deleteSlot: (id: number) => apiFetch(`/timetable/${id}`, { method: 'DELETE' }),

  listAttendance: (params: Record<string, string> = {}) => {
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => Boolean(v))).toString();
    return apiFetch<AttendanceRecord[]>(`/attendance${qs ? `?${qs}` : ''}`);
  },
  markAttendance: (rec: AttendanceRecord) => apiFetch<{ ok: boolean; duplicate: boolean; record: AttendanceRecord }>('/attendance', { method: 'POST', body: JSON.stringify(rec) }),
  bulkAttendance: (records: AttendanceRecord[]) => apiFetch<{ ok: boolean; inserted: number; records: AttendanceRecord[] }>('/attendance/bulk', { method: 'POST', body: JSON.stringify({ records }) }),
  manualAttendance: (body: { studentId: string; date: string; cls?: string; subject?: string; timetable_slot_id?: number | null; status: string; time?: string }) =>
    apiFetch('/attendance/manual', { method: 'POST', body: JSON.stringify(body) }),
  verifyLiveness: (body: { liveness_score: number; blink_detected: boolean; motion_delta: number; student_id?: string; camera_id?: string }) =>
    apiFetch<{ ok: boolean; passed: boolean; liveness_score: number; threshold: number; message: string }>('/recognition/liveness', { method: 'POST', body: JSON.stringify(body) }),

  listVerifications: (status = 'pending') => apiFetch<VerificationItem[]>(`/verifications?status=${status}`),
  createVerification: (body: any) => apiFetch<{ ok: boolean; item: VerificationItem }>('/verifications', { method: 'POST', body: JSON.stringify(body) }),
  resolveVerification: (id: number, body: { action: 'approve' | 'reject'; studentId?: string; cls?: string; status?: string }) =>
    apiFetch(`/verifications/${id}/resolve`, { method: 'POST', body: JSON.stringify(body) }),
  clearVerifications: () => apiFetch('/verifications', { method: 'DELETE' }),

  listLeaves: (status = 'all') => apiFetch<LeaveRequest[]>(`/leaves?status=${status}`),
  submitLeave: (body: { student_id?: string; leave_type: string; start_date: string; end_date: string; reason: string }) =>
    apiFetch('/leaves', { method: 'POST', body: JSON.stringify(body) }),
  reviewLeave: (id: number, action: 'approve' | 'reject', review_note = '') =>
    apiFetch(`/leaves/${id}/review`, { method: 'POST', body: JSON.stringify({ action, review_note }) }),

  listCameras: () => apiFetch<CameraSource[]>('/cameras'),
  createCamera: (body: Omit<CameraSource, 'id'>) => apiFetch('/cameras', { method: 'POST', body: JSON.stringify(body) }),
  deleteCamera: (id: number) => apiFetch(`/cameras/${id}`, { method: 'DELETE' }),

  analyticsSummary: (params: Record<string, string> = {}) => {
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => Boolean(v))).toString();
    return apiFetch<AnalyticsSummary>(`/analytics/summary${qs ? `?${qs}` : ''}`);
  },
  analyticsHeatmap: (days = 14) => apiFetch<HeatmapResponse>(`/analytics/heatmap?days=${days}`),
  auditLogs: () => apiFetch<AuditLogItem[]>('/audit-logs'),

  getSettings: () => apiFetch<Record<string, string>>('/settings'),
  updateSettings: (payload: Record<string, string>) => apiFetch('/settings', { method: 'PUT', body: JSON.stringify(payload) }),
  triggerBackup: () => apiFetch('/admin/backup', { method: 'POST' }),
  schedulerStatus: () => apiFetch<{ running: boolean; jobs: any[] }>('/admin/scheduler-status'),

  bridgeStatus: () => apiFetch<any>('/whatsapp/bridge/status'),
  bridgeReconnect: () => apiFetch('/whatsapp/bridge/reconnect', { method: 'POST' }),
  bridgeLogout: () => apiFetch('/whatsapp/bridge/logout', { method: 'POST' }),
  notifyStatus: () => apiFetch<any>('/notify/status'),
  notifyLog: () => apiFetch<NotificationLogItem[]>('/notify/log'),
  notifySend: (body: { studentId?: string; message?: string }) => apiFetch<any>('/notify/send', { method: 'POST', body: JSON.stringify(body) }),
  notifySendAll: () => apiFetch<any>('/notify/send-all', { method: 'POST' }),
  getAutoNotifyConfig: () => apiFetch<any>('/notify/auto-config'),
  saveAutoNotifyConfig: (body: any) => apiFetch('/notify/auto-config', { method: 'PUT', body: JSON.stringify(body) }),
  runAutoNotifyNow: () => apiFetch<any>('/notify/auto-run', { method: 'POST' }),
};
