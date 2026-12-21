FROM node:22-bookworm-slim AS frontend
WORKDIR /site
COPY admin/package.json admin/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY admin/ ./
ENV VITE_API_URL=/api/v1
RUN npm run build

FROM python:3.13-slim
WORKDIR /srv/backend
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 APP_ENV=production DEV_MODE=false MAIL_PROVIDER=disabled BIOMETRICS_ENABLED=false
COPY backend/requirements-runtime.txt .
RUN pip install --no-cache-dir -r requirements-runtime.txt && pip check
COPY backend/app/ app/
COPY backend/hosted.py .
COPY --from=frontend /site/dist /srv/admin/dist
USER 10001:10001
EXPOSE 10000
CMD ["sh","-c","exec uvicorn hosted:app --host 0.0.0.0 --port ${PORT:-10000} --proxy-headers --forwarded-allow-ips='*' --no-access-log"]
