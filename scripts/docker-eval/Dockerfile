# Isolated runner for skill trigger evals.
# Built per local claude version (ARG CLAUDE_VERSION) — tag image with same
# version so we test the exact CLI a developer uses.

FROM node:20-slim

ARG CLAUDE_VERSION
RUN test -n "$CLAUDE_VERSION" || (echo "ERROR: pass --build-arg CLAUDE_VERSION=x.y.z" >&2 && exit 1)

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-pip ca-certificates \
 && rm -rf /var/lib/apt/lists/*

RUN npm install -g --no-audit --no-fund "@anthropic-ai/claude-code@${CLAUDE_VERSION}"

# Disable auto-update inside container — image is pinned to a specific version.
ENV DISABLE_AUTOUPDATER=1
ENV DISABLE_TELEMETRY=1
ENV DISABLE_ERROR_REPORTING=1
ENV DISABLE_NON_ESSENTIAL_MODEL_CALLS=1

# Minimal home: empty .claude — overlay only what level needs via -v mounts.
RUN mkdir -p /root/.claude && echo '{}' > /root/.claude/settings.json

COPY runner.py /usr/local/bin/runner.py
RUN chmod +x /usr/local/bin/runner.py

WORKDIR /workspace
ENTRYPOINT ["python3", "/usr/local/bin/runner.py"]
