import React from 'react';
import { createRoot } from 'react-dom/client';
import client from './client-entry.js';

const root = createRoot(document.getElementById('root'));
const controls = {
  toggleSidebar() {
    document.body.toggleAttribute('data-sidebar-collapsed');
  },
  back() {
    document.getElementById('return-notice').hidden = false;
  },
};
const connection = {
  rpc: {
    async call(_path, method, payload) {
      const response = await fetch('/api/document.redactor', {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ type: 'client-request', method, rpcId: crypto.randomUUID(), payload }),
      });
      if (!response.ok) throw Object.assign(Error('本机连接失败，请重新打开工作台。'), {code:'LOCAL_CONNECTION_FAILED'});
      return (await response.json()).result;
    },
  },
};
const slots = {
  inject(_slot, factory) { factory(); },
  register(options, Component) {
    if (options.key === 'document-redactor') {
      root.render(React.createElement(Component, options.inject()));
    }
  },
};
client.apply({ slots, connection, layout: {
  toggleSidebar: controls.toggleSidebar,
  selectPanel: controls.back,
} });
