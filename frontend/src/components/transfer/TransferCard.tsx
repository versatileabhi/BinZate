import { ArrowDownToLine, ArrowUpFromLine, Clock3, Gauge, Pause, Play, RotateCcw, X } from 'lucide-react';
import { motion } from 'framer-motion';
import { ConnectionLine } from './ConnectionLine';
import { DeviceEndpoint } from './DeviceEndpoint';
import { FilePreview } from './FilePreview';
import { TransferProgress } from './TransferProgress';
import { TransferStatusLabel } from './TransferStatus';
import type { TransferCardProps } from './types';

function speedLabel(value?: number | null) { return value && value > 0 ? `${(value / 1024 ** 2).toFixed(value >= 1024 ** 2 ? 1 : 2)} MB/s` : '—'; }
function timeLabel(seconds?: number | null) { if (seconds == null || !Number.isFinite(seconds) || seconds < 0) return '—'; if (seconds < 60) return `${Math.ceil(seconds)} sec`; const m = Math.ceil(seconds / 60); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} hr ${m % 60} min`; }
export function TransferCard(props: TransferCardProps) {
  const { source, destination, file, progress, speedBytesPerSecond, remainingSeconds, transferredBytes, status, direction = 'upload', compact = false, onPause, onResume, onCancel, onRetry, onAccept, onReject } = props;
  const transferred = transferredBytes ?? Math.floor(file.sizeBytes * Math.max(0, Math.min(progress, 100)) / 100);
  const active = status === 'active';
  return <motion.article className={`transfer-card ${compact ? 'transfer-card-compact' : ''} status-card-${status}`} layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: .28 }}>
    <header className="transfer-card-header"><div><span className="eyebrow">{direction === 'upload' ? <ArrowUpFromLine size={13}/> : <ArrowDownToLine size={13}/>} {direction === 'upload' ? 'OUTGOING TRANSFER' : 'INCOMING TRANSFER'}</span><h3>{compact ? file.name : 'File on its way'}</h3></div><TransferStatusLabel status={status}/></header>
    <div className="transfer-route"><DeviceEndpoint device={source} label="FROM"/><ConnectionLine status={status}/><FilePreview file={file}/><ConnectionLine status={status}/><DeviceEndpoint device={destination} label="TO"/></div>
    {!compact && <><TransferProgress progress={progress} transferred={transferred} total={file.sizeBytes} status={status}/><div className="transfer-metrics"><div><Gauge size={15}/><span>Speed</span><strong>{speedLabel(speedBytesPerSecond)}</strong></div><div><Clock3 size={15}/><span>Time left</span><strong>{status === 'completed' ? 'Done' : status === 'paused' ? 'Paused' : timeLabel(remainingSeconds)}</strong></div></div></>}
    <footer className="transfer-card-footer"><span className="transfer-footnote">{status === 'completed' ? 'Available on destination device' : status === 'failed' ? 'Check your connection and try again' : status === 'cancelled' ? 'This transfer was cancelled' : status === 'paused' ? 'Transfer will resume where it stopped' : status === 'ready' && onAccept ? 'Review this incoming file before receiving' : status === 'ready' ? 'Waiting for the destination to accept' : 'Local network transfer'}</span><div className="transfer-actions">{status === 'ready' && onAccept && <button onClick={onAccept} aria-label="Accept transfer"><ArrowDownToLine size={14}/>Accept</button>}{status === 'ready' && onReject && <button className="action-muted" onClick={onReject} aria-label="Reject transfer"><X size={14}/>Reject</button>}{active && onPause && <button onClick={onPause} aria-label="Pause transfer"><Pause size={14}/>Pause</button>}{status === 'paused' && onResume && <button onClick={onResume} aria-label="Resume transfer"><Play size={14}/>Resume</button>}{status === 'failed' && onRetry && <button onClick={onRetry} aria-label="Retry transfer"><RotateCcw size={14}/>Retry</button>}{(active || status === 'paused' || status === 'ready' || status === 'idle') && onCancel && <button className="action-muted" onClick={onCancel} aria-label="Cancel transfer"><X size={14}/>Cancel</button>}</div></footer>
  </motion.article>;
}
