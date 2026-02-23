# Service Booking + Admin Ops (Django, Server Rendered, PostgreSQL)

Portfolio-ready Django project for a service business (barbershop, clinic, home service) with booking flow and operational admin pages.

## Features

- User authentication: signup, login, logout
- Customer profile
- Service catalog
- Staff and weekly availability management
- Booking flow: select service -> select staff/date/time -> confirm
- Email notifications on booking confirmation and cancellation
- Admin ops dashboard (services, availability, bookings)
- Optional Stripe payment intent creation during booking confirmation
- Optional reviews and ratings after appointment completion

## Stack

- Django 6
- Server-rendered HTML templates
- PostgreSQL (production/optional local), SQLite (default local dev)
- Optional Stripe SDK integration

## Quick Start

1. Install dependencies:

```bash
pip install -r requirements.txt
```

2. Copy env template and update values:

```bash
# Windows (cmd)
copy .env.example .env

# macOS/Linux
cp .env.example .env
```

3. Export env vars in your shell (or load from `.env` using your own method).

4. Run migrations:

```bash
python manage.py makemigrations
python manage.py migrate
```

5. Create admin user:

```bash
python manage.py createsuperuser
```

6. Run the server:

```bash
python manage.py runserver
```

7. Seed demo data (services, staff, availability, sample booking, users):

```bash
python manage.py seed_sample_data
```

## PostgreSQL Setup (Optional)

If you want PostgreSQL instead of SQLite:

1. Set `USE_POSTGRES=True` in your env.
2. Create the database:

```bash
createdb service_booking
```

3. Run migrations again:

```bash
python manage.py migrate
```

## Core URLs

- `/` Home
- `/signup/` Sign up
- `/accounts/login/` Login
- `/services/` Service catalog
- `/book/start/` Booking flow start
- `/profile/` Customer profile and booking history
- `/ops/dashboard/` Admin ops dashboard (staff users only)
- `/admin/` Django admin

## Demo Credentials (after seed)

- Admin Ops: `adminops` / `AdminOps@123`
- Customer: `customer1` / `Customer@123`
- Staff A: `staffalex` / `StaffAlex@123`
- Staff B: `staffmia` / `StaffMia@123`

## Postman Collection

- Collection: `postman/service-booking.postman_collection.json`
- Environment: `postman/service-booking.local.postman_environment.json`
- Uses Django sessions and CSRF token capture (works against server-rendered form endpoints).

## Notes

- By default the app uses SQLite (`db.sqlite3`) so the project starts cleanly.
- To use PostgreSQL, set `USE_POSTGRES=True` and configure `POSTGRES_*` values.
- Stripe is optional; if `STRIPE_SECRET_KEY` is not set, booking still works without payment intent creation.
