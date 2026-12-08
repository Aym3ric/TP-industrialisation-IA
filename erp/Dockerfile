# Simulateur ERP fourni (tp4) : alimente PostgreSQL (production) et MongoDB (analytique).
# Correction du fichier fourni : les dépendances sont dans requirements.txt à côté de ce
# Dockerfile, pas dans src/erp_simulator/requirements.txt (absent).
FROM python:3.13-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY erp_simulator/*.py .

RUN useradd --system --uid 10002 --no-create-home erp
USER erp

CMD ["python", "erp_simulator.py"]
