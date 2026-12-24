
import fitz
import json
import re
import argparse

from pathlib import Path


# --------------------------------------------------
# QUESTION TYPE NORMALIZATION
# --------------------------------------------------

def normalize_question_type(raw_type):

    raw_type = raw_type.lower()

    type_mapping = {
        "fill-up": "fill_up",
        "single choice": "single_choice",
        "multi-select": "multi_select",
        "scale": "scale",
        "yes / no": "yes_no"
    }

    for key, value in type_mapping.items():

        if raw_type.startswith(key):
            return value

    return raw_type.replace(" ", "_")


# --------------------------------------------------
# EXTRACT TEXT FROM PDF
# --------------------------------------------------

def extract_pdf_text(pdf_path):

    doc = fitz.open(pdf_path)

    try:
        extracted_text = ""

        for page in doc:
            extracted_text += page.get_text() + "\n"

        return extracted_text

    finally:
        doc.close()


# --------------------------------------------------
# PARSE QUESTIONS
# --------------------------------------------------

def parse_questions(text):

    questions = []

    matches = list(
        re.finditer(r"(?m)^Q(\d+)\s*", text)
    )

    for i, match in enumerate(matches):

        start = match.start()

        end = (
            matches[i + 1].start()
            if i + 1 < len(matches)
            else len(text)
        )

        question_block = text[start:end]

        question_no = f"Q{match.group(1)}"

        # Extract question type
        type_match = re.search(
            r"QUESTION TYPE:\s*(.+)",
            question_block,
            re.IGNORECASE
        )

        if not type_match:
            print(
                f"Skipping {question_no}: question type not found"
            )
            continue

        raw_type = type_match.group(1).strip()

        question_type = normalize_question_type(raw_type)

        # Extract question text
        question_text = question_block[
            match.end() - start:type_match.start()
        ]

        question_text = re.sub(
            r"\s+", " ", question_text
        ).strip()

        # Extract maximum response count
        max_response = None

        max_match = re.search(
            r"up to\s+(\d+)",
            raw_type,
            re.IGNORECASE
        )

        if max_match:
            max_response = int(max_match.group(1))

        # Extract options
        options = []

        option_section = question_block[
            type_match.end():
        ]

        for line in option_section.splitlines():

            line = line.strip()

            if not line:
                continue

            if line in [
                "I", "l", "|", "■", "□", "☐", "✓"
            ]:
                continue

            line = re.sub(
                r"^[Il|■□☐✓]\s*", "", line
            )

            if not line:
                continue

            if line.lower().startswith("select no more"):
                continue

            if line.lower() == "questionnaire":
                continue

            if re.match(
                r"^page\s+\d+$",
                line,
                re.IGNORECASE
            ):
                continue

            if line.startswith("Answer:"):
                continue

            options.append(line)

        # Build question object
        question_data = {
            "question_no": question_no,
            "question_type": question_type,
            "question": question_text,
            "options": options
        }

        if max_response is not None:
            question_data["max_response"] = max_response

        questions.append(question_data)

    return questions



def convert_pdf_to_questions(pdf_path: str) -> list:
    text = extract_pdf_text(pdf_path)
    questions = parse_questions(text)

    if not questions:
        raise ValueError(
            "No questions could be extracted from the PDF."
        )

    return questions

