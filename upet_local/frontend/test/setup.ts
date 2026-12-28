import { cleanup } from '@testing-library/react';
import { afterEach, vi } from 'vitest';

afterEach(cleanup);

// What jsdom doesn't have
HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.open = true; };
HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) { this.open = false; };
vi.stubGlobal('scrollTo', () => {});
vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
