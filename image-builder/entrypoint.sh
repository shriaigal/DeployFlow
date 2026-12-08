#!/bin/sh
set -e

# Make /app writable (e.g. SQLite databases, file uploads)
chmod -R 777 /app 2>/dev/null || true

export PYTHONPATH="/app:${PYTHONPATH}"
export PORT="${PORT:-8000}"

# Helper function to remove placeholder index.html ONLY when it is a DeployFlow placeholder,
# never deleting the user's actual built frontend SPA!
remove_placeholder_html() {
    if [ -f "/usr/share/nginx/html/index.html" ]; then
        if grep -q "DEPLOYFLOW_GENERATED_PLACEHOLDER_MARKER" /usr/share/nginx/html/index.html 2>/dev/null \
           || grep -q "DeployFlow Application" /usr/share/nginx/html/index.html 2>/dev/null \
           || grep -q "DeployFlow Service Running" /usr/share/nginx/html/index.html 2>/dev/null \
           || grep -q "DeployFlow Service Operational" /usr/share/nginx/html/index.html 2>/dev/null \
           || grep -q "Service Operational" /usr/share/nginx/html/index.html 2>/dev/null \
           || grep -q "DeployFlow App" /usr/share/nginx/html/index.html 2>/dev/null; then
            echo "DeployFlow: Removing placeholder index.html to allow backend dynamic routing..."
            rm -f /usr/share/nginx/html/index.html
        fi
    fi
}

# Check if a BuildPlan start command is present
if [ -f "/app/.deployflow_plan.json" ]; then
    START_CMD=$(python3 -c "import json; p = json.load(open('/app/.deployflow_plan.json')); print(p.get('start_command', ''))" 2>/dev/null || true)
    if [ -n "$START_CMD" ]; then
        echo "DeployFlow: Executing planned start command: $START_CMD"
        cd /app
        remove_placeholder_html
        sh -c "$START_CMD" &
    fi
# 1. Django Backend
elif [ -f "/app/manage.py" ]; then
    echo "DeployFlow: Starting Django backend..."
    cd /app
    remove_placeholder_html
    python3 manage.py migrate --noinput
    python3 manage.py runserver 0.0.0.0:8000 &

# 2. Flask Backend
elif [ -f "/app/app.py" ]; then
    echo "DeployFlow: Starting Flask backend..."
    cd /app
    remove_placeholder_html
    (gunicorn --bind 0.0.0.0:8000 app:app || python3 app.py) &

# 3. Node.js Backend in /app/server (e.g. MERN stack)
elif [ -f "/app/server/package.json" ]; then
    echo "DeployFlow: Starting Node.js backend from /app/server..."
    cd /app/server
    remove_placeholder_html
    export NODE_ENV="production"
    if [ -f "server.js" ]; then
        node server.js &
    elif [ -f "index.js" ]; then
        node index.js &
    elif [ -f "app.js" ]; then
        node app.js &
    elif grep -q '"start"' package.json 2>/dev/null; then
        npm start &
    fi

# 4. Node.js Backend in /app/backend
elif [ -f "/app/backend/package.json" ]; then
    echo "DeployFlow: Starting Node.js backend from /app/backend..."
    cd /app/backend
    remove_placeholder_html
    export NODE_ENV="production"
    if [ -f "server.js" ]; then
        node server.js &
    elif [ -f "index.js" ]; then
        node index.js &
    elif [ -f "app.js" ]; then
        node app.js &
    elif grep -q '"start"' package.json 2>/dev/null; then
        npm start &
    fi

# 5. Node.js / Express Backend
elif [ -f "/app/package.json" ]; then
    echo "DeployFlow: Starting Node.js backend..."
    cd /app
    remove_placeholder_html
    export NODE_ENV="production"
    if [ -f "/app/build/app.js" ]; then
        node build/app.js &
    elif [ -f "/app/dist/main.js" ]; then
        node dist/main.js &
    elif [ -f "/app/server.js" ]; then
        node server.js &
    elif [ -f "/app/index.js" ]; then
        node index.js &
    elif [ -f "/app/app.js" ]; then
        node app.js &
    elif grep -q '"start"' /app/package.json 2>/dev/null; then
        npm start &
    fi

# 4. FastAPI / Python main.py
elif [ -f "/app/main.py" ]; then
    echo "DeployFlow: Starting Python main.py..."
    cd /app
    remove_placeholder_html
    if grep -q "FastAPI" /app/main.py 2>/dev/null; then
        uvicorn main:app --host 0.0.0.0 --port 8000 &
    elif grep -q "Streamlit\|streamlit" /app/main.py 2>/dev/null; then
        streamlit run main.py --server.port 8000 --server.address 0.0.0.0 --server.headless true &
    else
        python3 main.py &
    fi

# 5. Java JAR
elif ls /app/target/*.jar >/dev/null 2>&1 || ls /app/build/libs/*.jar >/dev/null 2>&1; then
    echo "DeployFlow: Starting Java application..."
    cd /app
    remove_placeholder_html
    JAR_FILE=$(ls /app/target/*.jar /app/build/libs/*.jar 2>/dev/null | head -n 1)
    java -Dserver.port=8080 -jar "$JAR_FILE" &

# 6. Go / Rust native binary
elif [ -x "/app/server" ] || [ -x "/app/app" ]; then
    echo "DeployFlow: Starting compiled binary..."
    cd /app
    remove_placeholder_html
    BIN=$([ -x "/app/server" ] && echo "/app/server" || echo "/app/app")
    "$BIN" &

# 7. PHP
elif [ -f "/app/public/index.php" ] || [ -f "/app/index.php" ]; then
    echo "DeployFlow: Starting PHP server..."
    cd /app
    remove_placeholder_html
    DOC_ROOT=$([ -f "/app/public/index.php" ] && echo "public" || echo ".")
    php -S 0.0.0.0:8000 -t "$DOC_ROOT" &

# 8. Pure Frontend SPA / Static HTML
else
    echo "DeployFlow: Frontend SPA / Static web application detected; served via Nginx."
fi

echo "DeployFlow: Starting Nginx..."
exec nginx -g "daemon off;"
