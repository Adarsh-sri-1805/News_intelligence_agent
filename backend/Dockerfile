FROM python:3.13.18-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements.txt \
    && python -m pip check \
    && groupadd --gid 10001 newsapp \
    && useradd --uid 10001 --gid newsapp --no-create-home newsapp \
    && install -d -m 0700 -o newsapp -g newsapp /var/lib/news
COPY app ./app
USER newsapp
CMD ["python", "-m", "app"]
