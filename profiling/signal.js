'use strict';
// Run inside the API container: send a signal to the application's processes.
//   node /prof/signal.js SIGUSR2          -> all app processes (start profiling)
//   node /prof/signal.js SIGTERM workers  -> pause the primary (SIGSTOP), then stop the
//     workers so that each writes its profile; the container is removed afterwards.
const fs = require('node:fs');
const [sig, which] = process.argv.slice(2);
const app = new Map();                      // pid -> ppid
for (const p of fs.readdirSync('/proc')) {
  if (!/^\d+$/.test(p) || Number(p) === process.pid) continue;
  let cmd = '', stat = '';
  try {
    cmd = fs.readFileSync(`/proc/${p}/cmdline`, 'utf8');
    stat = fs.readFileSync(`/proc/${p}/stat`, 'utf8');
  } catch { continue; }
  // the program itself must be node (docker-init's command line contains the same text)
  const argv0 = cmd.split('\0')[0];
  if (/(^|\/)node$/.test(argv0) && /(src\/cluster\.js|dist\/main\.js)/.test(cmd) && !cmd.includes('signal.js')) {
    app.set(Number(p), Number(stat.slice(stat.lastIndexOf(')') + 2).split(' ')[1]));
  }
}
let n = 0;
if (which === 'workers') {
  // Pause the primary first: otherwise it exits as soon as the first worker exits
  // (a crashed worker ends the run), PID 1 of the container follows, and the
  // second worker is killed before it has written its profile.
  for (const [pid, ppid] of app) if (!app.has(ppid)) { try { process.kill(pid, 'SIGSTOP'); } catch {} }
}
for (const [pid, ppid] of app) {
  if (which === 'workers' && !app.has(ppid)) continue;   // primary: parent is not an app process
  try { process.kill(pid, sig); n++; } catch {}
}
console.log(`${sig} sent to ${n} of ${app.size} app processes`);
