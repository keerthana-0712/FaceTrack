import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { Navbar } from './components/Navbar';
import { LoginPage } from './pages/LoginPage';
import { DashboardPage } from './pages/DashboardPage';
import { LiveDetectPage } from './pages/LiveDetectPage';
import { StudentsPage } from './pages/StudentsPage';
import { RecordsPage } from './pages/RecordsPage';
import { VerifyPage } from './pages/VerifyPage';
import { TimetableCamerasPage } from './pages/TimetableCamerasPage';
import { LeavesPage } from './pages/LeavesPage';
import { AnalyticsPage } from './pages/AnalyticsPage';
import { NotificationsPage } from './pages/NotificationsPage';
import { SettingsAuditPage } from './pages/SettingsAuditPage';
import { StudentPortalPage } from './pages/StudentPortalPage';
import type { UserRole } from './types';

const ProtectedRoute: React.FC<{ roles?: UserRole[]; children: React.ReactElement }> = ({ roles, children }) => {
  const { user, loading } = useAuth();
  if (loading) return <div className="min-h-screen flex items-center justify-center text-sm font-mono text-slate-400">Loading FaceTrack...</div>;
  if (!user) return <Navigate to="/login" replace />;
  if (roles && !roles.includes(user.role)) {
    return <Navigate to={user.role === 'student' || user.role === 'parent' ? '/portal' : '/'} replace />;
  }
  return children;
};

const AppShell: React.FC = () => {
  const { user } = useAuth();
  return (
    <div className="min-h-screen bg-[#0a0c10]">
      {user && <Navbar />}
      <main className="max-w-[1440px] mx-auto px-4 py-6">
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/" element={<ProtectedRoute roles={['admin', 'teacher']}><DashboardPage /></ProtectedRoute>} />
          <Route path="/detect" element={<ProtectedRoute roles={['admin', 'teacher']}><LiveDetectPage /></ProtectedRoute>} />
          <Route path="/students" element={<ProtectedRoute roles={['admin', 'teacher']}><StudentsPage /></ProtectedRoute>} />
          <Route path="/records" element={<ProtectedRoute roles={['admin', 'teacher']}><RecordsPage /></ProtectedRoute>} />
          <Route path="/verify" element={<ProtectedRoute roles={['admin', 'teacher']}><VerifyPage /></ProtectedRoute>} />
          <Route path="/timetable" element={<ProtectedRoute roles={['admin', 'teacher']}><TimetableCamerasPage /></ProtectedRoute>} />
          <Route path="/leaves" element={<ProtectedRoute><LeavesPage /></ProtectedRoute>} />
          <Route path="/analytics" element={<ProtectedRoute roles={['admin', 'teacher']}><AnalyticsPage /></ProtectedRoute>} />
          <Route path="/notify" element={<ProtectedRoute roles={['admin', 'teacher']}><NotificationsPage /></ProtectedRoute>} />
          <Route path="/settings" element={<ProtectedRoute roles={['admin', 'teacher']}><SettingsAuditPage /></ProtectedRoute>} />
          <Route path="/portal" element={<ProtectedRoute roles={['student', 'parent', 'admin', 'teacher']}><StudentPortalPage /></ProtectedRoute>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
};

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <AppShell />
      </BrowserRouter>
    </AuthProvider>
  );
}
