import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';

const args = process.argv.slice(2);
const value = name => {
  const index = args.indexOf(name);
  return index >= 0 ? args[index + 1] : '';
};
const center = value('--center') || 'http://127.0.0.1:' + (process.env.CONTENT_PORT || 8793);
const output = resolve(value('--output') || '.local/android-node.json');
const name = value('--name') || '采集手机';
const response = await fetch(center + '/api/nodes', {
  method: 'POST',
  headers: { 'content-type': 'application/json' },
  body: JSON.stringify({ name }),
});
const data = await response.json();
if (!response.ok) throw new Error(data.error || '设备凭据创建失败');
mkdirSync(dirname(output), { recursive: true, mode: 0o700 });
writeFileSync(output, JSON.stringify(data, null, 2) + '\n', { mode: 0o600 });
console.log('节点配置已写入 ' + output);
