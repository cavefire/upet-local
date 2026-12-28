import { createContext, use } from 'react';

export type AppDialog = 'pair' | 'import';
export const DialogContext = createContext<(dialog: AppDialog) => void>(() => {});
/** Opens a dialog that several pages use. */
export const useOpenDialog = () => use(DialogContext);
