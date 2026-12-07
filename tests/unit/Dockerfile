# Runs the unit tests without installing anything on the host:
#   docker build -t hoval-unit tests/unit
#   docker run --rm -v "$PWD":/repo:ro hoval-unit
FROM python:3.14-slim

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# The repository is mounted read-only, so nothing is written into it.
ENV PYTHONDONTWRITEBYTECODE=1 COVERAGE_FILE=/tmp/.coverage
WORKDIR /repo
CMD ["python", "-m", "pytest", "-p", "no:cacheprovider", \
     "--cov=custom_components.hoval_unofficial.config_flow", \
     "--cov-report=term-missing"]
