
import sqlite3
import json
import uuid

from pathlib import Path
from datetime import datetime, timezone

from contextlib import contextmanager

from services.sequence_generator import generate_question_sequence


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "survey.db"



@contextmanager
def get_connection():
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()



def current_timestamp():
    return datetime.now(timezone.utc).isoformat()


def init_db():
    with get_connection() as conn:

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS surveys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                public_token TEXT NOT NULL UNIQUE,
                total_questions INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                survey_id INTEGER NOT NULL,
                question_no TEXT NOT NULL,
                question_type TEXT NOT NULL,
                question TEXT NOT NULL,
                options TEXT NOT NULL,
                max_response INTEGER,
                next_potential_question TEXT NOT NULL DEFAULT '[]',

                FOREIGN KEY (survey_id)
                    REFERENCES surveys(id)
                    ON DELETE CASCADE,

                UNIQUE(survey_id, question_no)
            );

            CREATE TABLE IF NOT EXISTS survey_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                survey_id INTEGER NOT NULL,
                session_token TEXT NOT NULL UNIQUE,
                sequence TEXT NOT NULL,

                name TEXT,
                age INTEGER,
                gender TEXT,
                email TEXT,

                status TEXT NOT NULL DEFAULT 'in_progress',
                created_at TEXT NOT NULL,
                submitted_at TEXT,

                FOREIGN KEY (survey_id)
                    REFERENCES surveys(id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS survey_responses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL,
                question_id INTEGER NOT NULL,
                answer TEXT NOT NULL,

                FOREIGN KEY (session_id)
                    REFERENCES survey_sessions(id)
                    ON DELETE CASCADE,

                FOREIGN KEY (question_id)
                    REFERENCES questions(id)
                    ON DELETE CASCADE,

                UNIQUE(session_id, question_id)
            );

            CREATE INDEX IF NOT EXISTS idx_questions_survey
                ON questions(survey_id);

            CREATE INDEX IF NOT EXISTS idx_sessions_survey
                ON survey_sessions(survey_id);

            CREATE INDEX IF NOT EXISTS idx_responses_session
                ON survey_responses(session_id);
        """)


def save_survey(title: str, questions: list) -> dict:
    if not questions:
        raise ValueError("Cannot save a survey without questions.")

    public_token = uuid.uuid4().hex

    with get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO surveys (
                title,
                public_token,
                total_questions,
                created_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            title,
            public_token,
            len(questions),
            current_timestamp()
        ))

        survey_id = cursor.lastrowid

        for question in questions:
            cursor.execute("""
                INSERT INTO questions (
                    survey_id,
                    question_no,
                    question_type,
                    question,
                    options,
                    max_response,
                    next_potential_question
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                survey_id,
                question["question_no"],
                question["question_type"],
                question["question"],
                json.dumps(question.get("options", [])),
                question.get("max_response", 0),
                json.dumps(
                    question.get("next_potential_question", [])
                )
            ))

    return {
        "survey_id": survey_id,
        "public_token": public_token,
        "total_questions": len(questions)
    }


def create_survey_session(public_token: str) -> dict:
    with get_connection() as conn:
        survey = conn.execute("""
            SELECT *
            FROM surveys
            WHERE public_token = ?
              AND status = 'active'
        """, (public_token,)).fetchone()

        if not survey:
            raise ValueError("Survey not found or inactive.")

        rows = conn.execute("""
            SELECT *
            FROM questions
            WHERE survey_id = ?
            ORDER BY id
        """, (survey["id"],)).fetchall()

        questions = []

        for row in rows:
            questions.append({
                "question_no": row["question_no"],
                "question_type": row["question_type"],
                "question": row["question"],
                "options": json.loads(row["options"]),
                "max_response": row["max_response"],
                "next_potential_question": json.loads(
                    row["next_potential_question"]
                )
            })

        sequence = generate_question_sequence(questions)

        session_token = uuid.uuid4().hex

        sequence_numbers = [
            question["question_no"]
            for question in sequence
        ]

        conn.execute("""
            INSERT INTO survey_sessions (
                survey_id,
                session_token,
                sequence,
                created_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            survey["id"],
            session_token,
            json.dumps(sequence_numbers),
            current_timestamp()
        ))

    return {
        "session_token": session_token,
        "title": survey["title"],
        "total_questions": len(sequence),
        "sequence": sequence_numbers
    }


def get_survey_session(session_token: str) -> dict | None:
    with get_connection() as conn:
        session = conn.execute("""
            SELECT
                ss.*,
                s.title,
                s.total_questions
            FROM survey_sessions ss
            JOIN surveys s ON s.id = ss.survey_id
            WHERE ss.session_token = ?
        """, (session_token,)).fetchone()

        if not session:
            return None

        sequence_numbers = json.loads(session["sequence"])

        rows = conn.execute("""
            SELECT *
            FROM questions
            WHERE survey_id = ?
        """, (session["survey_id"],)).fetchall()

        question_map = {}

        for row in rows:
            question_map[row["question_no"]] = {
                "question_no": row["question_no"],
                "question_type": row["question_type"],
                "question": row["question"],
                "options": json.loads(row["options"]),
                "max_response": row["max_response"]
            }

        ordered_questions = [
            question_map[q_no]
            for q_no in sequence_numbers
            if q_no in question_map
        ]

        return {
            "session_token": session["session_token"],
            "title": session["title"],
            "status": session["status"],
            "total_questions": session["total_questions"],
            "sequence": sequence_numbers,
            "questions": ordered_questions
        }



def submit_survey_response(
    session_token: str,
    name: str,
    age: int,
    gender: str,
    email: str,
    answers: list
) -> dict:

    with get_connection() as conn:

        session = conn.execute("""
            SELECT *
            FROM survey_sessions
            WHERE session_token = ?
        """, (session_token,)).fetchone()

        if not session:
            raise ValueError("Invalid survey session.")

        if session["status"] != "in_progress":
            raise ValueError("This survey has already been submitted.")

        sequence_numbers = json.loads(session["sequence"])

        # Create question_no -> answer mapping.
        answer_map = {}

        for item in answers:
            question_no = item["question_no"]

            if question_no in answer_map:
                raise ValueError(
                    f"Duplicate answer for {question_no}."
                )

            answer_map[question_no] = item["answer"]

        # Ensure all questions are answered exactly once.
        if (
            len(answer_map) != len(sequence_numbers)
            or set(answer_map.keys()) != set(sequence_numbers)
        ):
            raise ValueError(
                "Please answer every question exactly once."
            )

        # Fetch question IDs for this survey.
        question_rows = conn.execute("""
            SELECT id, question_no
            FROM questions
            WHERE survey_id = ?
        """, (session["survey_id"],)).fetchall()

        question_id_map = {
            row["question_no"]: row["id"]
            for row in question_rows
        }

        # Store all respondent answers.
        for question_no in sequence_numbers:

            question_id = question_id_map.get(question_no)

            if question_id is None:
                raise ValueError(
                    f"Question {question_no} was not found."
                )

            conn.execute("""
                INSERT INTO survey_responses (
                    session_id,
                    question_id,
                    answer
                )
                VALUES (?, ?, ?)
            """, (
                session["id"],
                question_id,
                json.dumps(answer_map[question_no])
            ))

        # Store respondent details and mark survey completed.
        conn.execute("""
            UPDATE survey_sessions
            SET
                name = ?,
                age = ?,
                gender = ?,
                email = ?,
                status = 'completed',
                submitted_at = ?
            WHERE id = ?
        """, (
            name,
            age,
            gender,
            email,
            current_timestamp(),
            session["id"]
        ))

        return {
            "status": "completed",
            "message": "Survey submitted successfully."
        }



# Initialize tables when this module is imported.
init_db()
