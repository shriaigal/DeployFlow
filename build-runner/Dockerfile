
FROM node:22-bookworm-slim AS node-runtime

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN useradd --create-home --uid 10001 builder

# Copy Node.js and npm from the Node runtime image.
COPY --from=node-runtime /usr/local/bin/node /usr/local/bin/node
COPY --from=node-runtime /usr/local/lib/node_modules /usr/local/lib/node_modules

RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && mkdir -p /workspace /tmp/build \
    && chown -R builder:builder /workspace /tmp/build

RUN pip install --no-cache-dir pytest setuptools wheel

WORKDIR /workspace

COPY --chown=builder:builder runner.py /home/builder/runner.py
COPY --chown=builder:builder dependency_installer.py /home/builder/dependency_installer.py

USER builder

CMD ["python", "/home/builder/runner.py"]
