# RetailQC - Automated Visual Quality Control

Upload or capture a photo of a product. The AI names it, marks any visible damage, scores its
condition and writes a full report. A local CNN gives a second opinion and a heatmap.

> Scope: only **visible external physical/electrical damage** is judged. Internal circuitry and
> hidden connections cannot be seen in a photo.

## Features
- Gemini vision names the product, grades it (A-D), scores it 0-100, lists defects with location,
  severity and impact, and writes a checklist, risk level, next steps and what it could not verify
- Numbered defect boxes on the photo, plus a Grad-CAM heatmap from the local CNN
- CNN vs Gemini comparison on every photo, and a benchmark script for your report
- Camera capture and batch upload (up to 12 photos) with a combined PDF
- PDF report per inspection, CSV export of the history
- Analytics dashboard (pass rate, trends, common defects, categories, risk, model agreement)
- Three themes: Petrol, Plum, Daylight
- Training, evaluation (accuracy, precision, recall, F1, ROC-AUC, confusion matrix) and dataset tools

## Setup on Windows (Python 3.10 or 3.11 only)
```
cd final_project
py -3.11 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe check_setup.py
.\venv\Scripts\python.exe run.py
```
Open http://localhost:5000, register, log in and go to **Inspect**.
Next time you only need `.\venv\Scripts\python.exe run.py`.

## Settings (`.env`, restart the app after editing)
| Key | Meaning |
|---|---|
| `GEMINI_API_KEY` | Your key from https://aistudio.google.com/apikey |
| `GEMINI_MODEL` | Model name. Run `python list_models.py` to see valid names |
| `PREDICTOR_BACKEND` | `gemini` (default) or `cnn` (local model only) |
| `COMPARE_WITH_CNN` | `true` runs the local CNN beside Gemini for a second opinion and heatmap |
| `SECRET_KEY` | Change this before deploying |

Never share or upload `.env`. If your key was ever pasted somewhere public, create a new one.

## Train and measure the CNN
Put photos in `raw\good` and `raw\defective` (for example from MVTec AD, NEU-DET or your own), then:
```
.\venv\Scripts\python.exe -m app.services.dataset_tools split --src raw --dst dataset
.\venv\Scripts\python.exe -m app.services.dataset_tools check --data dataset
.\venv\Scripts\python.exe -m app.services.train_model --data dataset --backbone mobilenet --fine-tune
.\venv\Scripts\python.exe -m app.services.evaluate --data dataset
.\venv\Scripts\python.exe -m app.services.benchmark --data dataset --limit 10
```
Results (metrics.json, confusion_matrix.png, roc_curve.png, training_curves.png, evaluation_report.md,
benchmark.csv/.md/.png) are written to `reports\`. Use `--backbone simple` for a small CNN that needs
no downloads. `python -m app.services.train_model` with no options trains a quick demo model on
synthetic images, which only proves the pipeline works.

## Pages and API
| Method | Path | Purpose |
|---|---|---|
| POST | `/auth/api/register`, `/auth/api/login`, `/auth/api/logout` | Accounts (JSON) |
| GET | `/dashboard`, `/product/predict` | Inspect page |
| POST | `/product/api/predict` | Multipart `image`; returns the full report as JSON |
| GET | `/history/`, `/history/api/list`, `/history/api/stats` | History |
| DELETE | `/history/api/delete/<id>` | Delete a record and its images |
| GET | `/history/report/<id>.pdf` | PDF for one inspection |
| GET | `/history/report.pdf?ids=1,2,3` | Combined PDF |
| GET | `/history/export.csv?prediction=good\|defective` | CSV export |
| GET | `/analytics/`, `/analytics/api/data?days=7\|30\|90` | Analytics |

## Folder structure
```
final_project/
├── run.py  config.py  requirements.txt  .env  check_setup.py  list_models.py
└── app/
    ├── __init__.py                 app factory, database upgrade
    ├── controllers/                auth, home, product, history, analytics
    ├── models/                     User, History (+ saved_model/quality_model.h5)
    ├── services/                   gemini_service, predictor (CNN + Grad-CAM), train_model,
    │                               evaluate, benchmark, dataset_tools, reports_service (PDF)
    └── views/templates, static/    pages, css, js, uploads
```

## Troubleshooting
- **numpy 2.x error or "numpy<2.0.0 required"**: `.\venv\Scripts\python.exe -m pip install "numpy==1.26.4"`
- **TensorFlow will not install**: you need Python 3.10 or 3.11 (64-bit). Check with `py -3.11 --version`.
- **"rejected the API key"**: set a valid `GEMINI_API_KEY` in `.env` and restart.
- **"could not find that model"**: run `python list_models.py` and copy a name into `GEMINI_MODEL`.
- **No CNN second opinion or heatmap**: train a model first (see above). The app works without one.
- **Camera button opens a file picker**: browsers only allow live camera on `localhost` or HTTPS.
- **Port 5000 busy**: close the other run (`Ctrl + C`) or change the port in `run.py`.
- **Reset the database**: stop the app and delete `instance\retail_qc.db`.
