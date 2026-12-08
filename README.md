# TeknoyHelp: Teknoys helping Teknoys

TeknoyHelp is a Django web application for CIT-U students. A student posts a campus errand with a reward, another student accepts it, and both track it from posting until the reward is confirmed. They can chat in the app and get notifications about every change.

## Deployment

**Live site:** https://teknoyhelp.onrender.com

The site runs on Render's free plan. It sleeps when it is not used, so the first load can take about a minute.

### Test accounts (test passwords only)

| Role | Username | Password |
|---|---|---|
| Admin | `testadmin` | `Teknoy@2026` |
| Member | `testmember` | `Teknoy@2026` |
| Member | `testmember2` | `Teknoy@2026` |

Log in with two members in two different browsers to try the full errand flow. The command `python manage.py seed_demo` creates these accounts and sample errands.

## Tech stack
- Django (templates for the frontend)
- PostgreSQL on Supabase
- Supabase Storage (profile photos and chat photos)
- Bootstrap 5
- gunicorn and WhiteNoise on Render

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

### In-app chat
- Private chat between the owner and the task taker, with text and photos
- Photos are kept in a private bucket and only shown to the owner and the taker
- Chats are deleted 7 days after an errand is finished or cancelled, and when the taker withdraws

### Notifications
- Bell icon in the header with an unread counter (a small box on computers, a full-width panel on phones)
- Notifies about accepted, withdrawn, completed, confirmed, cancelled and overdue errands and new chat messages

## Security and hardening
- Server-side validation on every form
- Login and role checks inside every view
- Users can only edit or delete their own records (404 otherwise)
- CSRF token on every POST form; delete, cancel and status changes use POST only
- Custom 404, 403 and 500 pages; DEBUG is off on the deployed site
- Database constraints, `PROTECT` on foreign keys, `transaction.atomic()` and row locking
- HTTPS redirect, secure cookies and HSTS on Render
- Secrets stay in environment variables (never committed)

## Deployment steps I followed
1. Added `gunicorn` and `whitenoise` to `requirements.txt` and removed packages that Render cannot install.
2. Added `build.sh`, which installs the packages, runs `collectstatic` and applies the migrations.
3. Updated `config/settings.py`: `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` include the Render domain, WhiteNoise serves the static files, and HTTPS and cookie security are on when running on Render.
4. Merged `deploy/production-settings` into `develop`, then `develop` into `main`.
5. On render.com: **New + > Web Service**, connected this GitHub repository, branch `main`.
6. Build command: `bash build.sh`. Start command: `gunicorn config.wsgi:application`. Instance type: Free.
7. Added the environment variables in Render: `SECRET_KEY`, `DEBUG=False`, `ALLOWED_HOSTS`, `PYTHON_VERSION`, `WEB_CONCURRENCY`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `SUPABASE_PROJECT_REF`, `SUPABASE_S3_ACCESS_KEY`, `SUPABASE_S3_SECRET_KEY`, `SUPABASE_S3_REGION`, `SUPABASE_BUCKET`, `SUPABASE_CHAT_BUCKET`.
8. Created the test accounts and sample data with `python manage.py seed_demo` (it uses the same Supabase database).
9. Opened the live link in a private window and tested login, the errand flow, chat, notifications and the 404 page.

## Local setup
1. Clone the repository and open the folder.
2. Create and activate a virtual environment: `python -m venv venv` then `venv\Scripts\activate`
3. Install packages: `python -m pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and fill in your own Supabase values. Set `DEBUG=True` while developing.
5. Create the tables: `python manage.py migrate`
6. Create the test accounts and sample data: `python manage.py seed_demo`
7. Run the server: `python manage.py runserver`
8. Open http://127.0.0.1:8000

## Running the tests
```
python manage.py test --settings=config.test_settings
```