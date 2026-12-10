import os

hits = []
for root, dirs, files in os.walk('.'):
    dirs[:] = [d for d in dirs if d not in ['.git', '__pycache__', 'node_modules', 'venv']]
    for f in files:
        if f.endswith('.py'):
            path = os.path.join(root, f)
            with open(path, encoding='utf-8', errors='ignore') as fh:
                for i, line in enumerate(fh, 1):
                    if 'antigravity' in line.lower():
                        hits.append(f'{path}:{i}: {line.rstrip()}')
for h in hits:
    print(h)
print(f'Total: {len(hits)} hit(s)')
