import React from 'react';
import { NavLink } from 'react-router-dom';
import {
  Activity,
  Bell,
  CalendarClock,
  Camera,
  CheckSquare,
  ClipboardList,
  FileCheck2,
  LayoutDashboard,
  LogOut,
  RefreshCw,
  Settings,
  UserPlus,
  Wifi,
  WifiOff,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export const Navbar: React.FC = () => {
  const { user, isOnline, offlineCount, collegeName, logout, syncOfflineNow } = useAuth();
  if (!user) return null;

  const isStaff = user.role === 'admin' || user.role === 'teacher';

  const staffLinks = [
    { to: '/', label: 'Dashboard', icon: LayoutDashboard },
    { to: '/detect', label: 'Live Detect', icon: Camera },
    { to: '/students', label: 'Students', icon: UserPlus },
    { to: '/records', label: 'Records', icon: ClipboardList },
    { to: '/verify', label: 'Verify', icon: CheckSquare },
    { to: '/timetable', label: 'Timetable & Cams', icon: CalendarClock },
    { to: '/leaves', label: 'Leave / OD', icon: FileCheck2 },
    { to: '/analytics', label: 'Analytics', icon: Activity },
    { to: '/notify', label: 'Notify', icon: Bell },
    { to: '/settings', label: 'Settings & Audit', icon: Settings },
  ];

  const portalLinks = [
    { to: '/portal', label: 'My Attendance', icon: LayoutDashboard },
    { to: '/leaves', label: 'Leave / OD', icon: FileCheck2 },
  ];

  const links = isStaff ? staffLinks : portalLinks;

  return (
    <header className="sticky top-0 z-40 bg-[#0a0c10]/95 backdrop-blur-xl border-b border-white/10">
      <div className="max-w-[1440px] mx-auto px-4 py-2.5 flex flex-wrap items-center justify-between gap-3">
        {/* Brand */}
        <div className="flex items-center gap-2.5 shrink-0">
          <div className="w-8 h-8 rounded-lg bg-emerald-400 text-slate-950 flex items-center justify-center font-head font-extrabold text-sm">
            FT
          </div>
          <div className="leading-tight">
            <div className="font-head font-bold text-base tracking-tight text-white">
              Face<span className="text-emerald-400">Track</span>
            </div>
            <div className="text-[10px] font-mono text-slate-400 truncate max-w-[160px]">{collegeName}</div>
          </div>
        </div>

        {/* Navigation Links */}
        <nav className="flex items-center gap-1 overflow-x-auto max-w-full py-0.5 order-3 xl:order-2 w-full xl:w-auto border-t xl:border-t-0 border-white/10 pt-2 xl:pt-0">
          {links.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === '/'}
                className={({ isActive }) =>
                  `inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap shrink-0 transition ${
                    isActive
                      ? 'bg-emerald-400/15 text-emerald-300 border border-emerald-400/30'
                      : 'text-slate-400 hover:text-slate-100 hover:bg-white/5 border border-transparent'
                  }`
                }
              >
                <Icon className="w-3.5 h-3.5 shrink-0" />
                {item.label}
              </NavLink>
            );
          })}
        </nav>

        {/* Right Status & Auth */}
        <div className="flex items-center gap-2 shrink-0 order-2 xl:order-3">
          {offlineCount > 0 && (
            <button
              onClick={() => syncOfflineNow()}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-mono bg-amber-500/15 text-amber-300 border border-amber-500/30 hover:bg-amber-500/25 whitespace-nowrap"
              title="Sync queued offline attendance records"
            >
              <RefreshCw className="w-3 h-3" />
              {offlineCount} queued
            </button>
          )}

          <span
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-mono border whitespace-nowrap ${
              isOnline
                ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/25'
                : 'bg-red-500/10 text-red-300 border-red-500/30'
            }`}
          >
            {isOnline ? <Wifi className="w-3 h-3" /> : <WifiOff className="w-3 h-3" />}
            {isOnline ? 'Online' : 'Offline Edge'}
          </span>

          <div className="flex items-center gap-2 pl-2 border-l border-white/10">
            <span className="text-xs font-medium text-slate-200 hidden sm:inline max-w-[110px] truncate">{user.name}</span>
            <span
              className={`text-[10px] font-mono uppercase px-1.5 py-0.5 rounded border ${
                user.role === 'admin'
                  ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                  : user.role === 'teacher'
                  ? 'bg-sky-500/15 text-sky-300 border-sky-500/30'
                  : 'bg-purple-500/15 text-purple-300 border-purple-500/30'
              }`}
            >
              {user.role}
            </span>
            <button
              onClick={logout}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-white/15 text-xs text-slate-300 hover:bg-white/10"
              title="Sign out"
            >
              <LogOut className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>
    </header>
  );
};
