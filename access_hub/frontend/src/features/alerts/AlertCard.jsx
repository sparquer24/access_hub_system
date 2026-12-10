import React from 'react';
import { resolveImageUrl } from './alerts.api';

export default function AlertCard({ alert, onMarkHandled, onViewImage }) {
  const imageUrl = resolveImageUrl(alert);
  const time = alert.timestamp ? new Date(alert.timestamp).toLocaleString() : '-';

  return (
    <div className="alerts-card">
      {/* Photo of the person the camera saw; click to enlarge */}
      <button
        type="button"
        onClick={() => imageUrl && onViewImage(imageUrl)}
        disabled={!imageUrl}
        title={imageUrl ? 'Click to enlarge' : 'No photo for this alert'}
        aria-label={imageUrl ? 'Enlarge person photo' : 'No photo'}
        style={{
          width: 42, height: 42, flexShrink: 0, borderRadius: 6, overflow: 'hidden', padding: 0,
          border: '1px solid #e2e8f0', background: '#f8fafc', marginRight: 8,
          cursor: imageUrl ? 'zoom-in' : 'default', display: 'flex', alignItems: 'center', justifyContent: 'center',
        }}
      >
        {imageUrl ? (
          <img src={imageUrl} alt="Person seen by the camera" loading="lazy"
            style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
        ) : (
          <span style={{ fontSize: 16.5, color: '#cbd5e1' }} aria-hidden="true">👤</span>
        )}
      </button>
      <div className="alerts-card-left">
        <div className="alerts-visitor">{alert.visitor_id}</div>
        <div className="alerts-meta">Cam: {alert.cam_id} · {alert.status}</div>
      </div>
      <div className="alerts-card-right">
        <div className="alerts-time">{time}</div>
        <div className="alerts-actions">
          {imageUrl && (
            <button className="alerts-btn" onClick={() => onViewImage(imageUrl)}>View Photo</button>
          )}
          <button className="alerts-btn mute" onClick={() => onMarkHandled(alert)}>Mark Handled</button>
        </div>
      </div>
    </div>
  );
}
