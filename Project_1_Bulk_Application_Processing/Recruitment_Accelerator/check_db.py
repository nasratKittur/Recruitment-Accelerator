import sqlite3
con = sqlite3.connect('data/recruitment.db')
cur = con.cursor()
tables = ['candidates', 'jobs', 'processing_batches', 'applications', 'communications']
for t in tables:
    count = cur.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]
    print(f'{t}: {count}')
con.close()
