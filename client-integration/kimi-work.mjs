import {existsSync} from 'node:fs';
import {join} from 'node:path';
import {homedir} from 'node:os';
export function findKimiWork() {
 const share=process.env.KIMI_SHARE_DIR||join(homedir(),'Library/Application Support/kimi-desktop/daimon-share');
 const app=process.env.DOCUMENT_REDACTOR_KIMI_APP||'/Applications/Kimi.app';
 const scripts=join(share,'daimon/skills/plugin-builder/scripts');
 const binary=join(app,'Contents/Resources/resources/daimon-bundle/bin/kimi-daimon');
 const python=join(app,'Contents/Resources/resources/daimon-bundle/runtime/python/cpython-3.12/bin/python3.12');
 return existsSync(binary)&&existsSync(join(scripts,'register_personal.py'))?{share,scripts,binary,python:existsSync(python)?python:undefined}:null;
}
