import React from 'react';
import { createRoot } from 'react-dom/client';
import '@xterm/xterm/css/xterm.css';
import './style.css';
import './session.css';
import './workspace.css';
import App from './App.jsx';

createRoot(document.getElementById('root')).render(<App />);
