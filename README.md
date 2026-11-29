# TeknoyHelp: Teknoys helping Teknoys

TeknoyHelp is a Django web application for CIT-U students. A student posts a campus errand with a reward, another student accepts it, and both track it from posting until the reward is confirmed.

## Tech stack
- Django (templates for the frontend)
- PostgreSQL on Supabase
- Supabase Storage (profile photos)
- Bootstrap 5

## Features

### Standard features
- Account registration with validation, hashed passwords and CIT-U email check
- Login and logout
- Role-based dashboards (Member and Admin)
- User profile (view and edit, with photo)

### Core feature: Errand Requests
- Post errands with a category, description, location, deadline and reward
- Browse, search, filter and sort open errands
- Edit or delete your own open errands
- Accept, withdraw, complete; the owner confirms the reward or cancels an accepted errand
- Overdue errands are flagged
- My Requests and My Tasks history with status filters
- Admin can view and delete any errand and sees system statistics

Errand flow: Open -> In progress -> Awaiting confirmation -> Reward confirmed (or Cancelled)

## Security and hardening
- Server-side validation on every form
- Login and role checks inside every view
- Users can only edit or delete their own records (404 otherwise)
- CSRF token on every POST form; delete, cancel and status changes use POST only
- Custom 404, 403 and 500 pages; DEBUG is controlled from `.env`
- Database constraints, `PROTECT` on foreign keys, `transaction.atomic()` and row locking
- Secrets stay in `.env` (never committed)

## Setup
1. Clone the repository and open the folder.
2. Create and activate a virtual environment: `python -m venv venv` then `venv\Scripts\activate`
3. Install packages: `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and fill in your own Supabase values.
5. Create the tables: `python manage.py migrate`
6. Create an admin: `python manage.py createsuperuser`
7. Run the server: `python manage.py runserver`
8. Open http://127.0.0.1:8000

## Running the tests