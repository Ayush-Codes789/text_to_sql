FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
# CPU-only torch keeps the image small (embeddings run fine on CPU)
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY pyproject.toml .
COPY src ./src
COPY configs ./configs
RUN pip install -e .
EXPOSE 8080
CMD ["uvicorn", "text2sql.app.main:app", "--host", "0.0.0.0", "--port", "8080"]
