import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {PACKAGE} from './paths.mjs';
export const VERSION=JSON.parse(readFileSync(join(PACKAGE,'package.json'),'utf8')).version;
