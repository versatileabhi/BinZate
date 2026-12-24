import type { TransferCardProps, TransferDevice, TransferFile, TransferStatus } from '../components/transfer';
import { endpointDiscovery } from './discovery';

export interface DeviceRecord extends TransferDevice { type: 'laptop' | 'phone'; last_active_at: string; connected: boolean; platform?: string; paired_at?: string | null; last_ip?: string | null }
export interface BackendTransfer extends TransferCardProps {
  id: string; batchId: string; sha256: string; createdAt: string; completedAt: string | null;
  sourceDeviceId: string; destinationDeviceId: string; error: string | null;
}
export interface DeviceIdentity { id: string; name: string; type: 'laptop' | 'phone' }
export interface DesktopSettings {
  start_with_windows: boolean; launch_minimized: boolean; minimize_to_tray: boolean; notifications_enabled: boolean;
  download_dir: string; max_upload_bytes: number; theme: 'dark' | 'light' | 'system'; https_enabled: boolean;
  hostname: string; local_ips: string[]; discovery_active: boolean; certificate_expires_at: string; certificate_path: string;
  storage_available_bytes: number; transferred_bytes: number;
}
const tokenKey = 'binzate.accessToken';
const deviceKey = 'binzate.deviceIdentity';

export function apiBase() {
  const configured = import.meta.env.VITE_API_BASE_URL?.trim();
  if (configured) return configured.replace(/\/$/, '');
  if (typeof window === 'undefined') return 'http://localhost:8000';
  if (import.meta.env.PROD) return window.location.origin;
  if (new URLSearchParams(window.location.search).has('pair')) return endpointDiscovery.currentOrigin?.() ?? 'http://localhost:8000';
  return endpointDiscovery.resolve()?.apiBase ?? 'http://localhost:8000';
}
export function saveLaptopEndpoint(endpoint = apiBase()) { endpointDiscovery.save(endpoint); }
export function saveCurrentLaptopEndpoint() { const current = endpointDiscovery.currentOrigin?.(); if (current) endpointDiscovery.save(current); return current; }
export function websocketUrl() { return `${apiBase().replace(/^http/, 'ws')}/ws/transfers`; }
export function storedToken() { return typeof localStorage === 'undefined' ? '' : localStorage.getItem(tokenKey) ?? ''; }
export function saveToken(token: string) { localStorage.setItem(tokenKey, token.trim()); }
export function savePairedIdentity(identity: DeviceIdentity, credential: string) { localStorage.setItem(deviceKey, JSON.stringify(identity)); localStorage.setItem('binzate.paired', 'true'); saveToken(credential); }
export function isPairedIdentity() { return typeof localStorage !== 'undefined' && localStorage.getItem('binzate.paired') === 'true'; }
export function clearToken() { localStorage.removeItem(tokenKey); localStorage.removeItem('binzate.paired'); }
export function getDeviceIdentity(): DeviceIdentity {
  const saved = typeof localStorage === 'undefined' ? null : localStorage.getItem(deviceKey);
  if (saved) { try { return JSON.parse(saved) as DeviceIdentity; } catch { localStorage.removeItem(deviceKey); } }
  const type = typeof navigator !== 'undefined' && /android|iphone|ipad|mobile/i.test(navigator.userAgent) ? 'phone' : 'laptop';
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40; bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = [...bytes].map((value) => value.toString(16).padStart(2, '0')).join('');
  const id = `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
  const identity = { id, name: type === 'phone' ? 'This phone' : 'This laptop', type } as const;
  if (typeof localStorage !== 'undefined') localStorage.setItem(deviceKey, JSON.stringify(identity));
  return identity;
}
export function saveDeviceName(name: string) {
  const identity = getDeviceIdentity();
  const updated = { ...identity, name: name.trim() || identity.name };
  localStorage.setItem(deviceKey, JSON.stringify(updated));
  return updated;
}

async function request<T>(path: string, token: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${apiBase()}${path}`, { ...init, headers: { ...(init.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }), Authorization: `Bearer ${token}`, ...init.headers } });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try { detail = (await response.json()).detail ?? detail; } catch { /* use status text */ }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}
export function health() { return fetch(`${apiBase()}/api/health`).then(async (response) => { if (!response.ok) throw new Error(`Backend returned ${response.status}`); return response.json() as Promise<{ status: string; maxUploadBytes: number }>; }); }
export function registerDevice(token: string, device: DeviceIdentity) { return request<{ id: string; name: string; type: string; connected: boolean }>('/api/devices/register', token, { method: 'POST', body: JSON.stringify(device) }); }
export async function listDevices(token: string) {
  const result = await request<{ devices: Array<Omit<DeviceRecord, 'kind'> & { type: 'laptop' | 'phone' }> }>('/api/devices', token);
  return { devices: result.devices.map((device) => ({ ...device, kind: device.type })) as DeviceRecord[] };
}
export type PairChallenge = { challenge_id: string; challenge: string; pairing_url: string; expires_at: string; laptop_name: string; transport: string };
export function createPairing(token: string) { return request<PairChallenge>('/api/pairing/create', token, { method: 'POST' }); }
export function requestPairing(input: { challenge_id: string; challenge: string; request_id: string; device_name: string; device_type: 'phone' | 'laptop'; platform: string }) { return fetch(`${apiBase()}/api/pairing/request`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input) }).then(async (response) => { if (!response.ok) throw new Error((await response.json()).detail ?? 'Pair request failed'); return response.json(); }); }
export function pairingStatus(challengeId: string, challenge: string) { return fetch(`${apiBase()}/api/pairing/status/${encodeURIComponent(challengeId)}?challenge=${encodeURIComponent(challenge)}`).then(async (response) => { if (!response.ok) throw new Error('Pairing challenge expired'); return response.json() as Promise<{ status: string; device_id?: string; credential?: string; device_name?: string }>; }); }
export function pendingPairings(token: string) { return request<{ requests: Array<{ id: string; device_name: string; device_type: string; platform: string; expires_at: string }> }>('/api/pairing/pending', token); }
export function decidePairing(token: string, challengeId: string, approve: boolean) { return request<{ status: string }>(`/api/pairing/${approve ? 'approve' : 'reject'}`, token, { method: 'POST', body: JSON.stringify({ challenge_id: challengeId }) }); }
export function renameDevice(token: string, id: string, name: string) { return request<{ id: string; name: string }>(`/api/devices/${encodeURIComponent(id)}`, token, { method: 'PATCH', body: JSON.stringify({ name }) }); }
export function revokeDevice(token: string, id: string) { return request<{ revoked: boolean }>(`/api/devices/${encodeURIComponent(id)}`, token, { method: 'DELETE' }); }
export function rotateCredential(token: string) { return request<{ device_id: string; credential: string }>('/api/auth/refresh', token, { method: 'POST' }); }
export function getDesktopSettings(token: string) { return request<DesktopSettings>('/api/desktop/settings', token); }
export function updateDesktopSettings(token: string, values: Partial<DesktopSettings>) { return request<DesktopSettings>('/api/desktop/settings', token, { method: 'PATCH', body: JSON.stringify(values) }); }
export function openDownloadFolder(token: string) { return request<{ opened: boolean }>('/api/desktop/open-download-folder', token, { method: 'POST' }); }
export function openCertificateFolder(token: string) { return request<{ opened: boolean }>('/api/desktop/open-certificate-folder', token, { method: 'POST' }); }
export function cleanTemporaryFiles(token: string) { return request<{ removed: number }>('/api/desktop/clean-temporary', token, { method: 'POST' }); }
export async function listTransfers(token: string, search = '', viewerId = '') {
  const result = await request<{ transfers: Record<string, unknown>[] }>(`/api/transfers?limit=500&search=${encodeURIComponent(search)}`, token);
  return { transfers: result.transfers.map((transfer) => mapTransfer(transfer, viewerId)) };
}
export function acceptTransfer(token: string, transferId: string, deviceId: string) { return request<BackendTransfer>(`/api/transfers/${encodeURIComponent(transferId)}/accept`, token, { method: 'POST', body: JSON.stringify({ device_id: deviceId }) }); }
export function rejectTransfer(token: string, transferId: string, deviceId: string) { return request<BackendTransfer>(`/api/transfers/${encodeURIComponent(transferId)}/reject`, token, { method: 'POST', body: JSON.stringify({ device_id: deviceId }) }); }
export function cancelTransfer(token: string, transferId: string, deviceId: string) { return request<BackendTransfer>(`/api/transfers/${encodeURIComponent(transferId)}/cancel`, token, { method: 'POST', body: JSON.stringify({ device_id: deviceId }) }); }

export function mapTransfer(raw: Record<string, unknown>, viewerId: string): BackendTransfer {
  const source = raw.source as TransferDevice;
  const destination = raw.destination as TransferDevice;
  const file = raw.file as TransferFile;
  const status = String(raw.status ?? 'idle') as TransferStatus;
  return { ...raw, id: String(raw.id), batchId: String(raw.batchId ?? ''), sha256: String(raw.sha256 ?? ''), sourceDeviceId: String(raw.sourceDeviceId ?? source.id), destinationDeviceId: String(raw.destinationDeviceId ?? destination.id), source, destination, file, progress: Number(raw.progress ?? 0), transferredBytes: Number(raw.transferredBytes ?? 0), speedBytesPerSecond: raw.speedBytesPerSecond == null ? null : Number(raw.speedBytesPerSecond), remainingSeconds: raw.remainingSeconds == null ? null : Number(raw.remainingSeconds), status, direction: viewerId === source.id ? 'upload' : 'download', createdAt: String(raw.createdAt ?? ''), completedAt: raw.completedAt ? String(raw.completedAt) : null, error: raw.error ? String(raw.error) : null } as BackendTransfer;
}

export function uploadFiles(token: string, sourceId: string, destinationId: string, files: File[], onProgress: (file: File, progress: number, transferred: number, speed: number | null) => void, signal?: AbortSignal): Promise<{ transfers: BackendTransfer[] }> {
  return (async () => {
    const session = await request<{ transfers: Record<string, unknown>[] }>('/api/transfers/sessions', token, { method: 'POST', body: JSON.stringify({ source_device_id: sourceId, destination_device_id: destinationId, files: files.map((file) => ({ name: file.name, size: file.size })) }) });
    const transfers: BackendTransfer[] = [];
    for (let index = 0; index < files.length; index += 1) {
      if (signal?.aborted) {
        await Promise.all(session.transfers.slice(index).map((item) => cancelTransfer(token, String(item.id), sourceId).catch(() => undefined)));
        throw new Error('Upload was cancelled');
      }
      const file = files[index];
      const record = session.transfers[index];
      const uploaded = await new Promise<Record<string, unknown>>((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        const started = performance.now();
        const removeAbort = () => signal?.removeEventListener('abort', onAbort);
        const onAbort = () => {
          void Promise.all(session.transfers.map((item) => cancelTransfer(token, String(item.id), sourceId).catch(() => undefined))).finally(() => xhr.abort());
        };
        signal?.addEventListener('abort', onAbort, { once: true });
        xhr.open('PUT', `${apiBase()}/api/transfers/${encodeURIComponent(String(record.id))}/content?device_id=${encodeURIComponent(sourceId)}`);
        xhr.setRequestHeader('Authorization', `Bearer ${token}`);
        xhr.setRequestHeader('Content-Type', file.type || 'application/octet-stream');
        xhr.upload.onprogress = (event) => {
          if (!event.lengthComputable) return;
          const transferred = Math.min(file.size, event.loaded);
          const speed = event.loaded / Math.max((performance.now() - started) / 1000, .001);
          onProgress(file, file.size ? transferred / file.size * 100 : 100, transferred, speed);
        };
        xhr.onerror = () => { removeAbort(); reject(new Error('Upload connection failed')); };
        xhr.onabort = () => { removeAbort(); reject(new Error('Upload was cancelled')); };
        xhr.onload = () => {
          removeAbort();
          let response: Record<string, unknown>;
          try { response = JSON.parse(xhr.responseText); } catch { reject(new Error('Backend returned an invalid upload response')); return; }
          if (xhr.status < 200 || xhr.status >= 300) { reject(new Error(String(response.detail ?? `Upload failed (${xhr.status})`))); return; }
          resolve(response);
        };
        xhr.send(file);
      });
      transfers.push(mapTransfer(uploaded, sourceId));
    }
    return { transfers };
  })();
}

export function downloadFile(token: string, transfer: BackendTransfer, onProgress: (progress: number, transferred: number, speed: number | null) => void): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const started = performance.now();
    xhr.open('GET', `${apiBase()}/api/transfers/${encodeURIComponent(transfer.id)}/download?device_id=${encodeURIComponent(transfer.destinationDeviceId)}`);
    xhr.setRequestHeader('Authorization', `Bearer ${token}`);
    xhr.responseType = 'blob';
    xhr.onprogress = (event) => { if (event.lengthComputable) onProgress(event.total ? event.loaded / event.total * 100 : 0, event.loaded, event.loaded / Math.max((performance.now() - started) / 1000, .001)); };
    xhr.onerror = () => reject(new Error('Download connection failed'));
    xhr.onload = () => {
      if (xhr.status < 200 || xhr.status >= 300) { reject(new Error(`Download failed (${xhr.status})`)); return; }
      const checksum = xhr.getResponseHeader('X-Content-SHA256');
      if (checksum && transfer.sha256 && checksum.toLowerCase() !== transfer.sha256.toLowerCase()) { reject(new Error('Downloaded file checksum did not match the transfer record')); return; }
      const blob = xhr.response as Blob;
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url; link.download = transfer.file.name; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
      resolve();
    };
    xhr.send();
  });
}
