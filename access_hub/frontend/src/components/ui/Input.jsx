import React, { forwardRef, useId } from 'react';

/**
 * Labelled text field with optional leading icon, trailing slot, hint and
 * error. Wires up label/description ids and aria-invalid for screen readers.
 */
const Input = forwardRef(({
  label,
  hint,
  error,
  icon: Icon,
  trailing,
  id: idProp,
  className = '',
  inputClassName = '',
  ...props
}, ref) => {
  const autoId = useId();
  const id = idProp || autoId;
  const describedBy = error ? `${id}-error` : hint ? `${id}-hint` : undefined;

  return (
    <div className={className}>
      {label && <label htmlFor={id} className="ah-label">{label}</label>}
      <div className="relative">
        {Icon && (
          <Icon className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-fg-subtle pointer-events-none" aria-hidden="true" />
        )}
        <input
          ref={ref}
          id={id}
          aria-invalid={error ? 'true' : undefined}
          aria-describedby={describedBy}
          className={`ah-input ${Icon ? 'pl-10' : ''} ${trailing ? 'pr-11' : ''} ${inputClassName}`}
          {...props}
        />
        {trailing && <div className="absolute right-1.5 top-1/2 -translate-y-1/2">{trailing}</div>}
      </div>
      {error ? (
        <p id={`${id}-error`} className="ah-error" role="alert">{error}</p>
      ) : hint ? (
        <p id={`${id}-hint`} className="ah-help">{hint}</p>
      ) : null}
    </div>
  );
});

Input.displayName = 'Input';

export default Input;
