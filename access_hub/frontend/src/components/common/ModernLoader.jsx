import React from 'react';
import { BrandMark } from '../brand/BrandMark';

/**
 * Loader primitive. Types:
 *   ai / ai-spinner — aurora ring orbiting the brand mark (page/section loads)
 *   pulse           — soft pulsing dot
 *   skeleton        — shimmering block, sized via className
 *   spinner         — plain ring (default; inline/button use)
 */
const SIZES = {
  xs: { box: 'w-4 h-4', mark: 'w-2 h-2' },
  sm: { box: 'w-5 h-5', mark: 'w-2.5 h-2.5' },
  md: { box: 'w-10 h-10', mark: 'w-5 h-5' },
  lg: { box: 'w-14 h-14', mark: 'w-7 h-7' },
  xl: { box: 'w-20 h-20', mark: 'w-10 h-10' },
};

const Label = ({ text, light }) =>
  text ? (
    <p className={`text-xs font-semibold tracking-wide ${light ? 'text-white/90' : 'text-fg-muted'}`}>
      {text}
    </p>
  ) : null;

const ModernLoader = ({
  type = 'spinner',
  size = 'md',
  color = 'brand',
  text = '',
  className = '',
}) => {
  const s = SIZES[size] || SIZES.md;
  const light = color === 'white';
  const small = size === 'xs' || size === 'sm';

  if (type === 'skeleton') {
    return <div className={`ah-skeleton rounded-xl ${className}`} aria-hidden="true" />;
  }

  if (type === 'pulse') {
    return (
      <div role="status" aria-label={text || 'Loading'} className={`flex flex-col items-center justify-center gap-3 ${className}`}>
        <span className={`relative flex ${s.box}`}>
          <span className={`absolute inset-0 rounded-full animate-ping ${light ? 'bg-white/40' : 'bg-brand-500/30'}`} />
          <span className={`relative inline-flex w-full h-full rounded-full ${light ? 'bg-white' : 'bg-aurora'}`} />
        </span>
        <Label text={text} light={light} />
      </div>
    );
  }

  // Small sizes and white-on-color contexts (e.g. inside buttons) get a
  // plain ring; larger "ai" loaders get the branded orbit.
  const showMark = (type === 'ai' || type === 'ai-spinner') && !small && !light;

  return (
    <div role="status" aria-label={text || 'Loading'} className={`flex ${small ? 'flex-row gap-2' : 'flex-col gap-3'} items-center justify-center ${className}`}>
      <span className={`relative inline-flex items-center justify-center ${s.box}`}>
        <span className={`absolute inset-0 ah-orbit ${light ? 'ah-orbit-light' : ''}`} />
        {showMark && <BrandMark className={`${s.mark} opacity-90`} />}
      </span>
      <Label text={text} light={light} />
    </div>
  );
};

export default ModernLoader;
