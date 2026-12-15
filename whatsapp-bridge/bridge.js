/**
 * FaceTrack Self-Hosted WhatsApp Web Bridge
 * -----------------------------------------
 * Lightweight local HTTP -> WhatsApp Web bridge using Baileys.
 * Exposes:
 *   GET  /status     -> { state, qrDataUrl, phone, name, lastError }
 *   POST /send       -> { phone, message }
 *   POST /reconnect  -> restarts socket connection
 *   POST /logout     -> clears session & generates a fresh QR code
 */

const http = require('http');
const fs = require('fs');
const path = require('path');
const pino = require('pino');
const QRCode = require('qrcode');

let _baileysMod = null;
async function loadBaileys() {
  if (!_baileysMod) {
    _baileysMod = await import('@whiskeysockets/baileys');
  }
  return _baileysMod;
}

const PORT = parseInt(process.env.WA_BRIDGE_PORT || '3001', 10);
const HOST = process.env.WA_BRIDGE_HOST || '127.0.0.1';
const AUTH_DIR = path.join(__dirname, 'auth_info');
const BRIDGE_SECRET = process.env.WA_BRIDGE_SECRET || '';

let sock = null;
let connecting = false;
let state = 'disconnected'; // 'disconnected' | 'connecting' | 'qr' | 'connected'
let qrDataUrl = null;
let connectedUser = null;
let lastError = null;
let reconnectTimer = null;

function formatPhoneDigits(phone) {
  let digits = String(phone || '').replace(/[^\d]/g, '');
  if (digits.startsWith('0') && digits.length === 11) {
    digits = '91' + digits.slice(1);
  } else if (digits.length === 10) {
    digits = '91' + digits;
  }
  return digits;
}

function clearAuthDir() {
  if (fs.existsSync(AUTH_DIR)) {
    fs.rmSync(AUTH_DIR, { recursive: true, force: true });
  }
}

async function startWhatsApp() {
  if (connecting) return;
  connecting = true;
  clearTimeout(reconnectTimer);
  state = 'connecting';
  lastError = null;

  try {
    const baileys = await loadBaileys();
    const makeWASocket = baileys.makeWASocket || baileys.default;
    const {
      useMultiFileAuthState,
      DisconnectReason,
      fetchLatestBaileysVersion,
      Browsers,
    } = baileys;

    if (!fs.existsSync(AUTH_DIR)) {
      fs.mkdirSync(AUTH_DIR, { recursive: true });
    }
    const { state: authState, saveCreds } = await useMultiFileAuthState(AUTH_DIR);
    let version;
    try {
      const latest = await fetchLatestBaileysVersion();
      version = latest.version;
    } catch {
      version = undefined;
    }

    sock = makeWASocket({
      version,
      auth: authState,
      logger: pino({ level: 'silent' }),
      browser: Browsers.ubuntu('FaceTrack'),
      printQRInTerminal: false,
      markOnlineOnConnect: false,
    });

    sock.ev.on('creds.update', saveCreds);

    sock.ev.on('connection.update', async (update) => {
      const { connection, lastDisconnect, qr } = update;

      if (qr) {
        state = 'qr';
        qrDataUrl = await QRCode.toDataURL(qr, { width: 280, margin: 2 });
        try {
          const ascii = await QRCode.toString(qr, { type: 'terminal', small: true });
          console.log('\n[FaceTrack WA Bridge] Scan this QR code in WhatsApp -> Linked Devices:\n');
          console.log(ascii);
        } catch {}
      }

      if (connection === 'open') {
        state = 'connected';
        qrDataUrl = null;
        lastError = null;
        const rawId = (sock.user && sock.user.id) || '';
        const phone = rawId.split(':')[0].split('@')[0];
        connectedUser = {
          phone,
          name: (sock.user && sock.user.name) || 'WhatsApp Linked Device',
        };
        console.log(`[FaceTrack WA Bridge] Connected as ${connectedUser.name} (+${connectedUser.phone})`);
      }

      if (connection === 'close') {
        const statusCode =
          lastDisconnect &&
          lastDisconnect.error &&
          lastDisconnect.error.output &&
          lastDisconnect.error.output.statusCode;

        const isLoggedOut = statusCode === DisconnectReason.loggedOut;
        qrDataUrl = null;
        connectedUser = null;

        if (isLoggedOut) {
          state = 'disconnected';
          lastError = 'WhatsApp session logged out. Click Reconnect to generate a new QR code.';
          console.warn('[FaceTrack WA Bridge] Logged out — clearing saved auth_info.');
          clearAuthDir();
          sock = null;
          reconnectTimer = setTimeout(() => startWhatsApp(), 1500);
        } else {
          state = 'connecting';
          lastError = lastDisconnect && lastDisconnect.error ? lastDisconnect.error.message : 'Connection closed';
          console.warn(`[FaceTrack WA Bridge] Connection closed (${statusCode || 'unknown'}), reconnecting in 3s...`);
          reconnectTimer = setTimeout(() => startWhatsApp(), 3000);
        }
      }
    });
  } catch (err) {
    state = 'disconnected';
    lastError = err.message || String(err);
    console.error('[FaceTrack WA Bridge] Startup error:', lastError);
  } finally {
    connecting = false;
  }
}

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    let raw = '';
    req.on('data', (chunk) => {
      raw += chunk;
      if (raw.length > 1024 * 1024) {
        reject(new Error('Payload too large'));
      }
    });
    req.on('end', () => {
      if (!raw) return resolve({});
      try {
        resolve(JSON.parse(raw));
      } catch {
        reject(new Error('Invalid JSON body'));
      }
    });
    req.on('error', reject);
  });
}

function sendJson(res, statusCode, payload) {
  res.writeHead(statusCode, {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Headers': 'Content-Type, X-Bridge-Secret',
    'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
  });
  res.end(JSON.stringify(payload));
}

const server = http.createServer(async (req, res) => {
  if (req.method === 'OPTIONS') {
    return sendJson(res, 200, { ok: true });
  }

  if (BRIDGE_SECRET && req.headers['x-bridge-secret'] !== BRIDGE_SECRET) {
    return sendJson(res, 401, { ok: false, error: 'Unauthorized bridge request' });
  }

  const urlPath = (req.url || '/').split('?')[0];

  if (req.method === 'GET' && urlPath === '/status') {
    return sendJson(res, 200, {
      ok: true,
      state,
      qrDataUrl,
      phone: connectedUser ? connectedUser.phone : null,
      name: connectedUser ? connectedUser.name : null,
      lastError,
    });
  }

  if (req.method === 'POST' && urlPath === '/reconnect') {
    try {
      if (sock) {
        try { sock.end(); } catch {}
        sock = null;
      }
      connecting = false;
      await startWhatsApp();
      return sendJson(res, 200, { ok: true, state });
    } catch (err) {
      return sendJson(res, 500, { ok: false, error: err.message });
    }
  }

  if (req.method === 'POST' && urlPath === '/logout') {
    try {
      if (sock) {
        try { await sock.logout(); } catch {}
        try { sock.end(); } catch {}
        sock = null;
      }
      clearAuthDir();
      connectedUser = null;
      qrDataUrl = null;
      state = 'disconnected';
      connecting = false;
      setTimeout(() => startWhatsApp(), 800);
      return sendJson(res, 200, { ok: true, state: 'disconnected' });
    } catch (err) {
      return sendJson(res, 500, { ok: false, error: err.message });
    }
  }

  if (req.method === 'POST' && urlPath === '/send') {
    if (state !== 'connected' || !sock) {
      return sendJson(res, 503, {
        ok: false,
        error: `WhatsApp bridge is not connected (state: ${state}). Scan QR code first.`,
      });
    }
    try {
      const body = await readJsonBody(req);
      const digits = formatPhoneDigits(body.phone);
      const message = String(body.message || '').trim();
      if (!digits || digits.length < 8) {
        return sendJson(res, 400, { ok: false, error: 'Invalid recipient phone number' });
      }
      if (!message) {
        return sendJson(res, 400, { ok: false, error: 'Message text is required' });
      }

      let targetJid = `${digits}@s.whatsapp.net`;
      try {
        const lookup = await sock.onWhatsApp(`+${digits}`);
        if (Array.isArray(lookup) && lookup.length > 0) {
          if (!lookup[0].exists) {
            return sendJson(res, 404, {
              ok: false,
              error: `Number +${digits} is not registered on WhatsApp`,
            });
          }
          if (lookup[0].jid) targetJid = lookup[0].jid;
        }
      } catch (lookupErr) {
        console.warn('[FaceTrack WA Bridge] onWhatsApp lookup error:', lookupErr && lookupErr.message);
      }

      const sent = await sock.sendMessage(targetJid, { text: message });
      return sendJson(res, 200, {
        ok: true,
        id: sent && sent.key ? sent.key.id : null,
        jid: targetJid,
      });
    } catch (err) {
      console.error('[FaceTrack WA Bridge] /send error:', err);
      return sendJson(res, 500, { ok: false, error: err.message || String(err), data: err.data || null });
    }
  }

  return sendJson(res, 404, { ok: false, error: 'Not found' });
});

server.listen(PORT, HOST, () => {
  console.log(`[FaceTrack WA Bridge] HTTP API listening on http://${HOST}:${PORT}`);
  startWhatsApp();
});
