"""Script to migrate workers table - add new columns."""
import pymysql
from dotenv import load_dotenv
import os

load_dotenv()

DB_HOST = os.getenv('DB_HOST', '127.0.0.1')
DB_PORT = int(os.getenv('DB_PORT', 3306))
DB_USER = os.getenv('DB_USER', 'root')
DB_PASSWORD = os.getenv('DB_PASSWORD', '')
DB_NAME = os.getenv('DB_NAME', 'safe_worker')

conn = pymysql.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASSWORD, database=DB_NAME, autocommit=True)
cursor = conn.cursor()

cursor.execute('DESCRIBE workers')
columns = [row[0] for row in cursor.fetchall()]
print('Current columns:', columns)

alter_statements = []
if 'date_of_birth' not in columns:
    alter_statements.append('ADD COLUMN `date_of_birth` DATE NULL AFTER `full_name`')
if 'gender' not in columns:
    alter_statements.append('ADD COLUMN `gender` VARCHAR(10) NULL AFTER `date_of_birth`')
if 'hire_date' not in columns:
    alter_statements.append('ADD COLUMN `hire_date` DATE NULL AFTER `position`')
if 'face_image' not in columns:
    alter_statements.append('ADD COLUMN `face_image` VARCHAR(255) NULL AFTER `hire_date`')

if alter_statements:
    sql = 'ALTER TABLE `workers` ' + ', '.join(alter_statements)
    print('Executing:', sql)
    cursor.execute(sql)
    print('[OK] Migration successful!')
else:
    print('[OK] Table workers already has all columns.')

cursor.execute('DESCRIBE workers')
for row in cursor.fetchall():
    print(row)

conn.close()
print('DONE')
