FROM deployflow-nginx-secure:1.0

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY frontend-dist/ /usr/share/nginx/html/

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=3s --start-period=5s CMD wget -qO- http://127.0.0.1/ >/dev/null || exit 1
