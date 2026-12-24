
import random


def generate_question_sequence(questions: list) -> list:
    """
    Generates a randomized sequence of questions.

    Rules:
    1. Start with the first question.
    2. Randomly select from next_potential_question.
    3. Never repeat an already visited question.
    4. If no potential questions remain, fall back
       to the original questionnaire order.
    5. Continue until every question is visited.
    """

    if not questions:
        return []

    # Map question numbers to their corresponding objects
    question_map = {
        question["question_no"]: question
        for question in questions
    }

    # Preserve original questionnaire order
    original_order = [
        question["question_no"]
        for question in questions
    ]

    visited = set()
    sequence = []

    # Start with the first question
    current_question = original_order[0]

    while len(visited) < len(original_order):

        # Skip if already visited
        if current_question in visited:
            remaining = [
                q_no for q_no in original_order
                if q_no not in visited
            ]

            if not remaining:
                break

            current_question = remaining[0]

        # Add current question
        visited.add(current_question)

        sequence.append(
            question_map[current_question]
        )

        # Get potential next questions
        potential_questions = question_map[
            current_question
        ].get("next_potential_question", [])

        # Filter out already visited and invalid questions
        available_questions = [
            q_no
            for q_no in potential_questions
            if q_no in question_map
            and q_no not in visited
        ]

        # Randomly select the next question
        if available_questions:

            current_question = random.choice(
                available_questions
            )

        else:
            # Fallback to original questionnaire order
            remaining_questions = [
                q_no
                for q_no in original_order
                if q_no not in visited
            ]

            if not remaining_questions:
                break

            current_question = remaining_questions[0]

    return sequence
