export type TransferStatus = 'idle' | 'queued' | 'ready' | 'active' | 'paused' | 'completed' | 'failed' | 'cancelled';
export type DeviceKind = 'laptop' | 'phone';
export type FileKind = 'pdf' | 'image' | 'video' | 'zip' | 'document' | 'unknown';
export interface TransferDevice { id: string; name: string; kind: DeviceKind; online: boolean }
export interface TransferFile { name: string; extension: string; kind: FileKind; sizeBytes: number }
export interface TransferCardProps {
  id?: string;
  source: TransferDevice; destination: TransferDevice; file: TransferFile;
  progress: number; speedBytesPerSecond?: number | null; remainingSeconds?: number | null;
  transferredBytes?: number; status: TransferStatus; direction?: 'upload' | 'download';
  compact?: boolean; onPause?: () => void; onResume?: () => void; onCancel?: () => void;
  onRetry?: () => void; onAccept?: () => void; onReject?: () => void;
}
