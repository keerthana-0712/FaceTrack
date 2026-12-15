export type UserRole = 'admin' | 'teacher' | 'student' | 'parent';

export interface AuthUser {
  username: string;
  name: string;
  role: UserRole;
  student_id?: string | null;
  email?: string;
}

export interface FaceData {
  descriptor?: number[] | null;
  descriptors?: number[][] | null;
  photo?: string | null;
  photos?: string[] | null;
}

export interface Student {
  id: string;
  name: string;
  cls: string;
  section: string;
  roll: string;
  branch: string;
  year: string;
  email: string;
  phone: string;
  parentPhone: string;
  parentName: string;
  parentEmail: string;
  face?: FaceData | null;
  enrolled?: string;
}

export type AttendanceStatus = 'present' | 'late' | 'absent' | 'excused' | 'od';

export interface AttendanceRecord {
  id?: number;
  studentId: string;
  name: string;
  cls: string;
  subject?: string;
  timetable_slot_id?: number | null;
  date: string;
  time: string;
  confidence: string;
  liveness_score?: number;
  status: AttendanceStatus;
  method: string;
  camera_id?: string;
}

export interface TimetableSlot {
  id: number;
  cls: string;
  subject: string;
  teacher_username: string;
  day_of_week: number;
  start_time: string;
  end_time: string;
  late_after_minutes: number;
  room: string;
}

export interface LeaveRequest {
  id: number;
  student_id: string;
  student_name: string;
  cls: string;
  leave_type: 'medical' | 'od' | 'personal';
  start_date: string;
  end_date: string;
  reason: string;
  status: 'pending' | 'approved' | 'rejected';
  submitted_by: string;
  reviewed_by?: string | null;
  review_note?: string;
  created_at: string;
  reviewed_at?: string | null;
}

export interface VerificationItem {
  id: number;
  candidateId: string;
  candidateName: string;
  cls: string;
  subject?: string;
  timetable_slot_id?: number | null;
  date: string;
  time: string;
  confidence: string;
  liveness_score: number;
  snapshot?: string | null;
  status: 'pending' | 'approved' | 'rejected';
  reviewedBy?: string | null;
  reviewedAt?: string | null;
  createdAt?: string;
}

export interface CameraSource {
  id: number;
  name: string;
  location: string;
  cls: string;
  source_type: 'webcam' | 'rtsp' | 'http';
  stream_url: string;
  is_active: boolean;
}

export interface AuditLogItem {
  id: number;
  actor_username: string;
  actor_role: string;
  action: string;
  entity_type: string;
  entity_id: string;
  details: string;
  created_at: string;
}

export interface NotificationLogItem {
  id: number;
  student_id?: string | null;
  student_name: string;
  phone: string;
  message: string;
  status: string;
  sid?: string | null;
  sent_at: string;
  sent_date?: string | null;
  mode?: string | null;
  error?: string | null;
}

export interface StudentAnalyticsRow {
  id: string;
  roll: string;
  name: string;
  cls: string;
  branch: string;
  year: string;
  present: number;
  late: number;
  od_excused: number;
  absent: number;
  total_days: number;
  pct: number;
  is_defaulter: boolean;
  status_label: string;
}

export interface AnalyticsSummary {
  college_name: string;
  att_threshold: number;
  total_students: number;
  present_today: number;
  late_today: number;
  absent_today: number;
  avg_pct: number;
  defaulters_count: number;
  defaulters: StudentAnalyticsRow[];
  students: StudentAnalyticsRow[];
  total_days: number;
}

export interface HeatmapResponse {
  dates: string[];
  classes: {
    cls: string;
    total_students: number;
    days: { date: string; present: number; total: number; pct: number }[];
  }[];
}
