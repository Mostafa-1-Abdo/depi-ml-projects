FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src/ ./src/
COPY assets/ ./assets/
COPY scripts/install_demo_bundle.py ./scripts/install_demo_bundle.py
ARG OPTIMILE_DEMO_BUNDLE_URL
ARG OPTIMILE_DEMO_BUNDLE_SHA256
RUN if [ -n "$OPTIMILE_DEMO_BUNDLE_URL" ]; then python scripts/install_demo_bundle.py --source "$OPTIMILE_DEMO_BUNDLE_URL" --sha256 "$OPTIMILE_DEMO_BUNDLE_SHA256" --root /app; fi
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn src.serving.v2_api:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
