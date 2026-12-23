# 1. Build the recipe database from the CSV
FROM python:3.12-slim AS build
ENV PYTHONUNBUFFERED=1
WORKDIR /site
COPY requirement.txt .
RUN pip install --no-cache-dir -r requirement.txt
COPY build_data.py database.py french.py ./
# Used only when the CSV is a Git LFS pointer
ARG CSV_URL=https://media.githubusercontent.com/media/Sidel-malek/Diet-system/main/data/cleaned_recipes_.csv
COPY data/cleaned_recipes_.csv data/
RUN CSV_URL=$CSV_URL python build_data.py

# 2. The site itself, without the CSV
FROM python:3.12-slim
WORKDIR /site
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 \
    USERS_DATABASE_URL=sqlite:////comptes/users.db
COPY requirement.txt .
RUN pip install --no-cache-dir -r requirement.txt \
    && useradd --uid 1000 site \
    && install -d -o site /comptes /sauvegardes
COPY --from=build /site/data/recipes.db /site/data/index.npz data/
COPY *.py ./
COPY static static
COPY templates templates
USER site
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD ["python", "-c", "import os, urllib.request as u; u.urlopen(f\"http://127.0.0.1:{os.environ.get('PORT', 8000)}/sante\", timeout=4)"]
# --preload: the search index is loaded once and shared by the workers.
# PORT is set by hosts such as Render or Railway.
CMD ["sh", "-c", "exec gunicorn app:app --preload --workers ${WEB_CONCURRENCY:-2} --threads 4 --worker-tmp-dir /dev/shm --bind 0.0.0.0:${PORT:-8000}"]
