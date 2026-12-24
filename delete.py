import sqlite3

conn = sqlite3.connect("data/survey.db")
cursor = conn.cursor()

cursor.execute("DROP TABLE IF EXISTS survey_sequence")
conn.commit()
conn.close()
