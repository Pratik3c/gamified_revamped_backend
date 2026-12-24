
import inspect
import json
import os
import tempfile

from pathlib import Path
from typing import Any

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from database import (
    save_survey,
    create_survey_session,
    get_survey_session,
    submit_survey_response,
)

from services.pdf_to_json import convert_pdf_to_questions

from services.ccp_call import (
    TREE_WORKFLOW,
    run_workflow,
)

from schemas.ques_template import QuesTemplate
from schemas.survey_submission import SurveySubmission


app = FastAPI(
    title="Adaptive Survey API",
    version="1.0.0"
)


FRONTEND_BASE_URL = os.getenv(
    "FRONTEND_BASE_URL",
    "http://localhost:5173"
)


# Update this list with your frontend's deployed URL.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def home():
    return {
        "message": "Adaptive Survey API is running."
    }

@app.post("/upload-questionnaire")
async def upload_questionnaire(
    title: str = Form(...),
    file: UploadFile = File(...)
):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Please upload a PDF file."
        )

    try:
        file_bytes = await file.read()

        if not file_bytes:
            raise HTTPException(
                status_code=400,
                detail="Uploaded PDF is empty."
            )

        # Save uploaded PDF temporarily.
        with tempfile.NamedTemporaryFile(
            suffix=".pdf",
            delete=False
        ) as temp_file:
            temp_file.write(file_bytes)
            temp_pdf_path = temp_file.name

        try:
            # STEP 1: Extract questions from PDF.
            extracted_questions = convert_pdf_to_questions(
                temp_pdf_path
            )

        finally:
            Path(temp_pdf_path).unlink(missing_ok=True)

        # STEP 2: Send extracted questions to CCP.
        ccp_result = run_workflow(
            TREE_WORKFLOW,
            {
                "questions": extracted_questions
            }
        )

        # Support either synchronous or asynchronous run_workflow.
        if inspect.isawaitable(ccp_result):
            ccp_result = await ccp_result

        # STEP 3: Normalize CCP result to a dictionary.
        if hasattr(ccp_result, "model_dump"):
            ccp_payload = ccp_result.model_dump()
        elif isinstance(ccp_result, str):
            ccp_payload = json.loads(ccp_result)
        else:
            ccp_payload = ccp_result

        if not isinstance(ccp_payload, dict):
            raise ValueError(
                "CCP must return a JSON object."
            )

        # STEP 4: Validate CCP response.
        validated_payload = QuesTemplate.model_validate(
            ccp_payload
        )

        if hasattr(validated_payload, "model_dump"):
            validated_data = validated_payload.model_dump()
        else:
            validated_data = validated_payload.dict()

        ccp_questions = validated_data.get("questions", [])

        if not ccp_questions:
            raise ValueError(
                "CCP did not return any questions."
            )

        # STEP 5: Save survey and CCP-enriched questions.
        survey_data = save_survey(
            title=title,
            questions=ccp_questions
        )

        public_token = survey_data["public_token"]

        # This is the FRONTEND page URL, not the FastAPI endpoint.
        shareable_url = (
            f"{FRONTEND_BASE_URL}/survey/{public_token}"
        )

        return {
            "message": "Survey created successfully.",
            "survey_id": survey_data["survey_id"],
            "public_token": public_token,
            "total_questions": survey_data["total_questions"],
            "shareable_url": shareable_url
        }

    except HTTPException:
        raise

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Could not create survey: {str(error)}"
        )


@app.post("/survey/{public_token}/start")
def start_survey(public_token: str):
    """
    Creates one respondent session and generates its sequence.

    Call this only when starting a new respondent session.
    Do not call it again on page refresh.
    """
    try:
        return create_survey_session(public_token)

    except ValueError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error)
        )


@app.get("/survey/session/{session_token}")
def retrieve_survey_session(session_token: str):
    """
    Retrieves the existing session and its saved sequence.
    Used when a respondent refreshes the survey page.
    """
    session = get_survey_session(session_token)

    if not session:
        raise HTTPException(
            status_code=404,
            detail="Survey session not found."
        )

    return session


@app.post("/survey/session/{session_token}/submit")
def submit_survey(
    session_token: str,
    submission: SurveySubmission
):
    try:
        submission_data = submission.model_dump()

        return submit_survey_response(
            session_token=session_token,
            name=submission_data["name"],
            age=submission_data["age"],
            gender=submission_data["gender"],
            email=str(submission_data["email"]),
            answers=[
                answer.model_dump()
                for answer in submission.answers
            ]
        )

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Could not submit survey: {str(error)}"
        )
