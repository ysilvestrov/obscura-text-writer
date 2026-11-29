import subprocess, sys
from pathlib import Path
pack = Path(sys.argv[1]).resolve(); out = Path(sys.argv[2])
files = [str(pack / 'TASK.md')] + [str(p) for p in sorted(pack.rglob('*')) if p.is_file() and p.name != 'TASK.md']
prompt = (f'You have no shell in this session: a shell command is denied. Read files with read_file and absolute paths only, '
          f'inside the folder {pack}. Any other read is denied too, and a denied action ends your run with no answer. '
          f'Files ({len(files)}): ' + '; '.join(files) + '. Read TASK.md first and do exactly what it says. Return only the JSON object.')
r = subprocess.run(['agy', '--settings', '{"permissions":{"deny":["write_file(*)"]}}', '--sandbox', '--model', 'gemini-4-argon',
                    '--output-format', 'text', '-p', prompt], cwd=pack, capture_output=True, text=True, encoding='utf-8', timeout=1700)
out.write_text(r.stdout, encoding='utf-8'); print('exit', r.returncode, 'files', len(files)); print(r.stderr[-500:])
