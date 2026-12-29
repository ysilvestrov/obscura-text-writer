// Serves workers/rewrite/dist the way Cloudflare does: the headers of `_headers` on every answer, 404.html for the rest.
import {createServer} from 'node:http';
import {readFileSync, existsSync, statSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const dist = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../workers/rewrite/dist');
const TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml', '.txt': 'text/plain', '.xml': 'application/xml'};
const headers = Object.fromEntries(readFileSync(path.join(dist, '_headers'), 'utf8').split(/\r?\n/).filter(line => /^\s+\S/.test(line))
  .map(line => [line.slice(0, line.indexOf(':')).trim(), line.slice(line.indexOf(':') + 1).trim()]));
createServer((request, response) => {
  const name = new URL(request.url, 'http://localhost').pathname.replace(/\/$/, '/index.html');
  const file = path.join(dist, name), found = file.startsWith(dist) && existsSync(file) && statSync(file).isFile();
  const served = found ? file : path.join(dist, '404.html');
  response.writeHead(found ? 200 : 404, {...headers, 'Content-Type': TYPES[path.extname(served)] || 'application/octet-stream'});
  response.end(readFileSync(served));
}).listen(Number(process.argv[2]), '127.0.0.1');
