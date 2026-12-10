import React from 'react';
import Spinner from './Spinner';

const VARIANTS = {
  primary: 'ah-btn-primary',
  aurora: 'ah-btn-aurora',
  secondary: 'ah-btn-secondary',
  ghost: 'ah-btn-ghost',
  danger: 'ah-btn-danger',
  // Light-on-dark, for use on the aurora band / hero
  outline: 'ah-btn-outline-light',
};

const SIZES = {
  sm: 'ah-btn-sm',
  md: 'ah-btn-md',
  lg: 'ah-btn-lg',
};

/**
 * Shared button primitive — the one place button styling lives.
 * Variants: primary | aurora | secondary | ghost | danger | outline
 */
const Button = ({
  as: Component = 'button',
  variant = 'primary',
  size = 'md',
  icon: Icon,
  iconPosition = 'right',
  fullWidth = false,
  loading = false,
  disabled,
  className = '',
  children,
  ...props
}) => {
  const classes = [
    'ah-btn',
    VARIANTS[variant] || VARIANTS.primary,
    SIZES[size] || SIZES.md,
    fullWidth ? 'w-full' : '',
    className,
  ].join(' ');

  const iconEl = Icon ? <Icon className="w-4 h-4 shrink-0" aria-hidden="true" /> : null;
  const isButton = Component === 'button';

  return (
    <Component
      className={classes}
      {...(isButton ? { disabled: disabled || loading, type: props.type || 'button' } : {})}
      aria-busy={loading || undefined}
      {...props}
    >
      {loading ? <Spinner size="sm" className="text-current" /> : iconPosition === 'left' && iconEl}
      {children}
      {!loading && iconPosition === 'right' && iconEl}
    </Component>
  );
};

export default Button;
