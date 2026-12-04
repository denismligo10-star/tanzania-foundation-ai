# Tanzania Foundation AI

An ambitious AI research project originating from Tanzania.

## Vision
To develop a powerful general-purpose foundation model with strong African language capabilities and global relevance.

## Core Research Areas
- Foundation Models
- African Language Intelligence
- Natural Language Processing
- Machine Learning
- Reasoning and Evaluation
- AI Safety

## Technology Stack
- Python, PyTorch, FastAPI
- PostgreSQL for cloud accounts and project persistence
- SQLAlchemy, JWT authentication, Argon2 password hashing
- GitHub Pages frontend and Render API

## Cloud accounts and Projects
The `feature/cloud-accounts-projects` branch introduces account registration/sign-in and private cloud projects. Each project is scoped to its authenticated owner.

Before deploying, configure `DATABASE_URL` and `JWT_SECRET_KEY` on the Render backend. Keep `TFAI_ADMIN_TOKEN` separate and unchanged. See [Cloud Accounts and Projects setup](docs/PROJECTS_SETUP.md) for deployment instructions and API routes.

## Development Principles
- Original research
- Responsible data collection
- Reproducible experiments
- Transparent evaluation
- Responsible AI development

## Project Status
Experimental research and initial product development. Model outputs are experimental and should be evaluated before production use.
