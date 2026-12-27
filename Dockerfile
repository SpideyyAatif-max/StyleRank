# The public site: the shop with the invented catalogue. No H&M data can get in, because .dockerignore leaves out data/.
FROM node:24-slim AS website
WORKDIR /site
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
# LightGBM needs this system library.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt ./
RUN sed '/^# Tests/,$d' requirements.txt > packages.txt && pip install --no-cache-dir -r packages.txt
COPY database/ database/
COPY stylerank/ stylerank/
RUN python -m stylerank build-public && rm -rf data/open
COPY --from=website /site/dist frontend/dist
RUN useradd --create-home shop && mkdir -p data/vectors && chown -R shop data
USER shop
CMD ["python", "-m", "stylerank", "online"]
