FROM python:3.12-slim
WORKDIR /app
COPY live_stats.py .
ENV PORT=8080
EXPOSE 8080
CMD ["python", "-u", "live_stats.py"]
