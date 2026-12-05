import { fileURLToPath } from 'node:url';
import { dirname, join, isAbsolute } from 'node:path';
import { homedir } from 'node:os';
import { existsSync } from 'node:fs';

export const ADAPTER = dirname(fileURLToPath(import.meta.url));
export const UNIVERSAL = false;
const packedEngine = join(ADAPTER, '../engine');
export const PACKAGE = existsSync(join(packedEngine, 'package.json')) ? packedEngine :
  join(ADAPTER, '../001-contract-desensitizer/04-dsh-plugin');
const configured = process.env.DOCUMENT_REDACTOR_HOME || process.env.WORKBUDDY_REDACTOR_HOME;
if (configured && !isAbsolute(configured)) throw Error('INVALID_DATA_HOME');
const base = process.platform === 'win32' ?
  join(process.env.LOCALAPPDATA || join(homedir(), 'AppData', 'Local'), 'WorkBuddy Document Redactor Beta') :
  join(homedir(), 'Library', 'Application Support', 'WorkBuddy Document Redactor Beta');
export const HOME = configured || join(base, 'data');
export const ROOT = join(HOME, 'workbench-data');
