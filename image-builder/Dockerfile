FROM deployflow-runtime-base:1.0

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY frontend-dist/ /usr/share/nginx/html/
COPY backend/ /app/
COPY entrypoint.sh /entrypoint.sh

RUN chmod +x /entrypoint.sh

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=3s --start-period=10s CMD wget -q --spider http://127.0.0.1/ >/dev/null 2>&1 || wget -qO- http://127.0.0.1/ >/dev/null 2>&1 || exit 1

ENTRYPOINT ["/entrypoint.sh"]
