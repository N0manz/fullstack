FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements-production.txt \
    && groupadd --gid 10001 radar \
    && useradd --uid 10001 --gid radar --no-create-home radar
COPY . .
RUN mkdir -p /app/staticfiles /app/media \
    && chown -R radar:radar /app/staticfiles /app/media \
    && chmod 755 /app/deploy/entrypoint.sh
USER 10001:10001
EXPOSE 8000
ENTRYPOINT ["/app/deploy/entrypoint.sh"]
