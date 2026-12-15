FROM python:3.11-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY sverka ./sverka
COPY tools/__init__.py tools/import_sqlite.py ./tools/
COPY web ./web
COPY benchmark/data ./benchmark/data
COPY benchmark/results ./benchmark/results
COPY benchmark/mistral ./benchmark/mistral
COPY benchmark/ablation/ ./benchmark/ablation/
COPY benchmark/context/ ./benchmark/context/
COPY benchmark/protocol.md ./benchmark/protocol.md
USER 10001:10001
ENTRYPOINT ["python", "-B", "-m", "sverka.server"]
CMD ["web","--listen","0.0.0.0"]
