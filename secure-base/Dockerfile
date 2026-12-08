FROM nginx:stable-alpine
RUN apk upgrade --no-cache libxslt zlib && \
    apk add --no-cache python3 py3-pip nodejs npm && \
    pip install --no-cache-dir --break-system-packages \
        Flask \
        Werkzeug \
        Jinja2 \
        flask-cors \
        flask-login \
        flask-sqlalchemy \
        flask-mail \
        Django \
        django-cors-headers \
        djangorestframework \
        gunicorn \
        uvicorn \
        fastapi \
        python-dotenv \
        pytz \
        requests
