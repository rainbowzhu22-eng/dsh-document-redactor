// All desktop hosts share the same local output validation and folder state.
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { PACKAGE } from './paths.mjs';
const native=await import(pathToFileURL(join(PACKAGE,'native-export.js')).href);
export const {saveExport,openExport,createNativeExports,validNativeExportCommand,runNativeExport}=native;
