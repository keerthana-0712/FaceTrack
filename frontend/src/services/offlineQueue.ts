import type { AttendanceRecord } from '../types';
import { api } from './api';

const DB_NAME = 'facetrack_edge_queue';
const STORE_NAME = 'pending_attendance';

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME, { keyPath: 'localId', autoIncrement: true });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export interface QueuedRecord extends AttendanceRecord {
  localId?: number;
  queuedAt: string;
}

export async function enqueueOfflineAttendance(rec: AttendanceRecord): Promise<void> {
  const db = await openDb();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, 'readwrite');
    tx.objectStore(STORE_NAME).add({ ...rec, method: 'offline-sync', queuedAt: new Date().toISOString() });
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
  window.dispatchEvent(new Event('facetrack:queue-changed'));
}

export async function getOfflineQueue(): Promise<QueuedRecord[]> {
  try {
    const db = await openDb();
    return await new Promise<QueuedRecord[]>((resolve, reject) => {
      const tx = db.transaction(STORE_NAME, 'readonly');
      const req = tx.objectStore(STORE_NAME).getAll();
      req.onsuccess = () => resolve(req.result || []);
      req.onerror = () => reject(req.error);
    });
  } catch {
    return [];
  }
}

export async function clearOfflineQueue(): Promise<void> {
  const db = await openDb();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, 'readwrite');
    tx.objectStore(STORE_NAME).clear();
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
  window.dispatchEvent(new Event('facetrack:queue-changed'));
}

export async function flushOfflineQueue(): Promise<{ synced: number; remaining: number }> {
  const items = await getOfflineQueue();
  if (items.length === 0) return { synced: 0, remaining: 0 };

  try {
    const payload = items.map(({ localId: _l, queuedAt: _q, ...rest }) => rest);
    const res = await api.bulkAttendance(payload);
    await clearOfflineQueue();
    return { synced: res.inserted || payload.length, remaining: 0 };
  } catch {
    return { synced: 0, remaining: items.length };
  }
}
