# Project instructions

## Development rules

- Do not execute terminal commands.
- Do not install or update dependencies.
- Do not run tests, migrations, linters or formatters.
- Do not start application processes.
- Do not execute Git commands.
- Provide necessary commands for manual execution.
- Do not read or expose secrets from the .env file.
- Do not inspect the .venv directory.
- Do not use Docker or Docker Compose.
- Do not modify unrelated files.
- Do not introduce unnecessary abstractions.
- Do not implement functionality outside the requested scope.
- Do not claim that tests passed unless results were provided.

## Code requirements

- Use asynchronous database operations.
- Use explicit type annotations.
- Separate HTTP handlers from business logic.
- Use SQLAlchemy 2.0 style.
- Use Pydantic v2.
- Use Alembic for database migrations.
- Use Decimal for monetary calculations.
- Store timestamps in UTC.
- Write code and identifiers in English.
- Communicate with the project owner in Russian.

## Workflow

- Implement functionality incrementally.
- Reuse existing code and dependencies.
- Ask for clarification when business requirements are ambiguous.
- After each stage, provide a concise summary of changes.
- Provide commands required for manual verification.
- Wait for confirmation before proceeding to the next stage.

## Project documentation

Maintain the following files as the persistent project context:

- docs/ARCHITECTURE.md
- docs/REQUIREMENTS.md
- docs/PROGRESS.md

Before starting a new task, read the relevant project documentation.

### ARCHITECTURE.md

Maintain:
- Architecture and technology stack.
- Project structure.
- Database entities and relationships.
- Module responsibilities.
- Technical decisions and their rationale.
- API conventions.
- Transaction boundaries.

### REQUIREMENTS.md

Maintain:
- Functional requirements.
- Business rules.
- User scenarios.
- Validation rules.
- Order status transitions.
- MVP scope and limitations.
- Approved business decisions.

Do not change approved business requirements without the project owner's approval.

### PROGRESS.md

Maintain:
- Current development stage.
- Completed tasks.
- Pending tasks.
- Known issues.
- Verification status.
- Next steps.

Update relevant documentation after each completed development stage.

Keep documentation concise, accurate and synchronized with the implementation.
Avoid duplicating information across documentation files.
Never store credentials or secrets in documentation.
