# Étape 1 : bibliothèques de l'interface. npm ci installe exactement les versions du
# package-lock.json et vérifie l'empreinte sha512 de chaque paquet ; --ignore-scripts
# empêche tout script d'installation de s'exécuter.
FROM node:22-slim AS interface
WORKDIR /build
COPY package.json package-lock.json vendor.mjs ./
RUN npm ci --ignore-scripts --no-audit --no-fund && npm run vendor

# Étape 2 : l'API. pip refuse tout paquet dont l'empreinte n'est pas dans requirements.txt.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements.txt
COPY api.py .
COPY static static
COPY --from=interface /build/static/vendor static/vendor
RUN useradd --system --no-create-home tableau
USER tableau
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/api/health', timeout=4)"
CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8501", "--proxy-headers"]
