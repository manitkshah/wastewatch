FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY wastewatch ./wastewatch
RUN pip install --no-cache-dir ".[all]" && useradd -m wastewatch
USER wastewatch
WORKDIR /data
ENTRYPOINT ["wastewatch"]
CMD ["--help"]
