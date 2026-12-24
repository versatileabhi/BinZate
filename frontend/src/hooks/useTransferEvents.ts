import { useEffect, useState } from 'react';
import type { TransferCardProps } from '../components/transfer';
import { mapTransfer } from '../services/api';

export type TransferSocketStatus = 'not-configured' | 'connecting' | 'connected' | 'reconnecting';
/** Subscribe to backend snapshots/events. Set VITE_TRANSFER_WS_URL to the server WebSocket URL. */
export function useTransferEvents(url = import.meta.env.VITE_TRANSFER_WS_URL as string | undefined, token = '', deviceId = '') {
  const [transfers, setTransfers] = useState<TransferCardProps[]>([]);
  const [connectionStatus, setConnectionStatus] = useState<TransferSocketStatus>(url ? 'connecting' : 'not-configured');
  useEffect(() => {
    if (!url || (!!token !== !!deviceId)) { setConnectionStatus('not-configured'); return; }
    let socket: WebSocket | undefined;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let retry = 0;
    let disposed = false;
    const scheduleRetry = () => {
      if (disposed) return;
      setConnectionStatus('reconnecting');
      const delay = Math.min(30_000, 500 * 2 ** Math.min(retry, 6));
      retry += 1;
      retryTimer = setTimeout(connect, delay);
    };
    const connect = () => {
      if (disposed) return;
      setConnectionStatus(retry ? 'reconnecting' : 'connecting');
      try { socket = new WebSocket(url); } catch { scheduleRetry(); return; }
      socket.onopen = () => {
        retry = 0;
        if (token && deviceId) socket?.send(JSON.stringify({ type: 'auth', token, deviceId }));
        else setConnectionStatus('connected');
      };
      socket.onmessage = (event) => {
        try {
          const payload: unknown = JSON.parse(event.data);
          if (payload && typeof payload === 'object' && 'type' in payload && payload.type === 'auth.ok') setConnectionStatus('connected');
          else if (payload && typeof payload === 'object' && 'type' in payload && payload.type === 'transfer.updated' && 'data' in payload && deviceId) {
            const incoming = mapTransfer(payload.data as Record<string, unknown>, deviceId);
            setTransfers((current) => [incoming, ...current.filter((item) => item.id !== incoming.id)].slice(0, 500));
          } else if (Array.isArray(payload)) setTransfers(payload as TransferCardProps[]);
          else if (payload && typeof payload === 'object' && 'transfers' in payload && Array.isArray(payload.transfers)) setTransfers(payload.transfers as TransferCardProps[]);
          else if (payload && typeof payload === 'object' && 'transfer' in payload) {
            const raw = (payload as { transfer: Record<string, unknown> }).transfer;
            const incoming = deviceId ? mapTransfer(raw, deviceId) : raw as unknown as TransferCardProps;
            setTransfers((current) => [incoming, ...current.filter((item) => ('id' in item ? item.id !== incoming.id : item.file.name !== incoming.file.name))].slice(0, 500));
          }
        } catch { /* Ignore malformed or unrelated server messages. */ }
      };
      socket.onclose = () => { if (!disposed) scheduleRetry(); };
      socket.onerror = () => socket?.close();
    };
    connect();
    return () => {
      disposed = true;
      if (retryTimer) clearTimeout(retryTimer);
      socket?.close();
    };
  }, [url, token, deviceId]);
  return { transfers, connectionStatus };
}
