import React from 'react';
import { useScrollAnimation } from '../../hooks/useScrollAnimations';

/**
 * Fades + lifts its children in the first time they scroll into view.
 * Honors prefers-reduced-motion through the global motion reset.
 */
const Reveal = ({ as: Component = 'div', delay = 0, className = '', children, ...props }) => {
  const [ref, isVisible] = useScrollAnimation(0.12, '0px 0px -40px 0px');

  return (
    <Component
      ref={ref}
      className={`transition-all duration-700 ease-[cubic-bezier(0.2,0.8,0.2,1)] ${
        isVisible ? 'opacity-100 translate-y-0' : 'opacity-0 translate-y-5'
      } ${className}`}
      style={{ transitionDelay: isVisible ? `${delay}ms` : '0ms' }}
      {...props}
    >
      {children}
    </Component>
  );
};

export default Reveal;
