# Digital College Notice Board Manager
Flask + SQLite + HTML/CSS/JS full stack project.

## Run (Windows / Linux / Mac)
    python -m venv venv
    venv\Scripts\activate          (Linux/Mac: source venv/bin/activate)
    pip install -r requirements.txt
    python app.py
Open http://127.0.0.1:5000

Default faculty login:  admin@college.edu / admin123   (change it!)

## Optional email alerts
Set environment variables: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, SECRET_KEY
Without them, emails are printed in the terminal (simulation mode).

## Deploy
Render / Railway:  Build: pip install -r requirements.txt   Start: gunicorn app:app
PythonAnywhere:    see the PDF guide.
