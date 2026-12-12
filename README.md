# Resumind Backend

Django REST API for authentication, resume analysis and building, interview practice, HR analytics, recruitment, notifications and email automation.

## Setup

1. Create and activate a virtual environment.
2. Run `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env` and enter local values.
4. Run `python manage.py migrate`.
5. Start with `python manage.py runserver 127.0.0.1:8000`.

## Verification

Run `python manage.py test`. For a production configuration audit, set production-style environment values and run `python manage.py check --deploy`.

## Deployment

The Dockerfile runs migrations and Gunicorn. `render.yaml` provisions the API and PostgreSQL. Set all secret values in the hosting dashboard. Optional S3-compatible media storage uses the documented `AWS_*` variables.
