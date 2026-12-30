FROM python:3.13-slim AS updater

RUN install -d -m 0755 -o 10001 -g 10001 /srv/solve

WORKDIR /opt/solve
COPY release.py sync_release.py ./
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
CMD ["python", "sync_release.py", "watch"]

FROM nginx:stable-alpine AS web
COPY nginx.conf /etc/nginx/nginx.conf
COPY solve.conf /etc/nginx/conf.d/default.conf
USER nginx
ENTRYPOINT ["nginx"]
CMD ["-g", "daemon off;"]
