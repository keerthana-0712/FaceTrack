import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ShieldCheck } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export const LoginPage: React.FC = () => {
  const { login, collegeName } = useAuth();
  const navigate = useNavigate();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setBusy(true);
    try {
      const user = await login(username, password);
      if (user.role === 'student' || user.role === 'parent') navigate('/portal');
      else navigate('/');
    } catch (err: any) {
      setError(err.message || 'Invalid credentials');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-[#0a0c10] px-4">
      <div className="w-full max-w-md card-glass p-8 shadow-2xl">
        <div className="flex flex-col items-center mb-6 text-center">
          <div className="w-12 h-12 rounded-xl bg-emerald-400 text-slate-950 flex items-center justify-center mb-3">
            <ShieldCheck className="w-7 h-7" />
          </div>
          <h1 className="font-head text-3xl font-extrabold tracking-tight text-white">
            Face<span className="text-emerald-400">Track</span>
          </h1>
          <p className="text-xs font-mono uppercase tracking-widest text-emerald-400 mt-1">{collegeName}</p>
          <p className="text-xs text-slate-400 mt-1">AI Smart Attendance &amp; Student Analytics</p>
        </div>

        {error && (
          <div className="mb-4 p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 text-xs">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-mono text-slate-400 mb-1.5">Username</label>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="admin, teacher, student, or parent"
              required
              className="input-dark"
            />
          </div>
          <div>
            <label className="block text-xs font-mono text-slate-400 mb-1.5">Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter password"
              required
              className="input-dark"
            />
          </div>
          <button type="submit" disabled={busy} className="btn-primary w-full py-2.5">
            {busy ? 'Signing in...' : 'Sign In'}
          </button>
        </form>

        <div className="mt-6 pt-4 border-t border-white/10 text-[11px] font-mono text-slate-400 space-y-1 text-center">
          <div>
            Admin: <span className="text-emerald-400">admin</span> / admin123 &nbsp;|&nbsp; Teacher:{' '}
            <span className="text-sky-400">teacher</span> / teacher123
          </div>
          <div>
            Student: <span className="text-purple-400">student</span> / student123 &nbsp;|&nbsp; Parent:{' '}
            <span className="text-amber-400">parent</span> / parent123
          </div>
        </div>
      </div>
    </div>
  );
};
