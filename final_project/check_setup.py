"""Quick health check:  python check_setup.py   (run it from the project folder)"""
import importlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
print(f"Python {sys.version.split()[0]}  ({'OK' if (3, 10) <= sys.version_info[:2] <= (3, 11) else 'TensorFlow 2.15 needs Python 3.10 or 3.11'})")

problems = []
print("\nPackages")
for module, pip_name in [
    ("flask", "Flask"), ("flask_sqlalchemy", "Flask-SQLAlchemy"), ("flask_login", "Flask-Login"),
    ("flask_wtf", "Flask-WTF"), ("email_validator", "email-validator"), ("dotenv", "python-dotenv"),
    ("PIL", "pillow"), ("numpy", "numpy"), ("cv2", "opencv-python"), ("requests", "requests"),
    ("matplotlib", "matplotlib"), ("reportlab", "reportlab"), ("tensorflow", "tensorflow"),
]:
    try:
        importlib.import_module(module)
        print(f"  ok       {pip_name}")
    except Exception as exc:
        print(f"  MISSING  {pip_name}")
        problems.append(f"pip install {pip_name}   ({type(exc).__name__})")

print("\nProject files")
for rel in [
    "run.py", "config.py", ".env", "app/__init__.py", "app/models/history.py",
    "app/services/gemini_service.py", "app/services/predictor.py", "app/services/reports_service.py",
    "app/controllers/analytics_controller.py", "app/views/templates/main/analytics.html",
    "app/views/static/js/main.js", "app/views/static/js/charts.js", "app/views/static/css/style.css",
]:
    exists = os.path.exists(os.path.join(HERE, rel))
    print(f"  {'ok     ' if exists else 'MISSING'}  {rel}")
    if not exists:
        problems.append(f"file missing: {rel}")

print("\nSettings (.env)")
sys.path.insert(0, HERE)
try:
    from config import Config
    print(f"  Gemini key set : {'yes' if Config.GEMINI_API_KEY else 'NO - add GEMINI_API_KEY to .env'}")
    print(f"  Gemini model   : {Config.GEMINI_MODEL}")
    print(f"  Engine         : {Config.PREDICTOR_BACKEND}")
    print(f"  CNN model file : {'found' if os.path.exists(Config.MODEL_PATH) else 'not found (run: python -m app.services.train_model)'}")
    if not Config.GEMINI_API_KEY:
        problems.append("GEMINI_API_KEY is empty in .env")
except Exception as exc:
    problems.append(f"config.py could not load: {exc}")

print("\n" + ("Everything looks good. Start the app with: python run.py" if not problems else "Fix these first:"))
for p in problems:
    print("  -", p)
