import React, { createContext, useState, useContext, useCallback } from 'react';
import ToastContainer from '../components/common/ToastContainer';

const ToastContext = createContext();

export const useToast = () => {
    const context = useContext(ToastContext);
    if (!context) {
        throw new Error('useToast must be used within a ToastProvider');
    }
    return context;
};

export const ToastProvider = ({ children }) => {
    const [toasts, setToasts] = useState([]);

    // options.action: { label, onClick } shows a button on the toast (e.g. "Review")
    const addToast = useCallback((message, type = 'info', duration = 3000, options = {}) => {
        const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
        setToasts((prevToasts) => [...prevToasts, { id, message, type, duration, action: options.action }]);
    }, []);

    const removeToast = useCallback((id) => {
        setToasts((prevToasts) => prevToasts.filter((toast) => toast.id !== id));
    }, []);

    const success = useCallback((message, duration, options) => addToast(message, 'success', duration, options), [addToast]);
    const error = useCallback((message, duration, options) => addToast(message, 'error', duration, options), [addToast]);
    const warning = useCallback((message, duration, options) => addToast(message, 'warning', duration, options), [addToast]);
    const info = useCallback((message, duration, options) => addToast(message, 'info', duration, options), [addToast]);

    return (
        <ToastContext.Provider value={{ addToast, removeToast, success, error, warning, info }}>
            {children}
            <ToastContainer toasts={toasts} removeToast={removeToast} />
        </ToastContext.Provider>
    );
};
