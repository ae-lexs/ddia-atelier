FROM python:3.15.3-slim-trixie
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
COPY --from=bufbuild/buf:1.76.0 /usr/local/bin/buf /bin/buf

# The environment lives outside /lab, so the bind mount does not hide it.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH=/opt/venv/bin:$PATH

WORKDIR /opt/tools
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project

WORKDIR /lab
