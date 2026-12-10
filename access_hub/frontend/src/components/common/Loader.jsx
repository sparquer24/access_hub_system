import React from 'react';
import ModernLoader from './ModernLoader';

// Legacy API adapter: maps the older size/color names onto ModernLoader.
const SIZE_MAP = { small: 'sm', medium: 'md', large: 'lg', xl: 'xl' };

const Loader = ({ type = 'ai', size = 'medium', color = 'brand', className = '', text = '' }) => (
  <ModernLoader
    type={type === 'dots' ? 'pulse' : type}
    size={SIZE_MAP[size] || size || 'md'}
    color={color === 'white' ? 'white' : 'brand'}
    text={text}
    className={className}
  />
);

export default Loader;
