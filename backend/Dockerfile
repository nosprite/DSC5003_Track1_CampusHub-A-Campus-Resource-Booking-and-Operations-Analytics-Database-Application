FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DEFAULT_TIMEOUT=120
WORKDIR /app
COPY requirements.lock ./
RUN pip install --retries 5 --no-deps -r requirements.lock && pip check
COPY pyproject.toml ./
COPY app ./app
RUN pip install --no-deps . && pip check \
    && useradd --create-home --uid 10001 campus
USER campus
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
