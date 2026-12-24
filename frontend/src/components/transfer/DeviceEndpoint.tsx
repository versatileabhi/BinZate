import { Laptop, Smartphone, Wifi } from 'lucide-react';
import type { TransferDevice } from './types';

export function DeviceEndpoint({ device, label }: { device: TransferDevice; label: string }) {
  const Icon = device.kind === 'laptop' ? Laptop : Smartphone;
  return <div className="endpoint">
    <div className={`device-icon ${device.online ? 'is-online' : ''}`}><Icon size={20} strokeWidth={1.7}/><span className="online-dot"/></div>
    <div className="endpoint-copy"><span className="endpoint-label">{label}</span><strong title={device.name}>{device.name}</strong><span className={`endpoint-state ${device.online ? 'online' : ''}`}><Wifi size={11}/>{device.online ? 'Online' : 'Offline'}</span></div>
  </div>;
}
