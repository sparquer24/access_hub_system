import React from 'react';
import ReactDOM from 'react-dom/client';
import { unstableSetRender } from 'antd';
import './index.css';
import App from './App';
import reportWebVitals from './reportWebVitals';

// Suppress non-error console output in production
if (process.env.NODE_ENV === 'production') {
  const noop = () => {};
  console.log = noop;
  console.info = noop;
  console.debug = noop;
  console.warn = noop;
  // console.error is intentionally preserved
}

// antd v5 renders message.*, notification.* and Modal.confirm() itself, with the
// React 18 API by default; under React 19 they silently showed nothing. This is
// antd's documented React 19 hook (https://ant.design/docs/react/v5-for-19).
unstableSetRender((node, container) => {
  container._reactRoot ||= ReactDOM.createRoot(container);
  const reactRoot = container._reactRoot;
  reactRoot.render(node);
  return async () => {
    await new Promise((resolve) => { setTimeout(resolve, 0); });
    reactRoot.unmount();
  };
});

const root = ReactDOM.createRoot(document.getElementById('root'));
root.render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);

// If you want to start measuring performance in your app, pass a function
// to log results (for example: reportWebVitals(console.log))
// or send to an analytics endpoint. Learn more: https://bit.ly/CRA-vitals
reportWebVitals();
