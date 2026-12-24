import { AlertCircle, Check, CircleDashed, Pause, X } from 'lucide-react';
import type { TransferStatus } from './types';
const labels: Record<TransferStatus, string> = { idle: 'Ready to transfer', queued: 'Transfer queued', ready: 'Waiting for destination', active: 'Transfer in progress', paused: 'Transfer paused', completed: 'Transfer complete', failed: 'Transfer failed', cancelled: 'Transfer cancelled' };
const icons = { idle: CircleDashed, queued: CircleDashed, ready: CircleDashed, active: CircleDashed, paused: Pause, completed: Check, failed: AlertCircle, cancelled: X };
export function TransferStatusLabel({ status }: { status: TransferStatus }) { const Icon = icons[status]; return <span className={`transfer-status status-${status}`}><Icon size={14} className={status === 'active' ? 'status-spin' : ''}/>{labels[status]}</span>; }
