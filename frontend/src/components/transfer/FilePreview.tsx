import { FileArchive, FileImage, FileText, Film } from 'lucide-react';
import type { FileKind, TransferFile } from './types';

const icons: Record<FileKind, typeof FileText> = { pdf: FileText, image: FileImage, video: Film, zip: FileArchive, document: FileText, unknown: FileText };
export function formatBytes(value: number) { if (!Number.isFinite(value) || value <= 0) return '0 B'; const units = ['B','KB','MB','GB','TB']; const i = Math.min(Math.floor(Math.log(value) / Math.log(1024)), units.length - 1); return `${(value / 1024 ** i).toFixed(i ? 1 : 0)} ${units[i]}`; }
export function FilePreview({ file }: { file: TransferFile }) {
  const Icon = icons[file.kind] ?? FileText;
  return <div className={`file-preview file-${file.kind}`} aria-label={`${file.name}, ${file.extension} file`}>
    <div className="file-art"><Icon size={23} strokeWidth={1.7}/><span>{file.extension.replace(/^\./, '').toUpperCase()}</span></div>
    <div className="file-copy"><strong title={file.name}>{file.name}</strong><span>{file.extension.replace(/^\./, '').toUpperCase()} · {formatBytes(file.sizeBytes)}</span></div>
  </div>;
}
