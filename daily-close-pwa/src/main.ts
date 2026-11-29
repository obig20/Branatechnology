import './styles.css';
import './register-sw';
import { createElement } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';

export const BRAND_EN = 'Brana Technology';
export const BRAND_AM = 'ብራና ቴክኖሎጂ';

const rootEl = document.getElementById('root') ?? document.getElementById('app');
if (rootEl) {
  createRoot(rootEl).render(createElement(App));
}
