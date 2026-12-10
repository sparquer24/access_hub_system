import React from 'react';
import { X as LuX } from 'lucide-react';
import SnapshotImage from '../../components/common/SnapshotImage';

export default function AlertModal({ imageUrl, open, onClose }) {
  if (!open) return null;
  return (
    <div className="alerts-modal-overlay" onClick={onClose}>
      <div className="alerts-modal" onClick={(e) => e.stopPropagation()}>
        <button className="alerts-modal-close" onClick={onClose}><LuX className="ah-icon" aria-hidden="true" /></button>
        {imageUrl ? (
          <SnapshotImage src={imageUrl} alt="Person seen by the camera" preview={false} className="alerts-modal-image" />
        ) : (
          <div className="alerts-no-image">No image available</div>
        )}
      </div>
    </div>
  );
}
