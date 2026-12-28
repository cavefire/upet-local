# The simulated box and cloud, and the tests
FROM python:3.13-alpine
WORKDIR /sim
COPY upet_local/requirements.txt app-requirements.txt
COPY sim/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt -r app-requirements.txt pytest==8.*
COPY sim .
COPY upet_local/config.yaml /tests/
COPY upet_local/upet /tests/upet
COPY custom_components/upet_local/client.py /tests/ha_client.py
COPY custom_components/upet_local/manifest.json /tests/
COPY tests /tests
RUN install -d -o nobody /state
USER nobody
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
CMD ["python", "serve.py"]
