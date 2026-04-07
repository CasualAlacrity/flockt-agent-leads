FROM python:3.12-alpine

WORKDIR /app

RUN pip install --no-cache-dir anthropic python-dotenv certifi

COPY flockt_leads_agent.py .

# Install supercronic (reliable cron for Docker)
RUN apk add --no-cache curl && \
    curl -fsSL https://github.com/aptible/supercronic/releases/download/v0.2.29/supercronic-linux-amd64 \
    -o /usr/local/bin/supercronic && \
    chmod +x /usr/local/bin/supercronic

COPY crontab /etc/crontab

CMD ["supercronic", "/etc/crontab"]
