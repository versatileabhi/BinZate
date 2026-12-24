// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useTransferEvents } from './useTransferEvents';

class MockWebSocket {
  static instances: MockWebSocket[] = [];
  onopen: ((event: Event) => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  messages: string[] = [];
  constructor(readonly url: string) { MockWebSocket.instances.push(this); }
  send(message: string) { this.messages.push(message); }
  close() { this.onclose?.({} as CloseEvent); }
}

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); MockWebSocket.instances = []; });

describe('useTransferEvents connection lifecycle', () => {
  it('reports unconfigured instead of implying a live service', () => {
    const { result } = renderHook(() => useTransferEvents(undefined));
    expect(result.current.connectionStatus).toBe('not-configured');
    expect(MockWebSocket.instances).toHaveLength(0);
  });

  it('connects, reports disconnect, and retries with backoff', () => {
    vi.useFakeTimers();
    vi.stubGlobal('WebSocket', MockWebSocket);
    const { result } = renderHook(() => useTransferEvents('ws://localhost/transfers', 'test-token', 'device-phone-01'));
    expect(result.current.connectionStatus).toBe('connecting');
    expect(MockWebSocket.instances).toHaveLength(1);
    act(() => MockWebSocket.instances[0].onopen?.(new Event('open')));
    expect(JSON.parse(MockWebSocket.instances[0].messages[0])).toEqual({ type: 'auth', token: 'test-token', deviceId: 'device-phone-01' });
    act(() => MockWebSocket.instances[0].onmessage?.({ data: JSON.stringify({ type: 'auth.ok', data: { deviceId: 'device-phone-01' } }) } as MessageEvent));
    expect(result.current.connectionStatus).toBe('connected');
    act(() => MockWebSocket.instances[0].onmessage?.({ data: JSON.stringify({ type: 'transfer.updated', data: { id: 'transfer-1', batchId: 'batch-1', filename: 'photo.jpg', fileSize: 200, sha256: 'abc', sourceDeviceId: 'device-laptop-01', destinationDeviceId: 'device-phone-01', source: { id: 'device-laptop-01', name: 'Laptop', kind: 'laptop', online: true }, destination: { id: 'device-phone-01', name: 'Phone', kind: 'phone', online: true }, file: { name: 'photo.jpg', extension: 'jpg', kind: 'image', sizeBytes: 200 }, progress: 37, transferredBytes: 74, speedBytesPerSecond: 10, remainingSeconds: 13, status: 'active', createdAt: '2026-01-01T00:00:00Z' } }) } as MessageEvent));
    expect(result.current.transfers[0].progress).toBe(37);
    expect(result.current.transfers[0].direction).toBe('download');
    act(() => MockWebSocket.instances[0].onclose?.({} as CloseEvent));
    expect(result.current.connectionStatus).toBe('reconnecting');
    act(() => { vi.advanceTimersByTime(500); });
    expect(MockWebSocket.instances).toHaveLength(2);
  });
});
