import React from 'react';
import { ShieldAlert, ShieldCheck, Shield, ShieldBan } from 'lucide-react';
import { zoneType, ZONE_TONES } from '../../../services/accessRulesService';

const ICONS = { no_entry: ShieldBan, restricted: ShieldAlert, staff_only: Shield, public: ShieldCheck };

/** Coloured zone-type badge: "Red zone", or "Red zone · Server room" with a name. */
const ZoneBadge = ({ policy, name, inactive, className = '' }) => {
  const type = zoneType(policy);
  const tone = ZONE_TONES[type.tone];
  const Icon = ICONS[policy] || Shield;
  return (
    <span className={`inline-flex max-w-full items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold ring-1 ring-inset ${inactive ? 'bg-ink-100 text-ink-500 ring-ink-200 line-through' : tone.badge} ${className}`}>
      <Icon className="h-3 w-3 shrink-0" />
      <span className="truncate">{name ? `${type.label} · ${name}` : type.label}</span>
    </span>
  );
};

export default ZoneBadge;
