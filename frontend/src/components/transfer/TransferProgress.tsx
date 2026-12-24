import { motion } from 'framer-motion';
import { formatBytes } from './FilePreview';
import type { TransferStatus } from './types';
export function TransferProgress({ progress, transferred, total, status }: { progress: number; transferred: number; total: number; status: TransferStatus }) {
  const value = status === 'completed' ? 100 : Math.max(0, Math.min(100, Number.isFinite(progress) ? progress : 0));
  return <div className="progress-block"><div className="progress-heading"><span>Progress</span><strong>{Math.round(value)}%</strong></div><div className={`progress-track progress-${status}`} role="progressbar" aria-valuenow={Math.round(value)} aria-valuemin={0} aria-valuemax={100} aria-label="Transfer progress"><motion.span animate={{ width: `${value}%` }} transition={{ duration: status === 'paused' ? 0 : .45, ease: 'easeOut' }}/></div><div className="progress-detail"><span>{formatBytes(transferred)} <i>/</i> {formatBytes(total)}</span><span>{status === 'completed' ? 'Ready on destination' : 'File transfer'}</span></div></div>;
}
