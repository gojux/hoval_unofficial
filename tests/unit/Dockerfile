# Runs the unit tests without installing anything on the host:
#   docker build -t hoval-unit tests/unit
#   docker run --rm -v "$PWD":/repo:ro hoval-unit
FROM python:3.14-slim

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# The repository is mounted read-only, so nothing is written into it.
ENV PYTHONDONTWRITEBYTECODE=1 COVERAGE_FILE=/tmp/.coverage
WORKDIR /repo
# Coverage by path: by module name it imports the integration before the
# tests start, and the tests' Modbus mock then no longer takes effect. The
# config flow has to stay fully covered.
CMD ["sh", "-c", "python -m pytest -p no:cacheprovider \
     --cov=custom_components/hoval_unofficial --cov-report=term-missing \
     && python -m coverage report --include='*/config_flow.py' --fail-under=100"]
