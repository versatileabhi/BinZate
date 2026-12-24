// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { TransferCard } from './TransferCard';
import type { TransferCardProps, TransferStatus } from './types';

afterEach(cleanup);

const base: TransferCardProps = {
  source: { id: 'pc', name: 'Windows Laptop', kind: 'laptop', online: true },
  destination: { id: 'phone', name: 'Android Phone', kind: 'phone', online: true },
  file: { name: 'Quarterly report.pdf', extension: 'pdf', kind: 'pdf', sizeBytes: 10 * 1024 * 1024 },
  progress: 42, transferredBytes: 4_404_019, speedBytesPerSecond: 2 * 1024 * 1024,
  remainingSeconds: 3, status: 'active', direction: 'upload',
};

describe('TransferCard states', () => {
  it.each<[TransferStatus, string]>([
    ['idle', 'Ready to transfer'], ['queued', 'Transfer queued'], ['ready', 'Waiting for destination'], ['active', 'Transfer in progress'], ['paused', 'Transfer paused'],
    ['completed', 'Transfer complete'], ['failed', 'Transfer failed'], ['cancelled', 'Transfer cancelled'],
  ])('shows the %s state without changing backend metrics', (status, label) => {
    render(<TransferCard {...base} status={status}/>);
    expect(screen.getByText(label)).toBeTruthy();
    expect(screen.getByRole('progressbar').getAttribute('aria-valuenow')).toBe(status === 'completed' ? '100' : '42');
    expect(screen.getByText('2.0 MB/s')).toBeTruthy();
    expect(document.querySelector('.progress-detail')?.textContent).toContain('4.2 MB');
  });

  it('uses the backend-supplied progress and transfer controls', () => {
    const pause = vi.fn();
    const cancel = vi.fn();
    render(<TransferCard {...base} progress={68} onPause={pause} onCancel={cancel}/>);
    expect(screen.getByText('68%')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Pause transfer' }));
    fireEvent.click(screen.getByRole('button', { name: 'Cancel transfer' }));
    expect(pause).toHaveBeenCalledOnce();
    expect(cancel).toHaveBeenCalledOnce();
  });

  it('offers accept and reject for a ready incoming file', () => {
    const accept = vi.fn(); const reject = vi.fn();
    render(<TransferCard {...base} status="ready" direction="download" onAccept={accept} onReject={reject}/>);
    fireEvent.click(screen.getByRole('button', { name: 'Accept transfer' }));
    fireEvent.click(screen.getByRole('button', { name: 'Reject transfer' }));
    expect(accept).toHaveBeenCalledOnce(); expect(reject).toHaveBeenCalledOnce();
  });

  it('does not invent a speed or ETA when data is absent', () => {
    render(<TransferCard {...base} speedBytesPerSecond={null} remainingSeconds={null}/>);
    expect(screen.getAllByText('—')).toHaveLength(2);
  });
});
