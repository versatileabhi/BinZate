import { motion } from 'framer-motion';
import type { TransferStatus } from './types';
export function ConnectionLine({ status }: { status: TransferStatus }) {
  const moving = status === 'active';
  return <div className={`connection-line connection-${status}`} aria-hidden="true"><span className="connection-track"/>{moving && <motion.i className="connection-particle" animate={{ left: ['4%', '96%'], opacity: [0, 1, 1, 0] }} transition={{ duration: 1.8, repeat: Infinity, ease: 'easeInOut' }}/>}</div>;
}
