FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY templates/ ./templates/
COPY app_final.py .
EXPOSE 5000
EXPOSE 7860
CMD ["python", "app_final.py"]


